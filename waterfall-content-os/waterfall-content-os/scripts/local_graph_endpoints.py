#!/usr/bin/env python3
"""
In-process HTTP route dispatcher for local PC Langflow v2 graph execution.

Exposes `dispatch_local_graph_request(method, path, payload=None) -> tuple[int, dict]` for:
  - GET  /v2/local-graphs              Lists registered local Langflow v2 JSON flows
                                       (`article_masterpiece`, `five_model_council`) with
                                       node/edge counts and file status.
  - POST /v2/local-graphs/run-article  Executes `run_local_langflow_article_graph` in-process
                                       (default dry_run=True) and returns bundle + per-node timings.
  - POST /v2/local-graphs/run-council  Executes `run_local_council_graph` in-process for a target
                                       `field_id` (default dry_run=True) and returns promotion
                                       verdict + per-node timings.

Zero external dependencies (Python 3.12 stdlib only).
"""

from __future__ import annotations

import importlib.util
import ipaddress
import json
import logging
import os
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

SCRIPT_DIR = Path(__file__).resolve().parent
APP_ROOT = SCRIPT_DIR.parent
DATA_DIR = APP_ROOT / "data" / "imports" / "enterprise_v2"

ARTICLE_FLOW_PATH = DATA_DIR / "langflow_v2_article_masterpiece_flow.json"
COUNCIL_FLOW_PATH = DATA_DIR / "langflow_v2_5model_council_flow.json"

ALLOWED_CONTENT_TYPES = frozenset({
    "informational_blog",
    "landing_page_sales",
    "main_service_page",
    "technical_deep_dive",
})
FIELD_ID_RE = re.compile(r"^L[1-7]-\d{3}$")

ALLOWED_HOSTS_ENV_VAR = "LOCAL_GRAPH_ALLOWED_HOSTS"
ALLOWED_HOSTS_ENV_ALIASES: tuple[str, ...] = (
    "LOCAL_GRAPH_ALLOWED_HOSTS",
    "WATERFALL_LOCAL_GRAPH_ALLOWED_HOSTS",
)
_BLOCKED_METADATA_HOSTS: frozenset[str] = frozenset({
    "metadata.google.internal",
    "metadata",
    "metadata.goog",
    "instance-data",
    "instance-data.ec2.internal",
})
_BLOCKED_METADATA_IPS: frozenset[str] = frozenset({
    "169.254.169.254",
    "169.254.170.2",
    "fd00:ec2::254",
    "100.100.100.200",
})
_OBFUSCATED_IP_LABEL_RE = re.compile(r"^(?:\d+|0x[0-9a-f]+)$", re.IGNORECASE)

_LOADED_MODULES: dict[str, Any] = {}


def _parse_strict_bool(body: dict[str, Any], key: str, *, default: bool) -> bool:
    """Strictly parse boolean flags from JSON request bodies; reject invalid strings/types."""
    if key not in body:
        return default
    val = body[key]
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        if val == 1:
            return True
        if val == 0:
            return False
        raise ValueError(
            f"Invalid boolean value for {key!r}: expected true/false or 1/0."
        )
    if isinstance(val, str):
        norm = val.strip().lower()
        if norm in ("true", "1"):
            return True
        if norm in ("false", "0"):
            return False
        raise ValueError(
            f"Invalid boolean value for {key!r}: expected 'true', 'false', '1', or '0'."
        )
    raise ValueError(
        f"Invalid boolean value for {key!r}: expected boolean, 'true'/'false', or 1/0."
    )


def _is_allowlisted_host(scheme: str, host: str, port: int | None) -> bool:
    """Return True if `(scheme, host, port)` is explicitly allowlisted via env var."""
    raw_entries: list[str] = []
    for env_key in ALLOWED_HOSTS_ENV_ALIASES:
        val = os.environ.get(env_key, "")
        if val.strip():
            raw_entries.extend(part.strip() for part in val.split(","))
    for entry in raw_entries:
        if not entry or entry == "*":
            continue
        if "://" in entry:
            try:
                parsed = urllib.parse.urlsplit(entry)
                e_port = parsed.port
            except ValueError:
                continue
            e_scheme = parsed.scheme.lower()
            e_host = (parsed.hostname or "").strip().rstrip(".").lower()
            if e_scheme == scheme and e_host == host and (e_port is None or e_port == port):
                return True
        else:
            e_host = entry.strip().strip("[]").rstrip(".").lower()
            if e_host == host:
                return True
    return False


