#!/usr/bin/env python3
"""One-Command 4-Stage Offline Local PC Pipeline Runner CLI (TASK-263).

Chains all 4 zero-GCP, zero-network local SEO/GEO stages into a single
deterministic command inside `--output-dir`:

  Stage 1 — Search Silo offline brief creation & export (`export_briefs` on temp SQLite)
  Stage 2 — Waterfall Content OS v2 local article generation (`local_generate_article.py --dry-run`)
  Stage 3 — `local_article_gate_cli.py` quality gate + optional `local_site_audit_cli.py`
            (when `--html-file` and/or `--url` is provided)
  Stage 4 — `local_export_bundle.py` SHA-256 handoff bundle + automatic `--verify`
            integrity verification

Emits strict RFC-8259 JSON (`allow_nan=False`), UTC ISO-8601 timestamps
(`datetime.now(timezone.utc)`), and `zero_gcp: true`. Strictly guarded against
null bytes, control characters, path traversal (`..`), and malformed URLs/ports.

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import subprocess
import sys
import time
from typing import Any, Sequence
from urllib.parse import urlparse
import zipfile
import zlib

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent
SEARCH_SILO_DIR = REPO_ROOT / "search-silo"
WATERFALL_SCRIPTS_DIR = (
    REPO_ROOT
    / "waterfall-content-os"
    / "waterfall-content-os"
    / "scripts"
)
WATERFALL_GENERATE_CLI = WATERFALL_SCRIPTS_DIR / "local_generate_article.py"

SCHEMA_VERSION = "local_offline_pipeline_v1"
REPORT_FILENAME = "pipeline_report.json"

CLOUD_AND_PAID_ENV_VARS: tuple[str, ...] = (
    "GCP_PROJECT",
    "GOOGLE_CLOUD_PROJECT",
    "PROJECT_ID",
    "VERTEX_PROJECT",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "GCS_BRIEF_BUCKET",
    "GCS_BRIEF_UPLOAD",
    "WATERFALL_GCS_BUCKET",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "SERPER_API_KEY",
    "SERPAPI_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_PUBLIC_KEY",
    "STATELESS_LLM_PROXY_API_KEY",
    "STATELESS_LLM_PROXY_URL",
)

_ALLOWED_ARCHETYPES: tuple[str, ...] = (
    "informational_blog",
    "landing_page_sales",
    "main_service_page",
    "technical_deep_dive",
)
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")
MAX_HANDOFF_ZIP_MEMBERS = 5000
MAX_HANDOFF_ZIP_MEMBER_BYTES = 16 * 1024 * 1024
_HANDOFF_PAGE_ID_MAX_LEN = 120


class PipelineInputError(ValueError):
    """Raised when CLI arguments, paths, or URLs fail offline validation."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _has_control_or_null(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def _has_traversal_segment(raw_path: str) -> bool:
    posix_parts = PurePosixPath(raw_path.replace("\\", "/")).parts
    win_parts = PureWindowsPath(raw_path).parts
    return any(part == ".." for part in posix_parts) or any(part == ".." for part in win_parts)


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token!r}")


def _validate_path_arg(
    raw: str | Path,
    label: str,
    *,
    must_exist: bool = False,
    must_exist_file: bool = False,
) -> Path:
    if isinstance(raw, Path):
        raw_str = str(raw)
    elif isinstance(raw, str):
        raw_str = raw
    else:
        raise PipelineInputError(f"{label} must be a path string.")

    if not raw_str or not raw_str.strip():
        raise PipelineInputError(f"{label} must not be empty.")
    if "\x00" in raw_str or _has_control_or_null(raw_str):
        raise PipelineInputError(f"{label} contains forbidden null or control characters.")
    if _has_traversal_segment(raw_str):
        raise PipelineInputError(f"{label} contains forbidden path traversal segment ('..').")

    try:
        resolved = Path(raw_str).expanduser().resolve()
    except (OSError, ValueError) as exc:
        raise PipelineInputError(f"Invalid {label}: {exc}") from exc

    if must_exist or must_exist_file:
        if not resolved.exists():
            raise PipelineInputError(f"{label} does not exist: {resolved.name}")
    if must_exist_file and not resolved.is_file():
        raise PipelineInputError(f"{label} must be a regular file: {resolved.name}")
    return resolved


_WF_MOD_CACHE: dict[str, Any] = {}


