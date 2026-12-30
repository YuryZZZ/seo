#!/usr/bin/env python3
"""Standalone Offline Waterfall Article Quality Gate CLI (`local_article_gate_cli.py`, TASK-258).

Evaluates any local Waterfall article Markdown (`.md`/`.txt`) or JSON (`.json`) file
against deterministic offline SEO/GEO quality gates with zero GCP, zero external
network, and zero paid APIs:

  1. `strict_json_format`        — Strict RFC-8259 JSON check (rejects NaN/Infinity for `.json`)
  2. `word_count_floor`          — Prose word count >= configurable floor (default 300)
  3. `h1_uniqueness`             — Exactly one H1 heading outside fenced code blocks
  4. `h2_structure`              — At least N H2 section headings (default 2)
  5. `meta_title_bounds`         — Meta title length within bounds (default 25..65 chars)
  6. `meta_description_bounds`   — Meta description length within bounds (default 70..165 chars)
  7. `no_forbidden_placeholders` — Zero TODO / TBD / FIXME / [INSERT...] / HOLD DRAFT /
                                   LOREM IPSUM / unfilled `{{...}}` template markers

Outputs:
  - Deterministic score (0..100), per-gate pass/fail details, SHA-256 file & content
    fingerprints, UTC ISO-8601 timestamp (`datetime.now(timezone.utc)`), and `zero_gcp: true`.
  - Strict RFC-8259 JSON (`allow_nan=False`) to stdout under `--json` and/or to disk
    via `--output-json`.

Exit codes:
  0 — Article passed all quality gates (`ok=true`)
  1 — Article failed one or more quality gates (`ok=false`)
  2 — Invalid arguments, unsafe/missing path, or unreadable/non-finite JSON input
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from typing import Any, Mapping, Sequence

SCHEMA_VERSION = "local_article_gate_v1"
DEFAULT_MIN_WORDS = 300
DEFAULT_MIN_H2 = 2
DEFAULT_TITLE_MIN = 25
DEFAULT_TITLE_MAX = 65
DEFAULT_DESC_MIN = 70
DEFAULT_DESC_MAX = 165
DEFAULT_MIN_SCORE = 80.0

_FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?", re.DOTALL)
_HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*$")
_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*")

_FORBIDDEN_PLACEHOLDER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("TODO", re.compile(r"\bTODO\b", re.IGNORECASE)),
    ("TBD", re.compile(r"\bTBD\b", re.IGNORECASE)),
    ("FIXME", re.compile(r"\bFIXME\b", re.IGNORECASE)),
    ("HOLD_DRAFT", re.compile(r"\bHOLD\s+DRAFT\b", re.IGNORECASE)),
    ("DO_NOT_PUBLISH", re.compile(r"\bDO\s+NOT\s+PUBLISH\b", re.IGNORECASE)),
    ("LOREM_IPSUM", re.compile(r"\bLOREM\s+IPSUM\b", re.IGNORECASE)),
    ("BRACKET_INSERT", re.compile(r"\[(?:INSERT|PLACEHOLDER|YOUR\s+|ADD\s+|COMPANY|BRAND)[^\]]*\]?", re.IGNORECASE)),
    ("UNFILLED_MUSTACHE", re.compile(r"\{\{[^{}]{1,80}\}\}")),
)


class ArticleGateInputError(ValueError):
    """Raised when CLI paths, files, or JSON inputs are unsafe or unreadable."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token}")


