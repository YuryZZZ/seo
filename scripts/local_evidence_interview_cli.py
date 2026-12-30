#!/usr/bin/env python3
"""Interactive & Batch Per-Site Evidence Interview CLI (`local_evidence_interview_cli.py`, TASK-273).

Chains the full offline per-website first-party evidence discovery workflow:
  1. `site_evidence_crawler`       -> ingest local HTML/MD/TXT/JSON drops and/or polite 403-resilient crawl
  2. `evidence_interview_engine`   -> auto-extract candidate claims & generate site-/keyword-specific Q&A
  3. `LocalStateStore` Vault       -> persist per-domain verified evidence & interview sessions (when `--vault-dir` set)
  4. `l4_904_evidence_gate`        -> deterministic L4-904 / L6-501 / L6-502 readiness & gap evaluation
  5. `--export-evidence <path>`    -> write strict RFC-8259 `first_party_evidence.json` consumable by
                                      `local_generate_article.py --evidence-file` and
                                      `local_run_offline_pipeline.py --evidence-file`

Safety guarantees:
  - Zero GCP / zero paid APIs.
  - Strict RFC-8259 JSON (`allow_nan=False` on output, `parse_constant` rejecting `NaN`/`Infinity` on input).
  - All `urlparse()` / `.port` accesses guarded inside `try/except ValueError`.
  - Timezone-aware UTC ISO-8601 timestamps (`datetime.now(timezone.utc)`).
  - Null-byte, control-character, and `..` path-traversal guards on all file paths.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import urlparse, urlunparse

REPO_ROOT = Path(__file__).resolve().parents[1]
WATERFALL_SCRIPTS_DIR = REPO_ROOT / "waterfall-content-os" / "waterfall-content-os" / "scripts"

SCHEMA_VERSION = "local_evidence_interview_cli_v1"
EXPORT_SCHEMA_VERSION = "local_evidence_export_v1"
MAX_URL_LENGTH = 2048
_CTRL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


def _ensure_waterfall_scripts_on_path() -> None:
    path_str = str(WATERFALL_SCRIPTS_DIR)
    if path_str not in sys.path:
        sys.path.insert(0, path_str)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _strict_json_loads(raw: str) -> Any:
    """Parse JSON strictly per RFC-8259, rejecting NaN/Infinity/-Infinity."""
    def _reject_constant(token: str) -> Any:
        raise ValueError(f"Non-finite JSON constant rejected: {token!r}")

    return json.loads(raw, parse_constant=_reject_constant)


def _validate_safe_path(
    raw: str | os.PathLike[str],
    *,
    flag_name: str,
    must_exist: bool = False,
) -> Path:
    """Validate a filesystem path against null bytes, control chars, and `..` traversal."""
    text = os.fspath(raw) if isinstance(raw, (str, os.PathLike)) else ""
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{flag_name} must be a non-empty path")
    if _CTRL_CHAR_RE.search(text):
        raise ValueError(f"{flag_name} must not contain null bytes or control characters: {text!r}")
    candidate = Path(text.strip())
    if ".." in candidate.parts:
        raise ValueError(f"{flag_name} must not contain path traversal ('..'): {text!r}")
    resolved = candidate.resolve()
    if must_exist and not resolved.exists():
        raise ValueError(f"{flag_name} path does not exist: {text}")
    return resolved


def _validate_site_url(raw_url: str) -> tuple[str, str]:
    """Validate and normalize `--site-url`, returning `(normalized_url, normalized_domain)`."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise ValueError("--site-url must be a non-empty URL")
    cleaned = raw_url.strip()
    if len(cleaned) > MAX_URL_LENGTH:
        raise ValueError(f"--site-url exceeds maximum length ({MAX_URL_LENGTH})")
    if _CTRL_CHAR_RE.search(cleaned):
        raise ValueError("--site-url must not contain null bytes or control characters")
    if "://" not in cleaned and not cleaned.lower().startswith(("javascript:", "data:", "file:", "ftp:")):
        cleaned = f"https://{cleaned}"
    try:
        parsed = urlparse(cleaned)
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"Malformed --site-url {raw_url!r}: {exc}") from exc

    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"Unsupported --site-url scheme {scheme!r}; expected http or https")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("--site-url must not contain embedded userinfo credentials")
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise ValueError("--site-url must include a valid hostname")
    if port is not None and not (1 <= port <= 65535):
        raise ValueError(f"--site-url port out of range: {port}")

    netloc = f"[{hostname}]" if (":" in hostname and not hostname.startswith("[")) else hostname
    if port is not None and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{netloc}:{port}"
    normalized = urlunparse((scheme, netloc, parsed.path or "/", "", "", ""))
    domain = hostname[4:] if hostname.startswith("www.") else hostname
    return normalized, domain


