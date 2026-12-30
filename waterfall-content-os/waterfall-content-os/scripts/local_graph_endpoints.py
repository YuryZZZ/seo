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
import json
import re
import sys
from pathlib import Path
from typing import Any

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

_LOADED_MODULES: dict[str, Any] = {}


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


def _inspect_flow_file(graph_id: str, path: Path, run_endpoint: str) -> dict[str, Any]:
    rel_path = str(path.relative_to(APP_ROOT)).replace("\\", "/") if path.is_relative_to(APP_ROOT) else str(path)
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
        parsed = json.loads(raw_text)
        data = parsed.get("data") or {}
        nodes = data.get("nodes") or []
        edges = data.get("edges") or []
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
            "nodes": [str(n.get("id") or "") for n in nodes],
            "size_bytes": len(raw_text.encode("utf-8")),
            "run_endpoint": run_endpoint,
        }
    except Exception as exc:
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
            "size_bytes": path.stat().st_size,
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
            defer_media=bool(body.get("defer_media", True)),
            dry_run=bool(body.get("dry_run", True)),
            runner_url=str(body["runner_url"]).strip() if body.get("runner_url") else None,
            cms_targets=str(body["cms_targets"]).strip() if body.get("cms_targets") else None,
            include_raw_pipeline_state=bool(body.get("include_raw_pipeline_state", False)),
            verbose=False,
        )
    except FileNotFoundError as exc:
        return 404, {"status": "error", "error": str(exc)}
    except ValueError as exc:
        return 400, {"status": "error", "error": str(exc)}
    except Exception as exc:
        return 500, {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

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
        runner = _load_sibling_module(
            "wf2_local_council_graph",
            "run_local_council_graph.py",
        )
        report = runner.execute_council_graph(
            flow_path=COUNCIL_FLOW_PATH,
            field_id=field_id,
            dry_run=bool(body.get("dry_run", True)),
            proxy_url=str(body["proxy_url"]).strip() if body.get("proxy_url") else None,
            verbose=False,
        )
    except FileNotFoundError as exc:
        return 404, {"status": "error", "error": str(exc)}
    except (ValueError, KeyError) as exc:
        return 400, {"status": "error", "error": str(exc)}
    except Exception as exc:
        return 500, {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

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