def _has_control_or_null(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def _validate_path_arg(
    raw: str | Path,
    label: str,
    *,
    base_dir: Path | None = None,
) -> Path:
    """Validate path against null bytes, control chars, parent traversal, and optional base-dir escape."""
    if isinstance(raw, Path):
        raw_str = str(raw)
    elif isinstance(raw, str):
        raw_str = raw
    else:
        raise ArticleGateInputError(f"{label} must be a path string.")

    if not raw_str or not raw_str.strip():
        raise ArticleGateInputError(f"{label} must not be empty.")
    if "\x00" in raw_str or _has_control_or_null(raw_str):
        raise ArticleGateInputError(f"{label} contains forbidden null or control characters.")

    raw_path = Path(raw_str)
    if ".." in raw_path.parts:
        raise ArticleGateInputError(f"{label} must not contain parent-directory traversal ('..').")

    try:
        resolved = raw_path.expanduser().resolve()
    except (OSError, ValueError) as exc:
        raise ArticleGateInputError(f"Invalid {label}: {exc}") from exc

    if base_dir is not None:
        try:
            resolved_base = base_dir.expanduser().resolve()
        except (OSError, ValueError) as exc:
            raise ArticleGateInputError(f"Invalid base_dir: {exc}") from exc
        if not resolved.is_relative_to(resolved_base):
            raise ArticleGateInputError(f"{label} escapes allowed base directory '{resolved_base}'.")

    return resolved


def _parse_frontmatter(markdown_text: str) -> tuple[dict[str, str], str]:
    """Extract simple `key: value` YAML frontmatter if present at top of Markdown."""
    match = _FRONTMATTER_RE.match(markdown_text)
    if not match:
        return {}, markdown_text

    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, val = stripped.split(":", 1)
        clean_key = key.strip().lower()
        clean_val = val.strip().strip('"').strip("'").strip()
        if clean_key and clean_val:
            meta[clean_key] = clean_val

    return meta, markdown_text[match.end() :]


def _first_non_empty_str(mapping: Mapping[str, Any], keys: Sequence[str]) -> str:
    for key in keys:
        val = mapping.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _extract_from_json_payload(payload: dict[str, Any]) -> tuple[str, str, str]:
    """Extract `(markdown_body, meta_title, meta_description)` from Waterfall article JSON."""
    nested_dicts: list[Mapping[str, Any]] = [payload]
    for subkey in ("article", "rendered", "metadata", "seo", "meta", "result", "output"):
        sub = payload.get(subkey)
        if isinstance(sub, dict):
            nested_dicts.append(sub)

    body_keys = (
        "article_markdown",
        "masterpiece_markdown",
        "final_article",
        "draft_markdown",
        "body_markdown",
        "content_markdown",
        "markdown",
        "body",
        "content",
        "article",
    )
    title_keys = ("meta_title", "seo_title", "title", "headline", "h1")
    desc_keys = ("meta_description", "seo_description", "description", "summary")

    body = ""
    for d in nested_dicts:
        body = _first_non_empty_str(d, body_keys)
        if body:
            break

    meta_title = ""
    for d in nested_dicts:
        meta_title = _first_non_empty_str(d, title_keys)
        if meta_title:
            break

    meta_desc = ""
    for d in nested_dicts:
        meta_desc = _first_non_empty_str(d, desc_keys)
        if meta_desc:
            break

    # Fall back to frontmatter inside embedded markdown if present
    fm, stripped_body = _parse_frontmatter(body)
    if not meta_title:
        meta_title = _first_non_empty_str(fm, ("meta_title", "seo_title", "title"))
    if not meta_desc:
        meta_desc = _first_non_empty_str(fm, ("meta_description", "seo_description", "description"))

    return stripped_body, meta_title, meta_desc


def _analyze_markdown_structure(body: str) -> dict[str, Any]:
    """Parse headings and prose words while ignoring fenced code blocks."""
    h1_headings: list[str] = []
    h2_headings: list[str] = []
    h3_headings: list[str] = []
    prose_lines: list[str] = []
    in_fence = False

    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue

        m = _HEADING_RE.match(stripped)
        if m:
            level = len(m.group(1))
            text = m.group(2).strip()
            if level == 1:
                h1_headings.append(text)
            elif level == 2:
                h2_headings.append(text)
            elif level == 3:
                h3_headings.append(text)
            prose_lines.append(text)
        else:
            prose_lines.append(line)

    words = _WORD_RE.findall("\n".join(prose_lines))
    return {
        "word_count": len(words),
        "h1_headings": h1_headings,
        "h2_headings": h2_headings,
        "h3_headings": h3_headings,
    }


def _find_placeholders(*texts: str) -> list[dict[str, str]]:
    """Detect forbidden draft/template placeholder markers across title, description, and body."""
    combined = "\n".join(t for t in texts if t)
    hits: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for label, pattern in _FORBIDDEN_PLACEHOLDER_PATTERNS:
        for match in pattern.finditer(combined):
            snippet = match.group(0)[:80]
            key = (label, snippet.lower())
            if key not in seen:
                seen.add(key)
                hits.append({"rule": label, "match": snippet})
            if len(hits) >= 20:
                return hits
    return hits


def evaluate_article_file(
    article_path: str | Path,
    *,
    base_dir: Path | None = None,
    min_words: int = DEFAULT_MIN_WORDS,
    min_h2: int = DEFAULT_MIN_H2,
    title_min: int = DEFAULT_TITLE_MIN,
    title_max: int = DEFAULT_TITLE_MAX,
    desc_min: int = DEFAULT_DESC_MIN,
    desc_max: int = DEFAULT_DESC_MAX,
    min_score: float = DEFAULT_MIN_SCORE,
) -> dict[str, Any]:
    """Evaluate a local Waterfall article `.md` or `.json` file against offline quality gates."""
    if min_words < 0 or min_h2 < 0 or title_min < 0 or title_max < title_min or desc_min < 0 or desc_max < desc_min:
        raise ArticleGateInputError("Invalid numeric gate bounds.")
    if not math.isfinite(min_score) or not (0.0 <= min_score <= 100.0):
        raise ArticleGateInputError("min_score must be a finite number between 0 and 100.")

    resolved = _validate_path_arg(article_path, "article", base_dir=base_dir)
    if not resolved.exists():
        raise ArticleGateInputError(f"Article file not found: {resolved}")
    if not resolved.is_file():
        raise ArticleGateInputError(f"Article path is not a regular file: {resolved}")

    try:
        raw_bytes = resolved.read_bytes()
    except OSError as exc:
        raise ArticleGateInputError(f"Unable to read article file: {exc}") from exc

    try:
        raw_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ArticleGateInputError(f"Article file is not valid UTF-8: {exc}") from exc

    file_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    is_json = resolved.suffix.lower() == ".json"

    if is_json:
        try:
            parsed = json.loads(raw_text, parse_constant=_reject_non_finite_constant)
        except (ValueError, RecursionError) as exc:
            raise ArticleGateInputError(f"Invalid or non-finite RFC-8259 JSON in article file: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ArticleGateInputError("JSON article root must be a JSON object.")
        body, meta_title, meta_desc = _extract_from_json_payload(parsed)
        source_format = "json"
    else:
        fm, body = _parse_frontmatter(raw_text)
        meta_title = _first_non_empty_str(fm, ("meta_title", "seo_title", "title"))
        meta_desc = _first_non_empty_str(fm, ("meta_description", "seo_description", "description"))
        source_format = "markdown"

    structure = _analyze_markdown_structure(body)
    h1_headings: list[str] = structure["h1_headings"]
    h2_headings: list[str] = structure["h2_headings"]
    h3_headings: list[str] = structure["h3_headings"]
    word_count: int = structure["word_count"]

    effective_title = meta_title or (h1_headings[0] if h1_headings else "")
    title_len = len(effective_title)
    desc_len = len(meta_desc)

    placeholder_hits = _find_placeholders(effective_title, meta_desc, body)
    content_sha256 = hashlib.sha256(body.strip().encode("utf-8")).hexdigest()

    gates: list[dict[str, Any]] = []

    def _add_gate(gate_id: str, passed: bool, weight: int, detail: str) -> None:
        gates.append(
            {
                "id": gate_id,
                "passed": bool(passed),
                "weight": weight,
                "earned": weight if passed else 0,
                "detail": detail,
            }
        )

    _add_gate(
        "strict_json_format",
        True,
        10,
        "Strict RFC-8259 JSON verified (no NaN/Infinity)." if is_json else "UTF-8 Markdown input verified.",
    )
    _add_gate(
        "word_count_floor",
        word_count >= min_words,
        20,
        f"word_count={word_count} (min={min_words})",
    )
    _add_gate(
        "h1_uniqueness",
        len(h1_headings) == 1,
        15,
        f"h1_count={len(h1_headings)} (expected exactly 1)",
    )
    _add_gate(
        "h2_structure",
        len(h2_headings) >= min_h2,
        15,
        f"h2_count={len(h2_headings)} (min={min_h2})",
    )
    _add_gate(
        "meta_title_bounds",
        title_min <= title_len <= title_max,
        15,
        f"meta_title_length={title_len} (bounds={title_min}..{title_max})",
    )
    _add_gate(
        "meta_description_bounds",
        desc_min <= desc_len <= desc_max,
        10,
        f"meta_description_length={desc_len} (bounds={desc_min}..{desc_max})",
    )
    _add_gate(
        "no_forbidden_placeholders",
        len(placeholder_hits) == 0,
        15,
        "No forbidden placeholder markers detected."
        if not placeholder_hits
        else f"Found {len(placeholder_hits)} forbidden placeholder(s): "
        + ", ".join(h["rule"] for h in placeholder_hits[:5]),
    )

    total_weight = sum(g["weight"] for g in gates)
    earned_weight = sum(g["earned"] for g in gates)
    score = round((earned_weight / total_weight) * 100.0, 2) if total_weight > 0 else 0.0

    failed_gates = [g["id"] for g in gates if not g["passed"]]
    all_gates_passed = len(failed_gates) == 0
    overall_ok = all_gates_passed and score >= min_score

    return {
        "schema_version": SCHEMA_VERSION,
        "tool": "local_article_gate_cli",
        "ok": overall_ok,
        "status": "pass" if overall_ok else "fail",
        "zero_gcp": True,
        "zero_network": True,
        "zero_paid_apis": True,
        "evaluated_at_utc": _utc_now_iso(),
        "article_file": resolved.name,
        "source_format": source_format,
        "file_bytes": len(raw_bytes),
        "sha256_file": file_sha256,
        "sha256_content": content_sha256,
        "score": score,
        "min_score": min_score,
        "passed_gates": len(gates) - len(failed_gates),
        "total_gates": len(gates),
        "failed_gates": failed_gates,
        "metrics": {
            "word_count": word_count,
            "h1_count": len(h1_headings),
            "h2_count": len(h2_headings),
            "h3_count": len(h3_headings),
            "meta_title": effective_title,
            "meta_title_length": title_len,
            "meta_description": meta_desc,
            "meta_description_length": desc_len,
            "placeholder_hits": placeholder_hits,
        },
        "gates": gates,
    }


def write_report_json(
    report: Mapping[str, Any],
    output_json: str | Path,
    *,
    base_dir: Path | None = None,
) -> Path:
    """Write report to disk as strict RFC-8259 JSON (`allow_nan=False`)."""
    out_path = _validate_path_arg(output_json, "output_json", base_dir=base_dir)
    if out_path.exists() and out_path.is_dir():
        raise ArticleGateInputError(f"output_json cannot be a directory: {out_path}")

    encoded = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(encoded, encoding="utf-8")
    except OSError as exc:
        raise ArticleGateInputError(f"Failed writing output_json: {exc}") from exc
    return out_path


def format_human_report(report: Mapping[str, Any]) -> str:
    """Render an operator-friendly text summary of the article gate evaluation."""
    lines: list[str] = [
        f"Local Article Quality Gate — file={report['article_file']} format={report['source_format']} "
        f"status={report['status'].upper()} score={report['score']}/100 zero_gcp={report['zero_gcp']}",
        f"SHA-256 (file):    {report['sha256_file']}",
        f"SHA-256 (content): {report['sha256_content']}",
    ]
    for gate in report.get("gates", []):
        tag = "PASS" if gate["passed"] else "FAIL"
        lines.append(f"  [{tag}] {gate['id']:<26} ({gate['earned']:>2}/{gate['weight']:<2})  {gate['detail']}")
    lines.append(
        f"Summary: passed={report['passed_gates']}/{report['total_gates']} "
        f"score={report['score']} ok={report['ok']}"
    )
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Offline zero-GCP Waterfall article SEO/GEO quality gate CLI.",
    )
    parser.add_argument(
        "--article",
        required=True,
        help="Path to local Waterfall article Markdown (.md/.txt) or JSON (.json) file.",
    )
    parser.add_argument(
        "--output-json",
        default=None,
        help="Optional output path to save strict RFC-8259 JSON report.",
    )
    parser.add_argument(
        "--base-dir",
        default=None,
        help="Optional confinement directory; rejects article/output paths escaping it.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit strict RFC-8259 JSON report to stdout.",
    )
    parser.add_argument("--min-words", type=int, default=DEFAULT_MIN_WORDS, help=f"Minimum prose words (default: {DEFAULT_MIN_WORDS}).")
    parser.add_argument("--min-h2", type=int, default=DEFAULT_MIN_H2, help=f"Minimum H2 headings (default: {DEFAULT_MIN_H2}).")
    parser.add_argument("--title-min", type=int, default=DEFAULT_TITLE_MIN, help=f"Minimum meta title chars (default: {DEFAULT_TITLE_MIN}).")
    parser.add_argument("--title-max", type=int, default=DEFAULT_TITLE_MAX, help=f"Maximum meta title chars (default: {DEFAULT_TITLE_MAX}).")
    parser.add_argument("--desc-min", type=int, default=DEFAULT_DESC_MIN, help=f"Minimum meta description chars (default: {DEFAULT_DESC_MIN}).")
    parser.add_argument("--desc-max", type=int, default=DEFAULT_DESC_MAX, help=f"Maximum meta description chars (default: {DEFAULT_DESC_MAX}).")
    parser.add_argument("--min-score", type=float, default=DEFAULT_MIN_SCORE, help=f"Minimum passing score 0..100 (default: {DEFAULT_MIN_SCORE}).")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        base_dir = _validate_path_arg(args.base_dir, "base_dir") if args.base_dir else None
        report = evaluate_article_file(
            args.article,
            base_dir=base_dir,
            min_words=args.min_words,
            min_h2=args.min_h2,
            title_min=args.title_min,
            title_max=args.title_max,
            desc_min=args.desc_min,
            desc_max=args.desc_max,
            min_score=args.min_score,
        )
        if args.output_json:
            saved = write_report_json(report, args.output_json, base_dir=base_dir)
            report["output_json_written"] = saved.name
    except ArticleGateInputError as exc:
        err_payload = {
            "schema_version": SCHEMA_VERSION,
            "tool": "local_article_gate_cli",
            "ok": False,
            "status": "error",
            "zero_gcp": True,
            "error": str(exc),
        }
        if args.json_output:
            print(json.dumps(err_payload, indent=2, allow_nan=False))
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json_output:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        print(format_human_report(report))

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