def _validate_local_endpoint_url(raw_value: Any, *, field_name: str) -> str | None:
    """Validate `runner_url` / `proxy_url` against SSRF, credential injection, and non-loopback hosts."""
    if raw_value is None:
        return None
    if not isinstance(raw_value, str):
        raise ValueError(f"{field_name} must be a URL string.")
    raw = raw_value.strip()
    if not raw:
        return None
    if re.search(r"[\s\x00-\x1f\x7f]", raw):
        raise ValueError(f"{field_name} must not contain whitespace or control characters.")

    try:
        parsed = urllib.parse.urlsplit(raw)
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"{field_name} is malformed or contains an invalid port: {exc}") from exc
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"{field_name} must use http or https scheme.")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ValueError(f"{field_name} must not contain embedded credentials.")

    host = (parsed.hostname or "").strip().rstrip(".").lower()
    if not host or "%" in host:
        raise ValueError(f"{field_name} must include a valid host.")

    # Always block cloud metadata hostnames even if an allowlist is set
    if (
        host in _BLOCKED_METADATA_HOSTS
        or host.endswith(".metadata.google.internal")
        or host.endswith(".metadata.goog")
        or (host.endswith(".internal") and "metadata" in host)
    ):
        raise ValueError(f"{field_name} cannot target cloud metadata host {host!r}.")

    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address | None = None
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        ip_eff = (
            ip_obj.ipv4_mapped
            if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None
            else ip_obj
        )
        if (
            str(ip_eff) in _BLOCKED_METADATA_IPS
            or ip_eff.is_link_local
            or ip_eff.is_unspecified
            or ip_eff.is_multicast
        ):
            raise ValueError(
                f"{field_name} cannot target link-local, metadata, unspecified, or multicast address {host!r}."
            )
        is_loopback = bool(ip_eff.is_loopback)
    else:
        host_labels = host.split(".")
        if _OBFUSCATED_IP_LABEL_RE.match(host) or all(
            _OBFUSCATED_IP_LABEL_RE.match(part) for part in host_labels
        ):
            raise ValueError(f"{field_name} contains a disallowed numeric/obfuscated host {host!r}.")
        is_loopback = host == "localhost"

    if not is_loopback and not _is_allowlisted_host(scheme, host, port):
        raise ValueError(
            f"{field_name} host {host!r} is not permitted in local mode; only loopback hosts "
            f"(127.0.0.1, localhost, ::1) are allowed unless explicitly allowlisted via {ALLOWED_HOSTS_ENV_VAR}."
        )
    return raw


def _load_sibling_module(module_name: str, filename: str) -> Any:
    cached = _LOADED_MODULES.get(module_name)
    if cached is not None:
        return cached
    path = SCRIPT_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"Required local graph runner script not found: {path}")
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load module spec for {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    _LOADED_MODULES[module_name] = mod
    return mod


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token!r}")


