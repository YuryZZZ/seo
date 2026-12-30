#!/usr/bin/env python3
"""Read-only validator for waterfall column contracts (CONTRACT_FORMAT.md v1.0).

CLI:
    python scripts/validate_contracts.py --spec spec/spec.json --contracts contracts [--brief PATH] [--json]

Exit codes: 0 no failures, 1 at least one failure, 2 bad usage or unreadable input.
Standard library only (Python 3.10+). Nothing is written to disk.

Rule ids: R0, R0b, R1, R2, R3, R4, R5, R6, R7, R9, R10, R11 (see CONTRACT_FORMAT.md).
Notes (not failures) are used for R2 refs whose upstream stage is not loaded, and
for N1: optional reads from an upstream field_id where the column has no required
read from that field_id (an INSUFFICIENT_INPUT upstream would pass there as "(not provided)").
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from collections import Counter
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple

FORMAT_FILE_KEYS = ("stage", "contract_version", "columns")
FORMAT_COLUMN_KEYS = (
    "field_id",
    "field_name",
    "purpose",
    "reads",
    "output_schema",
    "on_missing_input",
    "system_instruction",
    "dynamic_prompt",
)
READ_KEYS = ("ref", "required", "why")
SYSTEM_INSTRUCTION_KEYS = ("role", "rules", "output_rule")
STATUS_ENUM = ["OK", "INSUFFICIENT_INPUT"]
STRING_OUTPUT_TYPES = ("string", "markdown", "text")
STRING_SHAPE_KEYS = {"status", "missing", "value"}
VENDOR_WORDS = (
    "gpt",
    "claude",
    "gemini",
    "openai",
    "anthropic",
    "qwen",
    "wan2",
    "happyhorse",
    "perplexity",
    "fish audio",
)
BRIEF_BULLET_RE = re.compile(r"^\s*-\s*(research_brief(?:\.[A-Za-z_][A-Za-z0-9_]*)+)")
TOKEN_RE = re.compile(r"\{\{\s*(.*?)\s*\}\}")
STAGE_RE = re.compile(r"^(L\d+)-")

Finding = Dict[str, Any]


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def parse_brief_fields(text: str) -> Set[str]:
    """Return the research_brief.xxx paths listed as bullets in BRIEF_FIELDS.md."""
    paths: Set[str] = set()
    for line in text.splitlines():
        match = BRIEF_BULLET_RE.match(line)
        if match:
            paths.add(match.group(1))
    return paths


def load_spec(path: str) -> List[dict]:
    with open(path, encoding="utf-8") as fh:
        try:
            data = json.load(fh)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}: invalid JSON: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("columns"), list):
        raise ValueError(f"{path}: expected an object with a top-level 'columns' list")
    return data["columns"]


def load_contracts(directory: str) -> Dict[str, Any]:
    """Load every contracts/L*.json present, keyed by the file stem (e.g. 'L1')."""
    if not os.path.isdir(directory):
        raise ValueError(f"contracts directory not found: {directory}")
    contracts: Dict[str, Any] = {}
    for path in sorted(glob.glob(os.path.join(directory, "L*.json"))):
        stage = os.path.splitext(os.path.basename(path))[0]
        with open(path, encoding="utf-8") as fh:
            try:
                contracts[stage] = json.load(fh)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}: invalid JSON: {exc}") from exc
    return contracts


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _finding(stage: Optional[str], field_id: Optional[str], rule: str, message: str) -> Finding:
    return {"stage": stage, "field_id": field_id, "rule": rule, "message": message}


def _stage_of(field_id: Any) -> Optional[str]:
    if not isinstance(field_id, str):
        return None
    match = STAGE_RE.match(field_id)
    return match.group(1) if match else None


def _stage_sort_key(stage: str) -> Tuple[int, str]:
    match = re.match(r"^L(\d+)$", stage)
    return (int(match.group(1)) if match else 10 ** 6, stage)


def _is_object_schema(node: Any) -> bool:
    if not isinstance(node, dict):
        return False
    node_type = node.get("type")
    if node_type == "object" or (isinstance(node_type, list) and "object" in node_type):
        return True
    return "properties" in node


def _is_array_schema(node: Any) -> bool:
    if not isinstance(node, dict):
        return False
    node_type = node.get("type")
    return node_type == "array" or (isinstance(node_type, list) and "array" in node_type)


def _iter_object_schemas(node: Any, path: str) -> Iterator[Tuple[str, dict]]:
    """Yield (path, schema) for every object schema at every depth."""
    if not isinstance(node, dict):
        return
    if _is_object_schema(node):
        yield path, node
    props = node.get("properties")
    if isinstance(props, dict):
        for key, child in props.items():
            yield from _iter_object_schemas(child, f"{path}.properties.{key}")
    if isinstance(node.get("items"), dict):
        yield from _iter_object_schemas(node["items"], f"{path}.items")


def _iter_strings(node: Any) -> Iterator[str]:
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield str(key)
            yield from _iter_strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _iter_strings(value)


def _resolve(schema: Any, segments: List[str]) -> bool:
    """Walk output_schema properties along a ref path; arrays are walked through items."""
    cur = schema
    for seg in segments:
        if _is_array_schema(cur):
            cur = cur.get("items")
            if seg == "items" or seg.isdigit():
                continue
        if not isinstance(cur, dict):
            return False
        props = cur.get("properties")
        if not isinstance(props, dict) or seg not in props:
            return False
        cur = props[seg]
    return True


# ---------------------------------------------------------------------------
# Rule groups
# ---------------------------------------------------------------------------

def _check_column_shape(col: dict, emit: Any) -> None:
    """R0: column has every key of the format, with the expected basic types."""
    missing = [key for key in FORMAT_COLUMN_KEYS if key not in col]
    if missing:
        emit("R0", f"column is missing keys: {', '.join(missing)}")
    if "field_name" in col and not isinstance(col["field_name"], str):
        emit("R0", "field_name must be a string")
    if "reads" in col:
        if not isinstance(col["reads"], list):
            emit("R0", "reads must be a list")
        else:
            for entry in col["reads"]:
                if not isinstance(entry, dict) or any(k not in entry for k in READ_KEYS):
                    emit("R0", "each reads entry needs ref, required and why")
                    break
    if "output_schema" in col and not isinstance(col["output_schema"], dict):
        emit("R0", "output_schema must be an object")
    if "system_instruction" in col:
        instr = col["system_instruction"]
        if not isinstance(instr, dict) or any(k not in instr for k in SYSTEM_INSTRUCTION_KEYS):
            emit("R0", "system_instruction needs role, rules and output_rule")
    if "dynamic_prompt" in col and not isinstance(col["dynamic_prompt"], str):
        emit("R0", "dynamic_prompt must be a string")


def _check_stage_columns(
    stage: str,
    contract_cols: List[Any],
    spec_stage_cols: List[dict],
    emit_for: Any,
) -> None:
    """R0b: same columns, same order, no extras; field_name matches the spec."""
    spec_ids = [c["field_id"] for c in spec_stage_cols]
    spec_set = set(spec_ids)
    spec_by_id = {c["field_id"]: c for c in spec_stage_cols}

    ids = [c.get("field_id") if isinstance(c, dict) else None for c in contract_cols]
    present = [i for i in ids if i is not None]
    id_set = set(present)

    for cid, count in Counter(present).items():
        if count > 1:
            emit_for(cid, "R0b", f"field_id {cid} appears {count} times")

    for sid in spec_ids:
        if sid not in id_set:
            emit_for(sid, "R0b", f"spec column {sid} is missing from the contract")

    for col, cid in zip(contract_cols, ids):
        if cid is None:
            continue
        if cid not in spec_set:
            emit_for(cid, "R0b", f"{cid} is not a column of stage {stage} in the spec")
        elif col.get("field_name") != spec_by_id[cid].get("field_name"):
            emit_for(
                cid,
                "R0b",
                f"field_name {col.get('field_name')!r} does not match spec "
                f"{spec_by_id[cid].get('field_name')!r}",
            )

    # Order is only meaningful when the same set of columns is present once each.
    if set(spec_ids) == id_set and len(present) == len(id_set):
        for pos, (got, expected) in enumerate(zip(present, spec_ids)):
            if got != expected:
                emit_for(got, "R0b", f"out of order: expected {expected} at position {pos + 1}")


def _check_upstream(
    stage: str,
    fid: Optional[str],
    ref: str,
    root: str,
    segments: List[str],
    contracts_by_stage: Dict[str, Any],
    emit: Any,
    notes: List[Finding],
) -> None:
    """R2: a ref to an upstream column must resolve in its output_schema (if stage loaded)."""
    up_stage = _stage_of(root)
    if up_stage not in contracts_by_stage:
        notes.append(
            _finding(
                stage,
                fid,
                "R2",
                f"upstream stage {up_stage} is not loaded; ref {ref} not checked",
            )
        )
        return
    up_contract = contracts_by_stage[up_stage]
    up_cols = up_contract.get("columns") if isinstance(up_contract, dict) else None
    up_col = None
    if isinstance(up_cols, list):
        up_col = next(
            (c for c in up_cols if isinstance(c, dict) and c.get("field_id") == root), None
        )
    if up_col is None:
        emit("R2", f"upstream column {root} is not in the loaded {up_stage} contract")
    elif not _resolve(up_col.get("output_schema"), segments):
        emit("R2", f"ref {ref} does not resolve in {root} output_schema")


def _check_optional_upstream(
    stage: str,
    fid: Optional[str],
    col: dict,
    notes: List[Finding],
) -> None:
    """N1 (note only): optional reads from an upstream field_id with no required read from that root."""
    reads = col.get("reads") if isinstance(col.get("reads"), list) else []
    required_roots: Set[str] = set()
    optional_refs: List[str] = []
    for entry in reads:
        if not isinstance(entry, dict) or not isinstance(entry.get("ref"), str):
            continue  # reported by R0
        root = entry["ref"].split(".")[0]
        if _stage_of(root) is None:
            continue  # research_brief, user_input and other non-field roots
        if entry.get("required") is True:
            required_roots.add(root)
        elif entry.get("required") is False:
            optional_refs.append(entry["ref"])
    for ref in optional_refs:
        root = ref.split(".")[0]
        if root not in required_roots:
            notes.append(
                _finding(
                    stage,
                    fid,
                    "N1",
                    f"optional read {ref} has no required read from {root}; an "
                    "INSUFFICIENT_INPUT upstream would pass silently as (not provided)",
                )
            )


def _check_reads(
    stage: str,
    fid: Optional[str],
    col: dict,
    depends: List[Any],
    brief_paths: Set[str],
    contracts_by_stage: Dict[str, Any],
    emit: Any,
    notes: List[Finding],
) -> List[str]:
    """R1, R2, R9 over reads. Returns the list of well-formed ref strings."""
    reads = col.get("reads") if isinstance(col.get("reads"), list) else []
    refs: List[str] = []
    seen: Set[str] = set()
    for entry in reads:
        if not isinstance(entry, dict) or not isinstance(entry.get("ref"), str):
            continue  # reported by R0
        ref = entry["ref"]
        refs.append(ref)

        if ref in seen:
            emit("R9", f"duplicate reads ref {ref}")
        seen.add(ref)

        why = entry.get("why")
        if not isinstance(why, str) or not why.strip():
            emit("R9", f"reads ref {ref} has an empty why")

        parts = ref.split(".")
        root = parts[0]
        if len(parts) < 2 or not all(parts):
            emit("R1", f"ref {ref!r} must be <root>.<field>; bare roots are not allowed")
            continue
        segments = parts[1:]

        if root == "user_input":
            if fid != "L1-000":
                emit("R1", f"ref {ref} uses user_input, which only L1-000 may read")
        elif root == "research_brief":
            if not any(ref == p or ref.startswith(p + ".") for p in brief_paths):
                emit("R1", f"ref {ref} is not a field listed in BRIEF_FIELDS.md")
            if ref == "research_brief.missing_data" and entry.get("required") is not False:
                emit("R11", "research_brief.missing_data must be read with required:false")
        elif root not in depends:
            emit("R1", f"root {root} is not in depends_on for this column")

        if root not in ("user_input", "research_brief") and _stage_of(root) is not None:
            _check_upstream(stage, fid, ref, root, segments, contracts_by_stage, emit, notes)
    return refs


def _check_output(
    col: dict,
    spec_type: Any,
    spec_required: List[Any],
    emit: Any,
) -> None:
    """R3, R4, R5, R6 over output_schema."""
    out = col.get("output_schema")
    if not isinstance(out, dict):
        return  # reported by R0

    # R5: every object schema, at every depth, is closed and lists required.
    for path, obj in _iter_object_schemas(out, "output_schema"):
        if obj.get("additionalProperties") is not False:
            emit("R5", f"object schema at {path} must set additionalProperties to false")
        if not isinstance(obj.get("required"), list):
            emit("R5", f"object schema at {path} must list required")

    props = out.get("properties") if isinstance(out.get("properties"), dict) else {}
    req_out = out.get("required") if isinstance(out.get("required"), list) else []

    # R6: status and missing shape.
    status = props.get("status")
    if not (
        isinstance(status, dict)
        and status.get("type") == "string"
        and status.get("enum") == STATUS_ENUM
    ):
        emit("R6", 'status must be a string enum exactly ["OK","INSUFFICIENT_INPUT"]')
    missing = props.get("missing")
    if not (
        isinstance(missing, dict)
        and missing.get("type") == "array"
        and isinstance(missing.get("items"), dict)
        and missing["items"].get("type") == "string"
    ):
        emit("R6", "missing must be an array of strings")
    for key in ("status", "missing"):
        if key not in req_out:
            emit("R6", f"{key} must be listed in output_schema.required")

    # R3: string/markdown/text outputs are exactly {status, missing, value}.
    if spec_type in STRING_OUTPUT_TYPES:
        if set(props) != STRING_SHAPE_KEYS:
            emit(
                "R3",
                "string output must have exactly status, missing, value in properties "
                f"(found {sorted(props)})",
            )

    # R4: json outputs keep every spec json_schema.required key, plus items shape.
    elif spec_type == "json":
        for key in spec_required:
            if key not in props:
                emit("R4", f"spec required key {key} is missing from output_schema.properties")
            elif key not in req_out:
                emit("R4", f"spec required key {key} is not in output_schema.required")
        if "items" in props:
            items_schema = props["items"]
            if not _is_array_schema(items_schema):
                emit("R4", "items must be an array schema")
            else:
                inner = items_schema.get("items")
                inner_props = inner.get("properties") if isinstance(inner, dict) else None
                if not _is_object_schema(inner) or not isinstance(inner_props, dict) or not inner_props:
                    emit("R4", "items.items must be an object with non-empty properties")


def _check_prompts(col: dict, refs: List[str], emit: Any) -> None:
    """R7: dynamic_prompt tokens equal reads refs; system_instruction has no {{ }}."""
    dynamic = col.get("dynamic_prompt")
    if isinstance(dynamic, str):
        tokens = {m.group(1) for m in TOKEN_RE.finditer(dynamic)}
        if tokens != set(refs):
            emit(
                "R7",
                f"dynamic_prompt tokens {sorted(tokens)} do not equal reads refs {sorted(set(refs))}",
            )
    if any("{{" in s or "}}" in s for s in _iter_strings(col.get("system_instruction"))):
        emit("R7", "system_instruction must not contain {{ }} tokens")


def _check_vendor_words(obj: Any, emit: Any) -> None:
    """R10: no model or vendor words anywhere in the given contract fragment."""
    text = json.dumps(obj, ensure_ascii=False, allow_nan=False).lower()
    hits = [word for word in VENDOR_WORDS if word in text]
    if hits:
        emit("R10", f"contains model or vendor word(s): {', '.join(hits)}")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _evaluate(
    spec_columns: List[dict],
    contracts_by_stage: Dict[str, Any],
    brief_paths: Set[str],
) -> Tuple[List[Finding], List[Finding], Dict[str, Dict[str, int]]]:
    findings: List[Finding] = []
    notes: List[Finding] = []

    spec_index: Dict[str, dict] = {}
    spec_by_stage: Dict[str, List[dict]] = {}
    for col in spec_columns:
        if not isinstance(col, dict) or not isinstance(col.get("field_id"), str):
            continue
        spec_index.setdefault(col["field_id"], col)
        stage = _stage_of(col["field_id"])
        if stage is not None:
            spec_by_stage.setdefault(stage, []).append(col)

    column_ids: Dict[str, List[str]] = {}

    for stage in sorted(contracts_by_stage, key=_stage_sort_key):
        contract = contracts_by_stage[stage]

        def file_emit(rule: str, message: str, _stage: str = stage) -> None:
            findings.append(_finding(_stage, None, rule, message))

        def emit_for(fid: str, rule: str, message: str, _stage: str = stage) -> None:
            findings.append(_finding(_stage, fid, rule, message))

        spec_stage_cols = spec_by_stage.get(stage, [])
        expected_ids = [c["field_id"] for c in spec_stage_cols]

        if not isinstance(contract, dict):
            file_emit("R0", "contract file must be a JSON object")
            column_ids[stage] = expected_ids
            continue

        for key in FORMAT_FILE_KEYS:
            if key not in contract:
                file_emit("R0", f"file is missing key {key}")
        if "stage" in contract and contract["stage"] != stage:
            file_emit("R0", f"file stage {contract['stage']!r} does not match file name {stage}")
        if "contract_version" in contract and not isinstance(contract["contract_version"], str):
            file_emit("R0", "contract_version must be a string")

        meta = {k: v for k, v in contract.items() if k != "columns"}
        _check_vendor_words(meta, file_emit)

        cols = contract.get("columns")
        if not isinstance(cols, list):
            file_emit("R0", "columns must be a list")
            column_ids[stage] = expected_ids
            continue

        _check_stage_columns(stage, cols, spec_stage_cols, emit_for)

        contract_ids: List[str] = []
        for col in cols:
            if not isinstance(col, dict):
                file_emit("R0", "a columns entry is not an object")
                continue
            fid = col.get("field_id") if isinstance(col.get("field_id"), str) else None
            if fid is not None:
                contract_ids.append(fid)

            def emit(rule: str, message: str, _fid: Optional[str] = fid, _stage: str = stage) -> None:
                findings.append(_finding(_stage, _fid, rule, message))

            _check_column_shape(col, emit)
            spec_col = spec_index.get(fid) if fid is not None else None
            spec_col = spec_col or {}
            depends = spec_col.get("depends_on") if isinstance(spec_col.get("depends_on"), list) else []
            oc = spec_col.get("output_contract") if isinstance(spec_col.get("output_contract"), dict) else {}
            spec_type = oc.get("output_type")
            js = oc.get("json_schema") if isinstance(oc.get("json_schema"), dict) else {}
            spec_required = js.get("required") if isinstance(js.get("required"), list) else []

            refs = _check_reads(stage, fid, col, depends, brief_paths, contracts_by_stage, emit, notes)
            _check_optional_upstream(stage, fid, col, notes)
            _check_prompts(col, refs, emit)
            _check_output(col, spec_type, spec_required, emit)
            _check_vendor_words(col, emit)

        extras = [i for i in contract_ids if i not in set(expected_ids)]
        column_ids[stage] = list(dict.fromkeys(expected_ids + extras))

    stage_summary: Dict[str, Dict[str, int]] = {}
    for stage in sorted(column_ids, key=_stage_sort_key):
        ids = column_ids[stage]
        failed = {f["field_id"] for f in findings if f["stage"] == stage and f["field_id"] is not None}
        failed_count = len(failed & set(ids)) if ids else 0
        stage_summary[stage] = {
            "columns": len(ids),
            "passed": len(ids) - failed_count,
            "failed": failed_count,
        }
    return findings, notes, stage_summary


def validate(spec_columns: List[dict], contracts_by_stage: Dict[str, Any], brief_paths: Set[str]) -> List[dict]:
    """Return failure findings: {stage, field_id, rule, message}."""
    return _evaluate(spec_columns, contracts_by_stage, brief_paths)[0]


def validate_with_notes(
    spec_columns: List[dict], contracts_by_stage: Dict[str, Any], brief_paths: Set[str]
) -> Tuple[List[dict], List[dict]]:
    """Return (failures, notes). Notes are non-failing, e.g. R2 refs into unloaded stages."""
    findings, notes, _ = _evaluate(spec_columns, contracts_by_stage, brief_paths)
    return findings, notes


def check_all(spec_columns: List[dict], contracts_by_stage: Dict[str, Any], brief_paths: Set[str]) -> Dict[str, Any]:
    """Full result for the CLI: {summary, failures, notes}."""
    findings, notes, stages = _evaluate(spec_columns, contracts_by_stage, brief_paths)
    file_level = sum(1 for f in findings if f["field_id"] is None)
    total = sum(s["columns"] for s in stages.values())
    failed = sum(s["failed"] for s in stages.values())
    passed = sum(s["passed"] for s in stages.values())
    return {
        "summary": {
            "columns": total,
            "passed": passed,
            "failed": failed,
            "file_level_failures": file_level,
            "stages": stages,
        },
        "failures": findings,
        "notes": notes,
    }


def format_human(result: Dict[str, Any]) -> str:
    lines: List[str] = []
    summary = result["summary"]
    for stage, counts in summary["stages"].items():
        lines.append(f"{stage}: {counts['passed']} passed, {counts['failed']} failed")
    for item in result["failures"]:
        label = item["field_id"] or item["stage"] or "-"
        lines.append(f"FAIL {label} {item['rule']}: {item['message']}")
    for item in result["notes"]:
        label = item["field_id"] or item["stage"] or "-"
        lines.append(f"NOTE {label} {item['rule']}: {item['message']}")
    final = f"{summary['passed']} passed, {summary['failed']} failed"
    if summary["file_level_failures"]:
        final += f" (plus {summary['file_level_failures']} file-level failures)"
    lines.append(final)
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validate column contract files (read-only).")
    parser.add_argument("--spec", required=True, help="path to spec/spec.json")
    parser.add_argument("--contracts", required=True, help="directory holding contracts/L*.json")
    parser.add_argument(
        "--brief",
        default=None,
        help="path to BRIEF_FIELDS.md (default: BRIEF_FIELDS.md next to the spec file)",
    )
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parser.parse_args(argv)

    try:
        spec_columns = load_spec(args.spec)
        brief_path = args.brief or os.path.join(os.path.dirname(os.path.abspath(args.spec)), "BRIEF_FIELDS.md")
        if not args.brief and not os.path.exists(brief_path):   # spec kept elsewhere: use this tool's own copy
            brief_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "spec", "BRIEF_FIELDS.md")
        with open(brief_path, encoding="utf-8") as fh:
            brief_paths = parse_brief_fields(fh.read())
        contracts = load_contracts(args.contracts)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    result = check_all(spec_columns, contracts, brief_paths)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print(format_human(result))
    return 1 if result["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