def _load_answers_file(
    answers_path: Path,
    questions: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Load strict RFC-8259 JSON interview answers into normalized Q&A pair dicts."""
    if not answers_path.is_file():
        raise ValueError(f"--answers-file is not a readable file: {answers_path}")
    try:
        raw_text = answers_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"Failed reading --answers-file {answers_path}: {exc}") from exc
    try:
        payload = _strict_json_loads(raw_text)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Invalid strict JSON in --answers-file {answers_path}: {exc}") from exc

    by_id = {str(q.get("id") or ""): q for q in questions if isinstance(q, Mapping) and q.get("id")}
    by_cat = {
        str(q.get("category") or q.get("evidence_category") or "").lower(): q
        for q in questions
        if isinstance(q, Mapping) and (q.get("category") or q.get("evidence_category"))
    }

    raw_entries: list[dict[str, Any]] = []
    if isinstance(payload, list):
        for item in payload:
            if not isinstance(item, dict):
                raise ValueError("--answers-file list entries must be JSON objects")
            raw_entries.append(dict(item))
    elif isinstance(payload, dict):
        wrapped = None
        for key in ("answers", "qa_pairs", "items", "responses"):
            if key in payload:
                if not isinstance(payload[key], list):
                    raise ValueError(f"--answers-file key {key!r} must be a JSON list")
                wrapped = payload[key]
                break
        if wrapped is not None:
            for item in wrapped:
                if not isinstance(item, dict):
                    raise ValueError("--answers-file entries must be JSON objects")
                raw_entries.append(dict(item))
        else:
            # Map of question_id or category -> answer string or {"answer": ..., "source": ...}
            for k, v in payload.items():
                if isinstance(v, str):
                    raw_entries.append({"question_id": str(k), "answer": v})
                elif isinstance(v, dict):
                    entry = dict(v)
                    entry.setdefault("question_id", str(k))
                    raw_entries.append(entry)
                else:
                    raise ValueError(f"Unsupported answer value for key {k!r} in --answers-file")
    else:
        raise ValueError("--answers-file must contain a JSON object or list")

    normalized_pairs: list[dict[str, Any]] = []
    for entry in raw_entries:
        qid = str(entry.get("question_id") or entry.get("id") or "").strip()
        raw_cat = str(entry.get("category") or entry.get("evidence_category") or entry.get("type") or "").strip().lower()
        matched_q = by_id.get(qid) or by_cat.get(raw_cat) or by_cat.get(qid.lower())

        answer_text = str(entry.get("answer") or entry.get("statement") or entry.get("response") or "").strip()
        if not answer_text:
            continue
        source_text = str(entry.get("source") or entry.get("citation") or "").strip()
        question_text = str(entry.get("question") or (matched_q.get("question") if matched_q else "") or "").strip()
        category = (
            raw_cat
            or str((matched_q.get("category") or matched_q.get("evidence_category")) if matched_q else "").strip().lower()
            or "other"
        )
        normalized_pairs.append(
            {
                "question_id": qid or (str(matched_q.get("id")) if matched_q and matched_q.get("id") else ""),
                "question": question_text,
                "category": category,
                "answer": answer_text,
                "source": source_text,
            }
        )
    return normalized_pairs


def _prompt_interactive_answers(
    questions: Sequence[Mapping[str, Any]],
    *,
    input_fn: Callable[[str], str] = input,
    default_source: str = "",
) -> list[dict[str, Any]]:
    """Interactively prompt an operator for answers to tailored evidence questions."""
    qa_pairs: list[dict[str, Any]] = []
    for idx, q in enumerate(questions, start=1):
        q_text = str(q.get("question") or "").strip()
        if not q_text:
            continue
        cat = str(q.get("category") or q.get("evidence_category") or "other").strip().lower()
        qid = str(q.get("id") or f"q-{idx}")
        hint = str(q.get("answer_hint") or "").strip()
        prompt_header = f"\n[{idx}/{len(questions)}] ({cat}) {q_text}"
        if hint:
            prompt_header += f"\n  Hint: {hint}"
        try:
            ans = str(input_fn(f"{prompt_header}\n  Answer (leave blank to skip): ") or "").strip()
        except EOFError:
            break
        if not ans:
            continue
        try:
            src = str(
                input_fn(f"  Source/citation (default: {default_source or 'First-party interview'}): ") or ""
            ).strip()
        except EOFError:
            src = ""
        qa_pairs.append(
            {
                "question_id": qid,
                "question": q_text,
                "category": cat,
                "answer": ans,
                "source": src or default_source or "First-party owner interview",
            }
        )
    return qa_pairs


def _merge_verified_evidence(
    compiled_items: Sequence[Mapping[str, Any]],
    vault_items: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Merge newly compiled verified evidence with previously verified vault items, deduped."""
    merged: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for group in (compiled_items, vault_items):
        for item in group:
            if not isinstance(item, Mapping):
                continue
            stmt = str(item.get("statement") or "").strip()
            src = str(item.get("source") or "").strip()
            if not stmt or not src:
                continue
            key = (stmt.lower(), src.lower())
            if key in seen:
                continue
            seen.add(key)
            merged.append(
                {
                    "type": str(item.get("type") or "other").strip().lower() or "other",
                    "statement": stmt,
                    "source": src,
                    "verified": True,
                }
            )
    return merged


def _build_router_llm_callable(
    *,
    llm_router: Any = None,
    llm_model: str | None = None,
) -> tuple[Callable[[str], str] | None, str]:
    """Build an optional `llm_callable` backed by `local_llm_router.LocalLLMRouter`.

    Returns `(callable_or_none, fallback_reason)`. Never raises when no local LLM
    provider is configured; raises `ValueError` only for invalid/prohibited model names.
    """
    _ensure_waterfall_scripts_on_path()
    import local_llm_router  # noqa: PLC0415

    chosen_model: str | None = None
    if llm_model is not None:
        if not isinstance(llm_model, str):
            raise ValueError("--llm-model must be a string")
        cleaned = llm_model.strip()
        if _CTRL_CHAR_RE.search(cleaned):
            raise ValueError("--llm-model must not contain control characters")
        if cleaned and cleaned.lower() != "auto":
            if local_llm_router.is_prohibited_sft_model(cleaned):
                raise ValueError(
                    f"Model {cleaned!r} is a LegalAI Gemini SFT model and cannot be routed via local_llm_router"
                )
            chosen_model = cleaned

    router = llm_router if llm_router is not None else local_llm_router.LocalLLMRouter()
    try:
        candidates = router.select_candidates()
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"
    if not candidates:
        return None, "no_local_llm_provider_configured"

    def _call(prompt: str) -> str:
        res = router.complete(
            [
                {
                    "role": "system",
                    "content": (
                        "You are a factual SEO/GEO first-party evidence interviewer. "
                        "Return strictly valid RFC-8259 JSON only."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            model=chosen_model,
            temperature=0.2,
        )
        return str(res.get("content") or "")

    return _call, ""


def run_evidence_interview(
    *,
    site_url: str,
    keyword: str,
    local_files: Sequence[str | os.PathLike[str]] | None = None,
    crawl: bool = False,
    max_pages: int = 8,
    timeout_seconds: float = 8.0,
    answers_file: str | os.PathLike[str] | None = None,
    interactive: bool = False,
    verify_extracted: bool = False,
    vault_dir: str | os.PathLike[str] | None = None,
    export_evidence: str | os.PathLike[str] | None = None,
    use_ai_questions: bool = False,
    llm_model: str | None = None,
    llm_router: Any = None,
    fetcher: Callable[[str, float], tuple[int, Mapping[str, str], str]] | None = None,
    llm_callable: Callable[[str], Any] | None = None,
    input_fn: Callable[[str], str] = input,
) -> dict[str, Any]:
    """Execute the end-to-end per-site evidence discovery, interview, vault & L4-904 gate flow."""
    norm_site_url, domain = _validate_site_url(site_url)
    clean_keyword = str(keyword or "").strip()
    if not clean_keyword or _CTRL_CHAR_RE.search(clean_keyword):
        raise ValueError("--keyword must be a non-empty string without control characters")

    validated_local_files: list[str] = []
    if local_files:
        for raw_p in local_files:
            resolved = _validate_safe_path(raw_p, flag_name="--local-files", must_exist=True)
            validated_local_files.append(str(resolved))

    validated_answers_path: Path | None = None
    if answers_file is not None and str(answers_file).strip():
        validated_answers_path = _validate_safe_path(answers_file, flag_name="--answers-file", must_exist=True)

    validated_vault_dir: Path | None = None
    if vault_dir is not None and str(vault_dir).strip():
        validated_vault_dir = _validate_safe_path(vault_dir, flag_name="--vault-dir", must_exist=False)

    validated_export_path: Path | None = None
    if export_evidence is not None and str(export_evidence).strip():
        validated_export_path = _validate_safe_path(export_evidence, flag_name="--export-evidence", must_exist=False)

    _ensure_waterfall_scripts_on_path()
    import evidence_interview_engine as eie  # noqa: PLC0415
    import l4_904_evidence_gate as l4_gate  # noqa: PLC0415
    import local_state_store as lss  # noqa: PLC0415
    import site_evidence_crawler as crawler  # noqa: PLC0415

    # 1. Load existing verified evidence from vault (if --vault-dir provided)
    store = lss.LocalStateStore(validated_vault_dir) if validated_vault_dir is not None else None
    existing_vault_items: list[dict[str, Any]] = []
    if store is not None:
        vault_snap = store.get_site_evidence(norm_site_url, verified_only=True)
        existing_vault_items = list(vault_snap.get("first_party_evidence") or [])

    # 2. Ingest local files and/or run 403-resilient site crawl
    pages: list[dict[str, Any]] = []
    ingestion_errors: list[str] = []
    crawl_blocked = False
    crawl_blocked_reason = ""
    crawl_fallback_hint = ""
    modes_used: list[str] = []

    if validated_local_files:
        modes_used.append("local_file_drop")
        local_res = crawler.ingest_local_site_files(validated_local_files, site_url=norm_site_url)
        pages.extend(local_res.get("pages") or [])
        ingestion_errors.extend(local_res.get("errors") or [])

    if crawl:
        modes_used.append("web_crawl")
        crawl_res = crawler.crawl_site_pages(
            norm_site_url,
            max_pages=max_pages,
            timeout_seconds=timeout_seconds,
            fetcher=fetcher,
        )
        pages.extend(crawl_res.get("pages") or [])
        ingestion_errors.extend(crawl_res.get("errors") or [])
        crawl_blocked = bool(crawl_res.get("blocked"))
        crawl_blocked_reason = str(crawl_res.get("blocked_reason") or "")
        crawl_fallback_hint = str(crawl_res.get("fallback_hint") or "")

    # 3. Auto-extract candidate evidence from ingested pages
    extraction = eie.extract_evidence_from_site_content(pages, norm_site_url)
    site_profile = extraction.get("site_profile") if isinstance(extraction.get("site_profile"), dict) else {}
    extracted_candidates = list(extraction.get("extracted_evidence") or [])

    # 4. Generate tailored, per-website, per-keyword interview questions
    active_llm_callable = llm_callable
    router_fallback_reason = ""
    if active_llm_callable is None and use_ai_questions:
        active_llm_callable, router_fallback_reason = _build_router_llm_callable(
            llm_router=llm_router,
            llm_model=llm_model,
        )

    interview = eie.generate_tailored_questions(
        norm_site_url,
        clean_keyword,
        site_profile,
        extracted_candidates,
        existing_vault_items,
        llm_callable=active_llm_callable,
    )
    llm_fallback_reason = str(interview.get("llm_fallback_reason") or router_fallback_reason or "")
    questions = list(interview.get("questions") or [])
    site_type = str(interview.get("site_type") or site_profile.get("site_type") or "general")
    required_categories = list(interview.get("required_categories") or [])

    # 5. Collect answers from --answers-file and/or --interactive
    qa_pairs: list[dict[str, Any]] = []
    if validated_answers_path is not None:
        qa_pairs.extend(_load_answers_file(validated_answers_path, questions))
    if interactive and questions:
        qa_pairs.extend(
            _prompt_interactive_answers(
                questions,
                input_fn=input_fn,
                default_source=norm_site_url,
            )
        )

    verified_extracted: list[dict[str, Any]] = []
    if verify_extracted:
        for item in extracted_candidates:
            if isinstance(item, Mapping):
                copy_item = dict(item)
                copy_item["verified"] = True
                verified_extracted.append(copy_item)

    # 6. Compile answers + verified extracted claims into canonical first_party_evidence
    compiled = eie.compile_interview_answers_to_evidence(
        norm_site_url,
        qa_pairs,
        verified_extracted,
        site_type=site_type,
        required_categories=required_categories or None,
    )
    merged_evidence = _merge_verified_evidence(
        compiled.get("first_party_evidence") or [],
        existing_vault_items,
    )

    # 7. Evaluate deterministic L4-904 / L6-501 / L6-502 readiness gate
    gate_result = l4_gate.evaluate_evidence_readiness(
        merged_evidence,
        site_type=site_type,
    )

    # 8. Persist into LocalStateStore Evidence Vault (when --vault-dir supplied)
    vault_summary: dict[str, Any] = {"enabled": False}
    if store is not None:
        saved_res = (
            store.save_site_evidence(norm_site_url, merged_evidence, replace=False)
            if merged_evidence
            else store.get_site_evidence(norm_site_url, verified_only=True)
        )
        session_status = "completed" if gate_result.get("l4_904_status") == "PASS" else "in_progress"
        session_rec = store.save_interview_session(
            norm_site_url,
            clean_keyword,
            questions,
            qa_pairs,
            status=session_status,
        )
        vault_summary = {
            "enabled": True,
            "vault_dir": str(validated_vault_dir),
            "saved_count": int(saved_res.get("saved_count", len(merged_evidence))),
            "total_vault_items": int(saved_res.get("total_count", len(merged_evidence))),
            "session_id": session_rec.get("id"),
            "session_status": session_status,
        }

    # 9. Export canonical first_party_evidence.json for local_generate_article.py / local_run_offline_pipeline.py
    exported_path_str = ""
    export_sha256 = ""
    if validated_export_path is not None:
        validated_export_path.parent.mkdir(parents=True, exist_ok=True)
        canonical_bytes = json.dumps(
            merged_evidence,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
        export_sha256 = hashlib.sha256(canonical_bytes).hexdigest()
        # Write the pure canonical `{"first_party_evidence": [...]}` wrapper so
        # `site_discovery.normalize_first_party_evidence`, `local_generate_article.py --evidence-file`,
        # `local_run_offline_pipeline.py --evidence-file`, and `l4_904_evidence_gate.py`
        # all unwrap every verified item cleanly with zero flattening.
        export_payload = {
            "first_party_evidence": merged_evidence,
        }
        validated_export_path.write_text(
            json.dumps(export_payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        exported_path_str = str(validated_export_path)

    return {
        "schema_version": SCHEMA_VERSION,
        "ok": True,
        "zero_gcp": True,
        "site_url": norm_site_url,
        "domain": domain,
        "keyword": clean_keyword,
        "site_type": site_type,
        "timestamp_utc": _utc_now_iso(),
        "ingestion": {
            "modes_used": modes_used,
            "pages_ingested": len(pages),
            "roles_discovered": sorted({str(p.get("page_role") or "other") for p in pages}),
            "crawl_blocked": crawl_blocked,
            "crawl_blocked_reason": crawl_blocked_reason,
            "crawl_fallback_hint": crawl_fallback_hint,
            "errors": ingestion_errors,
        },
        "extraction": {
            "extracted_count": len(extracted_candidates),
            "categories_found": list(extraction.get("categories_found") or []),
            "verified_extracted_count": len(verified_extracted),
        },
        "interview": {
            "use_ai_questions": bool(use_ai_questions),
            "generation_mode": interview.get("generation_mode"),
            "llm_fallback_reason": llm_fallback_reason,
            "question_count": len(questions),
            "answers_collected": len(qa_pairs),
            "questions": questions,
        },
        "compiled": {
            "evidence_count": len(merged_evidence),
            "l4_904_ready": gate_result.get("l4_904_status") == "PASS",
            "sha256": export_sha256 or str(compiled.get("sha256") or ""),
            "first_party_evidence": merged_evidence,
        },
        "l4_904_gate": gate_result,
        "vault": vault_summary,
        "exported_evidence_path": exported_path_str,
    }


def format_human_summary(report: Mapping[str, Any]) -> str:
    gate = report.get("l4_904_gate") or {}
    ing = report.get("ingestion") or {}
    iv = report.get("interview") or {}
    comp = report.get("compiled") or {}
    lines = [
        f"Local Evidence Interview CLI — {report.get('domain')} | keyword={report.get('keyword')!r}",
        f"  site_type={report.get('site_type')} pages={ing.get('pages_ingested')} "
        f"questions={iv.get('question_count')} ({iv.get('generation_mode')}) answers={iv.get('answers_collected')} "
        f"verified_evidence={comp.get('evidence_count')}",
        f"  L4-904={gate.get('l4_904_status')} | L6-501={gate.get('l6_501_status')} "
        f"({gate.get('l6_501_score')}) | L6-502={gate.get('l6_502_status')}",
    ]
    if ing.get("crawl_blocked"):
        lines.append(f"  Crawl blocked: {ing.get('crawl_blocked_reason')}")
        lines.append(f"  Fallback hint: {ing.get('crawl_fallback_hint')}")
    if report.get("exported_evidence_path"):
        lines.append(f"  Exported evidence JSON: {report.get('exported_evidence_path')}")
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="local_evidence_interview_cli.py",
        description="Interactive & batch per-site first-party evidence discovery, Q&A vault & L4-904 export CLI.",
    )
    parser.add_argument("--site-url", required=True, help="Target website URL (e.g. https://example.co.uk).")
    parser.add_argument("--keyword", required=True, help="Target SEO/GEO focus keyword.")
    parser.add_argument(
        "--local-files",
        nargs="+",
        default=None,
        help="Optional local HTML/Markdown/TXT/JSON files or directories (offline / 403 fallback).",
    )
    parser.add_argument(
        "--crawl",
        action="store_true",
        help="Opt-in polite 403-resilient crawl of high-value site pages.",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=8,
        help="Maximum pages to crawl when --crawl is enabled (default: 8).",
    )
    parser.add_argument(
        "--answers-file",
        default=None,
        help="Optional strict RFC-8259 JSON file containing answers to tailored interview questions.",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Prompt interactively on stdin for answers to tailored questions.",
    )
    parser.add_argument(
        "--verify-extracted",
        action="store_true",
        help="Mark auto-extracted site evidence claims as user-verified.",
    )
    parser.add_argument(
        "--vault-dir",
        default=None,
        help="Optional LocalStateStore directory for persistent SQLite site evidence vault & sessions.",
    )
    parser.add_argument(
        "--export-evidence",
        default=None,
        help="Optional output path for canonical verified first_party_evidence.json.",
    )
    parser.add_argument(
        "--use-ai-questions",
        action="store_true",
        help=(
            "Use local_llm_router to author live AI site-specific follow-up questions "
            "(gracefully falls back to deterministic site-specific questions if no provider is configured)."
        ),
    )
    parser.add_argument(
        "--llm-model",
        default=None,
        help="Optional model override for --use-ai-questions (e.g. ollama/qwen2.5:7b or deepseek-chat).",
    )
    parser.add_argument(
        "--require-ready",
        action="store_true",
        help="Exit 1 if L4-904 readiness gate is not PASS (default exits 0 after discovery/export).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit strict RFC-8259 JSON output.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        report = run_evidence_interview(
            site_url=args.site_url,
            keyword=args.keyword,
            local_files=args.local_files,
            crawl=args.crawl,
            max_pages=args.max_pages,
            answers_file=args.answers_file,
            interactive=args.interactive,
            verify_extracted=args.verify_extracted,
            vault_dir=args.vault_dir,
            export_evidence=args.export_evidence,
            use_ai_questions=args.use_ai_questions,
            llm_model=args.llm_model,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json_output:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print(format_human_summary(report))

    if args.require_ready and (report.get("l4_904_gate") or {}).get("l4_904_status") != "PASS":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