def _inspect_flow_file(graph_id: str, path: Path, run_endpoint: str) -> dict[str, Any]:
    path_str = str(path)
    if "\x00" in path_str:
        return {
            "graph_id": graph_id,
            "name": graph_id,
            "flow_id": None,
            "endpoint_name": None,
            "file_path": path_str,
            "exists": False,
            "status": "invalid",
            "error": "ValueError: embedded null byte in flow path",
            "node_count": 0,
            "edge_count": 0,
            "nodes": [],
            "size_bytes": 0,
            "run_endpoint": run_endpoint,
        }
    rel_path = str(path.relative_to(APP_ROOT)).replace("\\", "/") if path.is_relative_to(APP_ROOT) else path_str
    if not path.exists():
        return {
            "graph_id": graph_id,
            "name": graph_id,
            "flow_id": None,
            "endpoint_name": None,
            "file_path": rel_path,
            "exists": False,
            "status": "missing",
            "node_count": 0,
            "edge_count": 0,
            "nodes": [],
            "size_bytes": 0,
            "run_endpoint": run_endpoint,
        }
    try:
        raw_text = path.read_text(encoding="utf-8")
        parsed = json.loads(raw_text, parse_constant=_reject_non_finite_constant)
        if not isinstance(parsed, dict):
            raise ValueError(f"Flow JSON root must be an object, got {type(parsed).__name__}")
        data = parsed.get("data")
        if data is None:
            data = {}
        elif not isinstance(data, dict):
            raise ValueError(f"Flow JSON 'data' must be an object, got {type(data).__name__}")
        nodes = data.get("nodes")
        if nodes is None:
            nodes = []
        elif not isinstance(nodes, list):
            raise ValueError(f"Flow JSON 'data.nodes' must be a list, got {type(nodes).__name__}")
        edges = data.get("edges")
        if edges is None:
            edges = []
        elif not isinstance(edges, list):
            raise ValueError(f"Flow JSON 'data.edges' must be a list, got {type(edges).__name__}")
        return {
            "graph_id": graph_id,
            "name": str(parsed.get("name") or graph_id),
            "flow_id": str(parsed.get("id") or graph_id),
            "endpoint_name": str(parsed.get("endpoint_name") or ""),
            "last_tested_version": str(parsed.get("last_tested_version") or ""),
            "file_path": rel_path,
            "exists": True,
            "status": "ready",
            "node_count": len(nodes),
            "edge_count": len(edges),
            "nodes": [str(n.get("id") or "") for n in nodes if isinstance(n, dict)],
            "size_bytes": len(raw_text.encode("utf-8")),
            "run_endpoint": run_endpoint,
        }
    except Exception as exc:
        try:
            size_bytes = path.stat().st_size
        except OSError:
            size_bytes = 0
        return {
            "graph_id": graph_id,
            "name": graph_id,
            "flow_id": None,
            "endpoint_name": None,
            "file_path": rel_path,
            "exists": True,
            "status": "invalid",
            "error": f"{type(exc).__name__}: {exc}",
            "node_count": 0,
            "edge_count": 0,
            "nodes": [],
            "size_bytes": size_bytes,
            "run_endpoint": run_endpoint,
        }


def list_local_graphs(
    *,
    article_flow_path: Path | None = None,
    council_flow_path: Path | None = None,
) -> dict[str, Any]:
    """Return metadata, node/edge counts, and file status for registered local Langflow JSONs."""
    art_path = article_flow_path or ARTICLE_FLOW_PATH
    ccl_path = council_flow_path or COUNCIL_FLOW_PATH
    graphs = [
        _inspect_flow_file("article_masterpiece", art_path, "/v2/local-graphs/run-article"),
        _inspect_flow_file("five_model_council", ccl_path, "/v2/local-graphs/run-council"),
    ]
    return {
        "status": "ok",
        "read_only": True,
        "graph_count": len(graphs),
        "all_ready": all(g.get("status") == "ready" for g in graphs),
        "graphs": graphs,
    }