def _load_waterfall_module(module_name: str, filename: str) -> Any:
    if module_name in _WF_MOD_CACHE:
        return _WF_MOD_CACHE[module_name]
    mod_path = WATERFALL_SCRIPTS_DIR / filename
    if not mod_path.is_file():
        raise RuntimeError(f"Required Waterfall script not found: {mod_path}")
    spec = importlib.util.spec_from_file_location(module_name, str(mod_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load module spec for {mod_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _WF_MOD_CACHE[module_name] = mod
    return mod


def _validate_url_arg(raw_url: str, *, label: str = "--url") -> tuple[str, str]:
    """Validate optional target URL strictly offline (no HTTP requests). Returns (clean_url, hostname)."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise PipelineInputError(f"{label} must be a non-empty http(s) URL.")
    cleaned = raw_url.strip()
    if _has_control_or_null(cleaned) or any(ch.isspace() for ch in cleaned):
        raise PipelineInputError(f"{label} contains forbidden whitespace or control characters.")
    try:
        parsed = urlparse(cleaned)
        _ = parsed.port
    except ValueError as exc:
        raise PipelineInputError(f"Malformed {label}: {exc}") from exc
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc or not parsed.hostname:
        raise PipelineInputError(f"{label} must include an http(s) scheme and valid hostname.")
    return cleaned, parsed.hostname.lower()


def _validate_keyword(keyword: str, *, label: str = "--keyword") -> str:
    if not isinstance(keyword, str) or not keyword.strip():
        raise PipelineInputError(f"{label} must be a non-empty string.")
    cleaned = keyword.strip()
    if _has_control_or_null(cleaned):
        raise PipelineInputError(f"{label} contains forbidden null or control characters.")
    if len(cleaned) > 240:
        raise PipelineInputError(f"{label} exceeds maximum length of 240 characters.")
    return cleaned


def _slugify(text: str) -> str:
    return _SLUG_RE.sub("-", text.lower()).strip("-")[:80] or "keyword"


def _offline_env() -> dict[str, str]:
    env = dict(os.environ)
    for var in CLOUD_AND_PAID_ENV_VARS:
        env.pop(var, None)
    env["SEO_LOCAL_OFFLINE"] = "1"
    env["WATERFALL_OFFLINE_LOCAL"] = "1"
    env["NO_PROXY"] = "127.0.0.1,localhost"
    return env


def _ensure_local_imports() -> tuple[Any, Any, Any]:
    scripts_str = str(SCRIPTS_DIR)
    if scripts_str not in sys.path:
        sys.path.insert(0, scripts_str)
    import local_article_gate_cli  # type: ignore[import-not-found]
    import local_export_bundle  # type: ignore[import-not-found]
    import local_site_audit_cli  # type: ignore[import-not-found]

    return local_article_gate_cli, local_site_audit_cli, local_export_bundle


def _run_stage1_search_silo_brief(
    *,
    keyword: str,
    own_domain: str,
    country: str,
    stage_dir: Path,
) -> dict[str, Any]:
    started = time.perf_counter()
    silo_str = str(SEARCH_SILO_DIR)
    if silo_str not in sys.path:
        sys.path.insert(0, silo_str)

    # Temporarily clear GCS upload env vars so export_briefs remains 100% offline.
    saved_env: dict[str, str | None] = {}
    for var in ("GCS_BRIEF_BUCKET", "GCS_BRIEF_UPLOAD", "GOOGLE_APPLICATION_CREDENTIALS", "GCP_PROJECT", "GOOGLE_CLOUD_PROJECT"):
        saved_env[var] = os.environ.pop(var, None)

    try:
        from search_silo.export_brief import export_briefs  # type: ignore[import-not-found]
        from search_silo.models import SerpItem, SerpResponse  # type: ignore[import-not-found]
        from search_silo.store import Store  # type: ignore[import-not-found]

        stage_dir.mkdir(parents=True, exist_ok=True)
        db_path = stage_dir / "silo.db"
        briefs_dir = stage_dir / "briefs"
        kw_slug = _slugify(keyword)

        store = Store(str(db_path))
        try:
            store.save_serp(
                SerpResponse(
                    engine="google",
                    provider="offline_pipeline_seed",
                    query=keyword,
                    status="ok",
                    items=[
                        SerpItem(
                            position=1,
                            title=f"{keyword.title()} — Comprehensive Guide",
                            url=f"https://competitor.example.invalid/{kw_slug}",
                            snippet=f"Offline benchmark coverage for {keyword}.",
                        ),
                        SerpItem(
                            position=2,
                            title=f"{keyword.title()} — Practical Framework",
                            url=f"https://{own_domain}/{kw_slug}",
                            snippet=f"Authoritative reference for {keyword} on {own_domain}.",
                        ),
                    ],
                    extras={
                        "synthetic_demo": True,
                        "people_also_ask": [
                            f"What is {keyword}?",
                            f"How to implement {keyword} effectively?",
                        ],
                    },
                ),
                country=country,
                site_domain=own_domain,
            )
            export_summary = export_briefs(
                store,
                own_domain=own_domain,
                out_dir=str(briefs_dir),
                country=country,
                site_domain=own_domain,
            )
        finally:
            store.close()
    finally:
        for var, prev in saved_env.items():
            if prev is not None:
                os.environ[var] = prev

    brief_files = sorted(
        p for p in briefs_dir.glob("*.json") if p.name != "index.json"
    )
    if not brief_files:
        raise RuntimeError("Search Silo export_briefs produced no keyword brief JSON file.")

    brief_path = brief_files[0]
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    return {
        "stage": "search_silo_brief",
        "ok": True,
        "elapsed_ms": elapsed_ms,
        "own_domain": own_domain,
        "country": country,
        "brief_path": str(brief_path),
        "brief_filename": brief_path.name,
        "briefs_exported": int(export_summary.get("briefs", 0)),
    }


def _extract_raw_brief_metadata(raw_brief: str) -> dict[str, str]:
    """Read labeled sentences from Search Silo `raw_brief` without mutating it."""
    text = str(raw_brief or "")

    def _capture(label: str) -> str:
        m = re.search(
            rf"(?:^|\s){re.escape(label)}:\s*(.+?)(?:\.(?=\s+[A-Z][a-zA-Z ]*:|\s*$)|$)",
            text,
        )
        return m.group(1).strip() if m else ""

    topics = _capture("Topics")
    outcome = _capture("Target outcome")
    topics_outcome = topics
    if topics and outcome:
        topics_outcome = f"{topics} | Outcome: {outcome}"
    elif outcome:
        topics_outcome = f"Outcome: {outcome}"

    market = _capture("Market")
    areas = _capture("Areas")
    location = areas or (market.split(",")[0].strip() if market else "")

    return {
        "site_description": _capture("Site"),
        "archetype": _capture("Page type"),
        "keyword": _capture("Main keyword"),
        "topics_outcome": topics_outcome,
        "location": location,
    }


def _validate_handoff_json_bytes(
    raw_bytes: bytes,
    *,
    source_label: str,
) -> tuple[str, dict[str, Any]]:
    """Validate strict RFC-8259 HANDOFF JSON payload bytes and return (sha256, payload)."""
    try:
        raw_text = raw_bytes.decode("utf-8")
        payload = json.loads(raw_text, parse_constant=_reject_non_finite_constant)
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise PipelineInputError(f"Invalid or non-finite JSON in {source_label}: {exc}") from exc

    if not isinstance(payload, dict):
        raise PipelineInputError(f"{source_label} must contain a JSON object.")

    user_input = payload.get("user_input")
    if not isinstance(user_input, dict):
        raise PipelineInputError(f"{source_label} missing valid 'user_input' object.")
    raw_brief = user_input.get("raw_brief")
    if not isinstance(raw_brief, str) or not raw_brief.strip() or "\x00" in raw_brief:
        raise PipelineInputError(f"{source_label} user_input.raw_brief must be a non-empty string.")
    first_party_evidence = user_input.get("first_party_evidence")
    if not isinstance(first_party_evidence, list):
        raise PipelineInputError(f"{source_label} user_input.first_party_evidence must be a list.")

    research_brief = payload.get("research_brief")
    if not isinstance(research_brief, dict):
        raise PipelineInputError(f"{source_label} missing valid 'research_brief' object.")
    _validate_keyword(
        research_brief.get("keyword", ""),
        label=f"{source_label} research_brief.keyword",
    )

    handoff_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    return handoff_sha256, payload


def _load_and_validate_handoff_file(
    handoff_file: str | Path,
) -> tuple[Path, str, dict[str, Any]]:
    """Validate `--handoff-file` path and strict RFC-8259 HANDOFF JSON payload."""
    validated_path = _validate_path_arg(handoff_file, "--handoff-file", must_exist_file=True)
    try:
        raw_bytes = validated_path.read_bytes()
    except OSError as exc:
        raise PipelineInputError(f"Unable to read --handoff-file: {exc}") from exc
    handoff_sha256, payload = _validate_handoff_json_bytes(
        raw_bytes,
        source_label="--handoff-file",
    )
    return validated_path, handoff_sha256, payload


def _normalize_handoff_page_id(
    raw_page_id: str,
    *,
    label: str = "--handoff-page-id",
) -> str:
    """Validate and normalize a page selector (`<slug>` or `page-<slug>.json`) to `page-<slug>.json`."""
    if not isinstance(raw_page_id, str) or not raw_page_id:
        raise PipelineInputError(f"{label} must be a non-empty string.")
    if "\x00" in raw_page_id or _has_control_or_null(raw_page_id):
        raise PipelineInputError(f"{label} contains forbidden null or control characters.")
    if any(ch.isspace() for ch in raw_page_id):
        raise PipelineInputError(f"{label} must not contain whitespace.")
    if "/" in raw_page_id or "\\" in raw_page_id or ".." in raw_page_id:
        raise PipelineInputError(f"{label} contains forbidden path separators or traversal ('..').")
    if len(raw_page_id) > _HANDOFF_PAGE_ID_MAX_LEN:
        raise PipelineInputError(
            f"{label} exceeds maximum length of {_HANDOFF_PAGE_ID_MAX_LEN} characters."
        )

    if raw_page_id.startswith("page-") and raw_page_id.endswith(".json"):
        slug = raw_page_id[len("page-") : -len(".json")]
    else:
        slug = raw_page_id

    if not slug or slug == ".":
        raise PipelineInputError(f"{label} must specify a valid page slug.")
    return f"page-{slug}.json"


def _validate_zip_member_name(name: str) -> None:
    if not isinstance(name, str) or not name:
        raise PipelineInputError("--handoff-zip contains an empty member filename.")
    if "\x00" in name or _has_control_or_null(name):
        raise PipelineInputError(
            f"--handoff-zip member {name!r} contains forbidden null or control characters."
        )
    if "\\" in name or name.startswith("/"):
        raise PipelineInputError(
            f"--handoff-zip member {name!r} contains forbidden path separator or leading '/'."
        )
    if _DRIVE_PREFIX_RE.match(name) or PureWindowsPath(name).drive:
        raise PipelineInputError(
            f"--handoff-zip member {name!r} contains forbidden drive prefix."
        )
    if _has_traversal_segment(name):
        raise PipelineInputError(
            f"--handoff-zip member {name!r} contains forbidden path traversal segment ('..')."
        )


def _read_zip_member_bounded(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    if info.is_dir():
        raise PipelineInputError(f"--handoff-zip member is a directory: {info.filename!r}")
    if info.file_size > MAX_HANDOFF_ZIP_MEMBER_BYTES:
        raise PipelineInputError(
            f"--handoff-zip member {info.filename!r} exceeds maximum uncompressed size of "
            f"{MAX_HANDOFF_ZIP_MEMBER_BYTES} bytes."
        )
    chunks: list[bytes] = []
    total = 0
    try:
        with zf.open(info, "r") as member_fh:
            while True:
                chunk = member_fh.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_HANDOFF_ZIP_MEMBER_BYTES:
                    raise PipelineInputError(
                        f"--handoff-zip member {info.filename!r} exceeds maximum uncompressed size of "
                        f"{MAX_HANDOFF_ZIP_MEMBER_BYTES} bytes."
                    )
                chunks.append(chunk)
    except PipelineInputError:
        raise
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        OSError,
        EOFError,
        NotImplementedError,
        RuntimeError,
        ValueError,
        zlib.error,
    ) as exc:
        raise PipelineInputError(
            f"Corrupt or unreadable member {info.filename!r} in --handoff-zip: {exc}"
        ) from exc
    return b"".join(chunks)


def _load_and_validate_handoff_zip(
    handoff_zip: str | Path,
    *,
    handoff_page_id: str | None = None,
) -> tuple[Path, str, str, str, dict[str, Any]]:
    """Safely inspect `--handoff-zip`, select target `page-*.json`, and validate HANDOFF JSON."""
    validated_zip_path = _validate_path_arg(handoff_zip, "--handoff-zip", must_exist_file=True)
    normalized_target_name = (
        _normalize_handoff_page_id(handoff_page_id) if handoff_page_id is not None else None
    )

    hasher = hashlib.sha256()
    try:
        with validated_zip_path.open("rb") as fh:
            while True:
                chunk = fh.read(65536)
                if not chunk:
                    break
                hasher.update(chunk)
    except OSError as exc:
        raise PipelineInputError(f"Unable to read --handoff-zip: {exc}") from exc
    zip_sha256 = hasher.hexdigest()

    try:
        with zipfile.ZipFile(validated_zip_path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > MAX_HANDOFF_ZIP_MEMBERS:
                raise PipelineInputError(
                    f"--handoff-zip exceeds maximum allowed member count ({MAX_HANDOFF_ZIP_MEMBERS})."
                )

            seen_names: set[str] = set()
            member_by_name: dict[str, zipfile.ZipInfo] = {}
            for info in infos:
                name = info.filename
                _validate_zip_member_name(name)
                if info.flag_bits & 0x1:
                    raise PipelineInputError(
                        f"--handoff-zip contains encrypted member: {name!r}"
                    )
                if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                    raise PipelineInputError(
                        f"--handoff-zip contains POSIX symlink member: {name!r}"
                    )
                if name in seen_names:
                    raise PipelineInputError(
                        f"--handoff-zip contains duplicate member: {name!r}"
                    )
                seen_names.add(name)
                if not info.is_dir():
                    member_by_name[name] = info

            target_info: zipfile.ZipInfo | None = None
            if normalized_target_name is not None:
                target_info = member_by_name.get(normalized_target_name)
                if target_info is None:
                    raise PipelineInputError(
                        f"Selected page {normalized_target_name!r} not found in --handoff-zip."
                    )
            else:
                if "content_map.json" in member_by_name:
                    cmap_bytes = _read_zip_member_bounded(zf, member_by_name["content_map.json"])
                    try:
                        cmap_payload = json.loads(
                            cmap_bytes.decode("utf-8"),
                            parse_constant=_reject_non_finite_constant,
                        )
                    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
                        raise PipelineInputError(
                            f"Invalid or non-finite JSON in --handoff-zip content_map.json: {exc}"
                        ) from exc
                    if isinstance(cmap_payload, dict):
                        pages = cmap_payload.get("pages")
                        if isinstance(pages, list) and pages:
                            first_page = pages[0]
                            if isinstance(first_page, dict):
                                raw_first_id = (
                                    first_page.get("page_id")
                                    or first_page.get("id")
                                    or first_page.get("map_page")
                                )
                                if isinstance(raw_first_id, str) and raw_first_id.strip():
                                    candidate_name = _normalize_handoff_page_id(
                                        raw_first_id.strip(),
                                        label="--handoff-zip content_map.json pages[0]",
                                    )
                                    target_info = member_by_name.get(candidate_name)

                if target_info is None:
                    top_level_pages = sorted(
                        name
                        for name in member_by_name
                        if "/" not in name
                        and name.startswith("page-")
                        and name.endswith(".json")
                        and len(name) > len("page-.json")
                    )
                    if not top_level_pages:
                        raise PipelineInputError(
                            "No top-level page-*.json member found in --handoff-zip."
                        )
                    target_info = member_by_name[top_level_pages[0]]

            raw_page_bytes = _read_zip_member_bounded(zf, target_info)
    except PipelineInputError:
        raise
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        OSError,
        EOFError,
        NotImplementedError,
        RuntimeError,
        ValueError,
        zlib.error,
    ) as exc:
        raise PipelineInputError(f"Invalid or corrupt ZIP archive for --handoff-zip: {exc}") from exc

    handoff_sha256, payload = _validate_handoff_json_bytes(
        raw_page_bytes,
        source_label="--handoff-zip",
    )
    return validated_zip_path, zip_sha256, target_info.filename, handoff_sha256, payload


def _run_stage1_handoff_file(
    *,
    handoff_payload: dict[str, Any],
    own_domain: str,
    country: str,
    stage_dir: Path,
    mode: str = "handoff_file",
    handoff_sha256: str | None = None,
    handoff_zip: Path | None = None,
    handoff_zip_sha256: str | None = None,
    handoff_zip_member: str | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    stage_dir.mkdir(parents=True, exist_ok=True)

    handoff_case = copy.deepcopy(handoff_payload)
    research_brief_copy = copy.deepcopy(handoff_payload["research_brief"])

    handoff_case_path = stage_dir / "handoff_case.json"
    brief_path = stage_dir / "brief.json"

    handoff_case_path.write_text(
        json.dumps(handoff_case, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    brief_path.write_text(
        json.dumps(research_brief_copy, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    result: dict[str, Any] = {
        "stage": "search_silo_brief",
        "ok": True,
        "mode": mode,
        "elapsed_ms": elapsed_ms,
        "own_domain": own_domain,
        "country": country,
        "handoff_case_path": str(handoff_case_path),
        "brief_path": str(brief_path),
        "brief_filename": brief_path.name,
        "briefs_exported": 1,
    }
    if handoff_sha256 is not None:
        result["handoff_sha256"] = handoff_sha256
    if handoff_zip is not None:
        result["handoff_zip"] = str(handoff_zip)
        result["handoff_zip_sha256"] = handoff_zip_sha256
        result["handoff_zip_member"] = handoff_zip_member
    return result


def _run_stage2_waterfall_article(
    *,
    keyword: str,
    own_domain: str,
    location: str,
    archetype: str,
    stage_dir: Path,
    site_url: str | None = None,
    evidence_file: Path | None = None,
    site_description: str | None = None,
    topics_outcome: str | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    if not WATERFALL_GENERATE_CLI.is_file():
        raise RuntimeError(f"Waterfall local generator not found: {WATERFALL_GENERATE_CLI}")

    eff_site_description = (site_description or "").strip() or f"Offline local SEO/GEO pipeline site for {own_domain}."
    eff_topics_outcome = (topics_outcome or "").strip() or f"{keyword} implementation guide | Outcome: Actionable technical checklist"

    cmd = [
        sys.executable,
        str(WATERFALL_GENERATE_CLI),
        "--keyword",
        keyword,
        "--location",
        location,
        "--site-base-url",
        f"https://{own_domain}",
        "--site-description",
        eff_site_description,
        "--topics-outcome",
        eff_topics_outcome,
        "--archetype",
        archetype,
        "--cms-target",
        "nextjs",
        "--output-dir",
        str(stage_dir),
        "--dry-run",
    ]
    if site_url:
        cmd.extend(["--site-url", site_url])
    if evidence_file is not None:
        cmd.extend(["--evidence-file", str(evidence_file)])

    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        env=_offline_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    if proc.returncode != 0:
        raise RuntimeError(
            f"Waterfall local_generate_article.py failed (rc={proc.returncode}): "
            f"{(proc.stderr or proc.stdout).strip()[:400]}"
        )

    article_md = stage_dir / "article.md"
    article_html = stage_dir / "article.html"
    summary_json = stage_dir / "summary.json"
    if not article_md.is_file() or not article_html.is_file() or not summary_json.is_file():
        raise RuntimeError("Waterfall dry-run did not produce expected article.md, article.html, and summary.json.")

    summary_data = json.loads(
        summary_json.read_text(encoding="utf-8"),
        parse_constant=_reject_non_finite_constant,
    )
    metrics = summary_data.get("metrics") if isinstance(summary_data.get("metrics"), dict) else {}
    return {
        "stage": "waterfall_article",
        "ok": True,
        "elapsed_ms": elapsed_ms,
        "status": summary_data.get("status", "PASS"),
        "dry_run": True,
        "article_md_path": str(article_md),
        "article_html_path": str(article_html),
        "summary_json_path": str(summary_json),
        "markdown_words": int(metrics.get("markdown_words", 0) or 0),
        "fields_generated": int(metrics.get("fields_generated", 0) or 0),
        "l4_904_status": summary_data.get("l4_904_status"),
        "evidence_items_used": int(summary_data.get("evidence_items_used", 0) or 0),
        "l6_502_publish_gate": summary_data.get("l6_502_publish_gate"),
    }


def _resolve_evidence_inputs(
    *,
    evidence_file: Path | None,
    evidence_raw_payload: Any,
    handoff_evidence: Sequence[Any] | None = None,
    site_files: Sequence[Path],
    site_url: str,
    stage_dir: Path,
) -> dict[str, Any]:
    """Extract/normalize first-party evidence from `--evidence-file`, `--handoff-file`, and/or `--site-files`."""
    sd = _load_waterfall_module("wf_pipe_site_discovery", "site_discovery.py")

    resolved_site_type = "general"
    pages_ingested = 0
    extracted_items: list[dict[str, Any]] = []
    if site_files:
        crawler = _load_waterfall_module("wf_pipe_site_evidence_crawler", "site_evidence_crawler.py")
        interview = _load_waterfall_module("wf_pipe_evidence_interview_engine", "evidence_interview_engine.py")
        ingested = crawler.ingest_local_site_files([str(p) for p in site_files], site_url=site_url)
        pages = list(ingested.get("pages") or [])
        pages_ingested = len(pages)
        extracted = interview.extract_evidence_from_site_content(pages, site_url=site_url)
        site_profile = extracted.get("site_profile") or {}
        if isinstance(site_profile, dict) and site_profile.get("site_type"):
            resolved_site_type = str(site_profile["site_type"])
        extracted_items = list(extracted.get("extracted_evidence") or [])

    combined_items: list[dict[str, Any]] = []
    if handoff_evidence:
        for item in handoff_evidence:
            if not isinstance(item, dict):
                continue
            stmt = str(item.get("statement") or "").strip()
            if not stmt:
                continue
            combined_items.append(
                {
                    "type": str(item.get("type") or "other"),
                    "statement": stmt,
                    "source": str(item.get("source") or "").strip(),
                    "verified": bool(item["verified"]) if "verified" in item else True,
                }
            )

    if evidence_file is not None and evidence_raw_payload is not None:
        norm = sd.normalize_first_party_evidence(evidence_raw_payload)
        for item in norm.get("canonical_items") or []:
            if isinstance(item, dict) and (item.get("statement") or "").strip():
                combined_items.append(
                    {
                        "type": str(item.get("type") or "other"),
                        "statement": str(item.get("statement") or "").strip(),
                        "source": str(item.get("source") or "").strip(),
                        "verified": True,
                    }
                )

    seen_statements = {it["statement"].lower() for it in combined_items}
    for item in extracted_items:
        if not isinstance(item, dict):
            continue
        stmt = str(item.get("statement") or "").strip()
        src = str(item.get("source") or "").strip()
        if not stmt or not src or stmt.lower() in seen_statements:
            continue
        seen_statements.add(stmt.lower())
        combined_items.append(
            {
                "type": str(item.get("type") or "other"),
                "statement": stmt,
                "source": src,
                "verified": True,
            }
        )

    resolved_evidence_path: Path | None = None
    if combined_items:
        stage_dir.mkdir(parents=True, exist_ok=True)
        resolved_evidence_path = stage_dir / "resolved_first_party_evidence.json"
        resolved_evidence_path.write_text(
            json.dumps(
                {
                    "site_url": site_url,
                    "site_type": resolved_site_type,
                    "first_party_evidence": combined_items,
                },
                indent=2,
                ensure_ascii=False,
                allow_nan=False,
            )
            + "\n",
            encoding="utf-8",
        )

    return {
        "site_type": resolved_site_type,
        "pages_ingested": pages_ingested,
        "extracted_count": len(extracted_items),
        "resolved_count": len(combined_items),
        "resolved_items": combined_items,
        "resolved_evidence_path": resolved_evidence_path,
    }


def _extract_rendered_proof_section(article_md: str) -> str:
    """Extract the rendered First-Party Proof block from compiled `article.md` for L4-904 gating."""
    marker = "Verified First-Party Proof, Case Evidence & Data"
    idx = article_md.find(marker)
    if idx < 0:
        return article_md
    # Rewind to the start of the line containing the marker
    line_start = article_md.rfind("\n", 0, idx)
    tail = article_md[line_start + 1 :] if line_start >= 0 else article_md
    lines: list[str] = []
    saw_bullet = False
    for line in tail.splitlines():
        if lines and line.lstrip().startswith("#"):
            break
        if saw_bullet and line.strip() and not line.lstrip().startswith(("-", "*")):
            break
        if line.lstrip().startswith(("-", "*")):
            saw_bullet = True
        lines.append(line)
    return "\n".join(lines).strip() or article_md


def run_offline_pipeline(
    *,
    keyword: str | None = None,
    output_dir: str | Path,
    html_files: Sequence[str | Path] = (),
    target_url: str | None = None,
    site_url: str | None = None,
    own_domain: str | None = None,
    location: str | None = None,
    country: str | None = None,
    archetype: str | None = None,
    include_doctor: bool = True,
    strict_gate: bool = False,
    evidence_file: str | Path | None = None,
    site_files: Sequence[str | Path] = (),
    handoff_file: str | Path | None = None,
    handoff_zip: str | Path | None = None,
    handoff_page_id: str | None = None,
) -> dict[str, Any]:
    """Execute all 4 offline local pipeline stages inside `output_dir` and return a strict report."""
    started_total = time.perf_counter()

    if handoff_file is not None and handoff_zip is not None:
        raise PipelineInputError("--handoff-file and --handoff-zip are mutually exclusive.")
    if handoff_page_id is not None and handoff_zip is None:
        raise PipelineInputError("--handoff-page-id requires --handoff-zip.")

    validated_handoff_file: Path | None = None
    validated_handoff_zip: Path | None = None
    handoff_zip_sha256: str | None = None
    handoff_zip_member: str | None = None
    handoff_sha256: str | None = None
    handoff_payload: dict[str, Any] | None = None
    handoff_user_input: dict[str, Any] | None = None
    handoff_research_brief: dict[str, Any] | None = None
    handoff_first_party_evidence: list[Any] = []
    brief_meta: dict[str, str] = {}
    handoff_source_label = "--handoff-zip" if handoff_zip is not None else "--handoff-file"

    if handoff_file is not None:
        validated_handoff_file, handoff_sha256, handoff_payload = _load_and_validate_handoff_file(handoff_file)
        handoff_user_input = handoff_payload["user_input"]
        handoff_research_brief = handoff_payload["research_brief"]
        handoff_first_party_evidence = handoff_user_input["first_party_evidence"]
        brief_meta = _extract_raw_brief_metadata(handoff_user_input["raw_brief"])
    elif handoff_zip is not None:
        (
            validated_handoff_zip,
            handoff_zip_sha256,
            handoff_zip_member,
            handoff_sha256,
            handoff_payload,
        ) = _load_and_validate_handoff_zip(
            handoff_zip,
            handoff_page_id=handoff_page_id,
        )
        handoff_user_input = handoff_payload["user_input"]
        handoff_research_brief = handoff_payload["research_brief"]
        handoff_first_party_evidence = handoff_user_input["first_party_evidence"]
        brief_meta = _extract_raw_brief_metadata(handoff_user_input["raw_brief"])

    if keyword is not None:
        clean_keyword = _validate_keyword(keyword)
    elif handoff_research_brief is not None:
        clean_keyword = _validate_keyword(
            handoff_research_brief["keyword"],
            label=f"{handoff_source_label} research_brief.keyword",
        )
    else:
        raise PipelineInputError("--keyword is required unless --handoff-file or --handoff-zip is provided.")

    out_dir = _validate_path_arg(output_dir, "--output-dir")
    if out_dir.exists() and not out_dir.is_dir():
        raise PipelineInputError(f"--output-dir exists and is not a directory: {out_dir}")

    if archetype is not None:
        if archetype not in _ALLOWED_ARCHETYPES:
            raise PipelineInputError(f"Unsupported --archetype {archetype!r} (allowed: {', '.join(_ALLOWED_ARCHETYPES)}).")
        resolved_archetype = archetype
    elif brief_meta.get("archetype") in _ALLOWED_ARCHETYPES:
        resolved_archetype = brief_meta["archetype"]
    else:
        resolved_archetype = "informational_blog"

    resolved_location = (
        (location if location is not None else brief_meta.get("location") or "United Kingdom").strip()
        or "United Kingdom"
    )
    rb_country = (
        str(handoff_research_brief.get("country") or "").strip()
        if handoff_research_brief is not None
        else ""
    )
    resolved_country = (country if country is not None else rb_country or "gb").strip() or "gb"

    validated_html_files = [
        _validate_path_arg(raw_f, f"--html-file[{idx}]", must_exist_file=True)
        for idx, raw_f in enumerate(html_files)
    ]

    validated_site_files = [
        _validate_path_arg(raw_f, f"--site-files[{idx}]", must_exist=True)
        for idx, raw_f in enumerate(site_files)
    ]

    validated_evidence_file: Path | None = None
    evidence_raw_payload: Any = None
    if evidence_file is not None:
        validated_evidence_file = _validate_path_arg(evidence_file, "--evidence-file", must_exist_file=True)
        try:
            evidence_raw_payload = json.loads(
                validated_evidence_file.read_text(encoding="utf-8"),
                parse_constant=_reject_non_finite_constant,
            )
        except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
            raise PipelineInputError(f"Invalid or non-finite JSON in --evidence-file: {exc}") from exc
        if not isinstance(evidence_raw_payload, (dict, list)):
            raise PipelineInputError("--evidence-file must contain a JSON object or array.")

    clean_url: str | None = None
    url_host: str | None = None
    if target_url is not None:
        clean_url, url_host = _validate_url_arg(target_url, label="--url")

    clean_site_url: str | None = None
    site_url_host: str | None = None
    if site_url is not None:
        clean_site_url, site_url_host = _validate_url_arg(site_url, label="--site-url")

    ui_site_url: str | None = None
    ui_site_host: str | None = None
    if handoff_user_input is not None and handoff_user_input.get("site_url") is not None:
        raw_ui_url = handoff_user_input.get("site_url")
        if not isinstance(raw_ui_url, str):
            raise PipelineInputError(f"{handoff_source_label} user_input.site_url must be a string.")
        if raw_ui_url.strip():
            ui_site_url, ui_site_host = _validate_url_arg(
                raw_ui_url,
                label=f"{handoff_source_label} user_input.site_url",
            )

    rb_domain = ""
    if handoff_research_brief is not None and handoff_research_brief.get("own_domain") is not None:
        raw_rb_domain = handoff_research_brief.get("own_domain")
        if not isinstance(raw_rb_domain, str):
            raise PipelineInputError(f"{handoff_source_label} research_brief.own_domain must be a string.")
        rb_domain = raw_rb_domain.strip().lower()
        if rb_domain and (_has_control_or_null(rb_domain) or any(ch.isspace() for ch in rb_domain)):
            raise PipelineInputError(f"Invalid {handoff_source_label} research_brief.own_domain value.")

    resolved_domain = (
        own_domain or rb_domain or url_host or site_url_host or ui_site_host or "example.invalid"
    ).strip().lower()
    if not resolved_domain or _has_control_or_null(resolved_domain) or any(ch.isspace() for ch in resolved_domain):
        raise PipelineInputError("Invalid --domain value.")

    site_url_for_evidence, _ = _validate_url_arg(
        clean_site_url or clean_url or ui_site_url or f"https://{resolved_domain}",
        label="--site-url",
    )

    article_gate_mod, site_audit_mod, bundle_mod = _ensure_local_imports()
    out_dir.mkdir(parents=True, exist_ok=True)

    # Stage 1: Search Silo offline brief (or verbatim HANDOFF case)
    if handoff_payload is not None:
        stage1 = _run_stage1_handoff_file(
            handoff_payload=handoff_payload,
            own_domain=resolved_domain,
            country=resolved_country,
            stage_dir=out_dir / "stage1_search_silo",
            mode="handoff_zip" if validated_handoff_zip is not None else "handoff_file",
            handoff_sha256=handoff_sha256,
            handoff_zip=validated_handoff_zip,
            handoff_zip_sha256=handoff_zip_sha256,
            handoff_zip_member=handoff_zip_member,
        )
    else:
        stage1 = _run_stage1_search_silo_brief(
            keyword=clean_keyword,
            own_domain=resolved_domain,
            country=resolved_country,
            stage_dir=out_dir / "stage1_search_silo",
        )

    # Stage 1b: Resolve first-party evidence from --handoff-file, --evidence-file, and/or --site-files
    evidence_resolution = _resolve_evidence_inputs(
        evidence_file=validated_evidence_file,
        evidence_raw_payload=evidence_raw_payload,
        handoff_evidence=handoff_first_party_evidence if handoff_payload is not None else None,
        site_files=validated_site_files,
        site_url=site_url_for_evidence,
        stage_dir=out_dir / "stage2_waterfall",
    )

    # Stage 2: Waterfall offline article generation (--dry-run + optional evidence injection)
    stage2 = _run_stage2_waterfall_article(
        keyword=clean_keyword,
        own_domain=resolved_domain,
        location=resolved_location,
        archetype=resolved_archetype,
        stage_dir=out_dir / "stage2_waterfall",
        site_url=site_url_for_evidence,
        evidence_file=evidence_resolution["resolved_evidence_path"],
        site_description=brief_meta.get("site_description") or None,
        topics_outcome=brief_meta.get("topics_outcome") or None,
    )

    # Stage 3: Article quality gate + L4-904/L6-501/L6-502 evidence gate + optional offline site audit
    stage3_started = time.perf_counter()
    stage3_dir = out_dir / "stage3_quality_and_audit"
    stage3_dir.mkdir(parents=True, exist_ok=True)

    gate_report = article_gate_mod.evaluate_article_file(stage2["article_md_path"])
    gate_json_path = stage3_dir / "article_gate.json"
    article_gate_mod.write_report_json(gate_report, gate_json_path)

    evidence_gate_mod = _load_waterfall_module("wf_pipe_l4_904_evidence_gate", "l4_904_evidence_gate.py")
    article_md_text = Path(stage2["article_md_path"]).read_text(encoding="utf-8")
    proof_draft_text = _extract_rendered_proof_section(article_md_text)
    evidence_gate_result = evidence_gate_mod.evaluate_evidence_readiness(
        evidence_resolution["resolved_items"],
        site_type=evidence_resolution["site_type"],
        draft_text=proof_draft_text,
    )
    evidence_gate_json_path = stage3_dir / "l4_904_evidence_gate.json"
    evidence_gate_json_path.write_text(
        json.dumps(evidence_gate_result, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )

    site_audit_info: dict[str, Any] | None = None
    site_audit_json_path: Path | None = None
    if validated_html_files or clean_url is not None:
        audit_result = site_audit_mod.run_offline_site_audit(
            html_files=[str(p) for p in validated_html_files],
            target_url=clean_url,
            output_dir=str(stage3_dir),
        )
        site_audit_json_path = stage3_dir / site_audit_mod.AUDIT_JSON_FILENAME
        site_audit_info = {
            "ran": True,
            "overall_score": audit_result["summary"]["overall_score"],
            "overall_grade": audit_result["summary"]["overall_grade"],
            "pages_audited": audit_result["summary"]["pages_audited"],
            "total_issues": audit_result["summary"]["total_issues"],
            "audit_json_path": str(site_audit_json_path),
            "report_md_path": str(stage3_dir / site_audit_mod.AUDIT_REPORT_FILENAME),
        }
    else:
        site_audit_info = {"ran": False}

    stage3_ok = True if not strict_gate else bool(gate_report.get("ok"))
    stage3 = {
        "stage": "quality_gate_and_site_audit",
        "ok": stage3_ok,
        "elapsed_ms": round((time.perf_counter() - stage3_started) * 1000.0, 2),
        "article_gate": {
            "ok": bool(gate_report.get("ok")),
            "score": gate_report.get("score"),
            "passed_gates": gate_report.get("passed_gates"),
            "total_gates": gate_report.get("total_gates"),
            "report_path": str(gate_json_path),
        },
        "evidence_gate": {
            "l4_904_status": evidence_gate_result["l4_904_status"],
            "l6_501_status": evidence_gate_result["l6_501_status"],
            "l6_501_score": evidence_gate_result["l6_501_score"],
            "l6_502_status": evidence_gate_result["l6_502_status"],
            "site_type": evidence_resolution["site_type"],
            "pages_ingested": evidence_resolution["pages_ingested"],
            "evidence_items_used": evidence_resolution["resolved_count"],
            "report_path": str(evidence_gate_json_path),
        },
        "site_audit": site_audit_info,
    }

    # Stage 4: Offline handoff bundle packaging + automatic SHA-256 verification
    stage4_started = time.perf_counter()
    bundle_dir = out_dir / "handoff_bundle"
    primary_audit_path = site_audit_json_path if site_audit_json_path is not None else gate_json_path
    extra_artifacts: list[Path] = [Path(stage2["article_html_path"]), evidence_gate_json_path]
    if site_audit_json_path is not None:
        extra_artifacts.append(gate_json_path)
    if stage1.get("handoff_case_path"):
        extra_artifacts.append(Path(stage1["handoff_case_path"]))

    pkg_report = bundle_mod.package_handoff_bundle(
        output_dir=bundle_dir,
        brief_path=stage1["brief_path"],
        article_path=stage2["article_md_path"],
        audit_path=primary_audit_path,
        include_doctor=bool(include_doctor),
        extra_paths=extra_artifacts,
        bundle_name=f"Offline Pipeline — {clean_keyword}",
    )
    verify_report = bundle_mod.verify_handoff_bundle(bundle_dir)
    stage4_ok = bool(pkg_report.get("ok")) and bool(verify_report.get("ok"))
    stage4 = {
        "stage": "handoff_bundle_and_verify",
        "ok": stage4_ok,
        "elapsed_ms": round((time.perf_counter() - stage4_started) * 1000.0, 2),
        "bundle_dir": str(bundle_dir),
        "manifest_path": pkg_report["manifest_path"],
        "summary_path": pkg_report["summary_path"],
        "artifact_count": pkg_report["artifact_count"],
        "verified_count": verify_report["verified_count"],
        "failed_count": verify_report["failed_count"],
        "verify_ok": bool(verify_report["ok"]),
    }

    all_ok = bool(stage1["ok"] and stage2["ok"] and stage3["ok"] and stage4["ok"])
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "tool": "local_run_offline_pipeline",
        "status": "ok" if all_ok else "error",
        "ok": all_ok,
        "zero_gcp": True,
        "zero_network": True,
        "zero_paid_apis": True,
        "keyword": clean_keyword,
        "own_domain": resolved_domain,
        "l4_904_status": evidence_gate_result["l4_904_status"],
        "l6_501_score": evidence_gate_result["l6_501_score"],
        "l6_502_status": evidence_gate_result["l6_502_status"],
        "completed_at_utc": _utc_now_iso(),
        "elapsed_ms": round((time.perf_counter() - started_total) * 1000.0, 2),
        "output_dir": str(out_dir),
        "stages": {
            "stage1_search_silo_brief": stage1,
            "stage2_waterfall_article": stage2,
            "stage3_quality_and_audit": stage3,
            "stage4_handoff_bundle": stage4,
        },
    }
    if handoff_payload is not None and (validated_handoff_file is not None or validated_handoff_zip is not None):
        meta_obj = handoff_payload.get("_meta")
        meta_dict = meta_obj if isinstance(meta_obj, dict) else {}
        handoff_source: dict[str, Any] = {
            "filename": (
                validated_handoff_file.name
                if validated_handoff_file is not None
                else handoff_zip_member
            ),
            "sha256": handoff_sha256,
            "site_url": site_url_for_evidence,
            "map_page": str(meta_dict.get("map_page") or ""),
            "label": str(meta_dict.get("label") or ""),
            "priority": str(meta_dict.get("priority") or ""),
            "synthetic": meta_dict.get("synthetic") if isinstance(meta_dict.get("synthetic"), bool) else None,
            "first_party_evidence_count": len(handoff_first_party_evidence),
        }
        if validated_handoff_file is not None:
            handoff_source["handoff_file"] = str(validated_handoff_file)
        if validated_handoff_zip is not None:
            handoff_source["handoff_zip"] = str(validated_handoff_zip)
            handoff_source["handoff_zip_sha256"] = handoff_zip_sha256
            handoff_source["handoff_zip_member"] = handoff_zip_member
        report["handoff_source"] = handoff_source

    report_path = out_dir / REPORT_FILENAME
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    report["report_path"] = str(report_path)
    return report


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="local_run_offline_pipeline.py",
        description="One-command 4-stage offline local PC SEO/GEO pipeline runner (zero GCP / zero network).",
    )
    parser.add_argument(
        "--keyword",
        default=None,
        help="Target keyword for brief + Waterfall dry-run article (required unless --handoff-file or --handoff-zip is provided).",
    )
    parser.add_argument(
        "--handoff-file",
        default=None,
        help="Optional path to a Search Silo HANDOFF page-<id>.json file for offline Stages 1-4 execution.",
    )
    parser.add_argument(
        "--handoff-zip",
        default=None,
        help="Optional path to a Search Silo handoff-bundle.zip archive for offline Stages 1-4 execution.",
    )
    parser.add_argument(
        "--handoff-page-id",
        default=None,
        help="Optional page slug or page-<slug>.json selector inside --handoff-zip.",
    )
    parser.add_argument("--output-dir", required=True, help="Output directory for all 4 pipeline stages and handoff bundle.")
    parser.add_argument(
        "--html-file",
        action="append",
        default=[],
        help="Optional local HTML file(s) to audit with local_site_audit_cli.py (repeatable).",
    )
    parser.add_argument(
        "--evidence-file",
        default=None,
        help="Optional strict RFC-8259 JSON file of first-party evidence items injected into L1-000/L4-904.",
    )
    parser.add_argument(
        "--site-files",
        action="append",
        default=[],
        help="Optional local site HTML/MD/TXT/JSON file(s) or directory(ies) for offline evidence extraction (repeatable).",
    )
    parser.add_argument(
        "--url",
        default=None,
        help="Optional target URL for offline URL hygiene audit (no live HTTP requests).",
    )
    parser.add_argument(
        "--site-url",
        default=None,
        help="Optional target site URL for Stage 2 attribution (defaults to user_input.site_url or https://{own_domain} with --handoff-file).",
    )
    parser.add_argument("--domain", default=None, help="Optional own domain (defaults to --url host or example.invalid).")
    parser.add_argument("--location", default=None, help="Target geography for Waterfall brief (default: United Kingdom).")
    parser.add_argument("--country", default=None, help="Country code for Search Silo brief (default: gb).")
    parser.add_argument(
        "--archetype",
        choices=_ALLOWED_ARCHETYPES,
        default=None,
        help="Waterfall content archetype (default: informational_blog).",
    )
    parser.add_argument(
        "--no-doctor",
        action="store_true",
        help="Skip capturing local_doctor snapshot in the handoff bundle.",
    )
    parser.add_argument(
        "--strict-gate",
        action="store_true",
        help="Exit 1 if local_article_gate_cli.py reports ok=false on the generated dry-run draft.",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Emit strict RFC-8259 JSON summary to stdout.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        report = run_offline_pipeline(
            keyword=args.keyword,
            output_dir=args.output_dir,
            html_files=args.html_file,
            target_url=args.url,
            site_url=args.site_url,
            own_domain=args.domain,
            location=args.location,
            country=args.country,
            archetype=args.archetype,
            include_doctor=not bool(args.no_doctor),
            strict_gate=bool(args.strict_gate),
            evidence_file=args.evidence_file,
            site_files=args.site_files,
            handoff_file=args.handoff_file,
            handoff_zip=args.handoff_zip,
            handoff_page_id=args.handoff_page_id,
        )
    except PipelineInputError as exc:
        err = {
            "schema_version": SCHEMA_VERSION,
            "tool": "local_run_offline_pipeline",
            "status": "error",
            "ok": False,
            "zero_gcp": True,
            "zero_network": True,
            "zero_paid_apis": True,
            "error": str(exc),
        }
        if args.json_output:
            print(json.dumps(err, indent=2, ensure_ascii=False, allow_nan=False))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        err = {
            "schema_version": SCHEMA_VERSION,
            "tool": "local_run_offline_pipeline",
            "status": "error",
            "ok": False,
            "zero_gcp": True,
            "zero_network": True,
            "zero_paid_apis": True,
            "error": f"{type(exc).__name__}: {exc}",
        }
        if args.json_output:
            print(json.dumps(err, indent=2, ensure_ascii=False, allow_nan=False))
        else:
            print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    if args.json_output:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        s3 = report["stages"]["stage3_quality_and_audit"]
        s4 = report["stages"]["stage4_handoff_bundle"]
        print(
            f"[local-offline-pipeline] {report['status'].upper()} ({report['elapsed_ms']:.1f}ms) | "
            f"article_gate={s3['article_gate']['score']}/100 | "
            f"site_audit_ran={s3['site_audit']['ran']} | "
            f"bundle_verified={s4['verified_count']}/{s4['artifact_count']}"
        )
        print(f"  bundle: {s4['bundle_dir']}")
        print(f"  report: {report['report_path']}")

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