def _handle_run_article(body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    content_type = str(
        body.get("content_type_profile") or body.get("content_type") or "informational_blog"
    ).strip()
    if content_type not in ALLOWED_CONTENT_TYPES:
        return 400, {
            "status": "error",
            "error": f"Unsupported content_type_profile {content_type!r}; allowed: {sorted(ALLOWED_CONTENT_TYPES)}",
        }

    try:
        defer_media = _parse_strict_bool(body, "defer_media", default=True)
        dry_run = _parse_strict_bool(body, "dry_run", default=True)
        include_raw_pipeline_state = _parse_strict_bool(
            body, "include_raw_pipeline_state", default=False
        )
        runner_url = _validate_local_endpoint_url(
            body.get("runner_url"), field_name="runner_url"
        )
    except ValueError as exc:
        return 400, {"status": "error", "error": str(exc)}

    try:
        runner = _load_sibling_module(
            "wf2_local_article_graph",
            "run_local_langflow_article_graph.py",
        )
        report = runner.execute_article_graph(
            flow_path=ARTICLE_FLOW_PATH,
            keyword=str(body.get("keyword") or "enterprise content architecture guide").strip(),
            location=str(body.get("location") or "Global").strip() or "Global",
            site_base_url=str(body.get("site_base_url") or "").strip(),
            overall_site_description=str(
                body.get("overall_site_description") or body.get("site_description") or ""
            ).strip(),
            content_type_profile=content_type,
            page_topics_and_outcome=str(
                body.get("page_topics_and_outcome") or body.get("topic") or ""
            ).strip(),
            excel_base_brief=str(body.get("excel_base_brief") or "").strip(),
            defer_media=defer_media,
            dry_run=dry_run,
            runner_url=runner_url,
            cms_targets=str(body["cms_targets"]).strip() if body.get("cms_targets") else None,
            include_raw_pipeline_state=include_raw_pipeline_state,
            verbose=False,
        )
    except FileNotFoundError:
        logger.warning("Local article graph asset not found", exc_info=True)
        return 404, {
            "status": "error",
            "error": "Required local article graph asset was not found.",
        }
    except ValueError as exc:
        return 400, {"status": "error", "error": str(exc)}
    except Exception:
        logger.exception("Unhandled error executing local article graph")
        return 500, {
            "status": "error",
            "error": "Internal error executing local article graph.",
        }

    return 200, {
        "graph_id": "article_masterpiece",
        **report,
    }


def _handle_run_council(body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    field_id = str(body.get("field_id") or "L2-101").strip().upper()
    if not FIELD_ID_RE.match(field_id):
        return 400, {
            "status": "error",
            "error": f"Invalid field_id {field_id!r}; expected format like 'L1-000' or 'L2-101'.",
        }

    try:
        dry_run = _parse_strict_bool(body, "dry_run", default=True)
        proxy_url = _validate_local_endpoint_url(
            body.get("proxy_url"), field_name="proxy_url"
        )
    except ValueError as exc:
        return 400, {"status": "error", "error": str(exc)}

    try:
        runner = _load_sibling_module(
            "wf2_local_council_graph",
            "run_local_council_graph.py",
        )
        report = runner.execute_council_graph(
            flow_path=COUNCIL_FLOW_PATH,
            field_id=field_id,
            dry_run=dry_run,
            proxy_url=proxy_url,
            verbose=False,
        )
    except FileNotFoundError:
        logger.warning("Local council graph asset not found", exc_info=True)
        return 404, {
            "status": "error",
            "error": "Required local council graph asset was not found.",
        }
    except (ValueError, KeyError) as exc:
        return 400, {"status": "error", "error": str(exc)}
    except Exception:
        logger.exception("Unhandled error executing local council graph")
        return 500, {
            "status": "error",
            "error": "Internal error executing local council graph.",
        }

    return 200, {
        "graph_id": "five_model_council",
        **report,
    }


def dispatch_local_graph_request(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Dispatch `/v2/local-graphs*` HTTP requests in-process and return `(status_code, json_dict)`."""
    verb = str(method or "GET").strip().upper()
    clean_path = str(path or "").split("?", 1)[0].rstrip("/")
    if payload is not None and not isinstance(payload, dict):
        return 400, {
            "status": "error",
            "error": "Request payload must be a JSON object.",
        }
    body = payload if isinstance(payload, dict) else {}

    if clean_path == "/v2/local-graphs":
        if verb != "GET":
            return 405, {
                "status": "error",
                "error": "Method not allowed; use GET /v2/local-graphs.",
            }
        return 200, list_local_graphs()

    if clean_path == "/v2/local-graphs/run-article":
        if verb != "POST":
            return 405, {
                "status": "error",
                "error": "Method not allowed; use POST /v2/local-graphs/run-article.",
            }
        return _handle_run_article(body)

    if clean_path == "/v2/local-graphs/run-council":
        if verb != "POST":
            return 405, {
                "status": "error",
                "error": "Method not allowed; use POST /v2/local-graphs/run-council.",
            }
        return _handle_run_council(body)

    return 404, {
        "status": "error",
        "error": f"Unknown local graph endpoint: {clean_path}",
    }
