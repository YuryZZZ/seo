#!/usr/bin/env python3
"""Read-only coverage and lint report for waterfall column contracts (CONTRACT_FORMAT.md v1.0).

CLI:
    python scripts/contract_report.py [--spec spec/spec.json] --contracts contracts \
        [--brief spec/BRIEF_FIELDS.md] [--fail-on W2,W6] [--json] [--md OUT.md]

Exit codes:
    0 report produced (and no --fail-on warning triggered)
    1 one or more warning codes requested via --fail-on have count > 0
    2 an input file or CLI option is unreadable or invalid
Standard library only (Python 3.10+). Writes nothing except the file named by --md.

Warnings:
    W1 a required read whose ref is a research_brief path that can be null or empty
    W2 a system_instruction rule mentions a research_brief path or field_id.field
       that is not among the column's reads
    W3 a string output property with no enum whose name ends in a status-like suffix
    W4 an array of plain strings whose property name suggests facts
    W5 an items array whose item object has no source_ref property
    W6 a required, non-nullable number or integer output (blocks INSUFFICIENT_INPUT)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple, Union

STATUS_FIELDS = frozenset({"status", "missing"})
W3_SUFFIXES = ("_status", "_type", "_level", "_risk", "_posture", "_verdict")
W4_FACT_WORDS = ("competitor", "proof", "evidence", "citation", "source", "metric")
FAN_IN_THRESHOLD = 10
WARNING_CODES = ("W1", "W2", "W3", "W4", "W5", "W6")

# Brief paths that can be empty in a normal run, on top of those marked "or null"
# in spec/BRIEF_FIELDS.md (see nullable_brief_paths_from_text).
EXTRA_NULLABLE_BRIEF_PATHS = frozenset(
    {
        "research_brief.country",
        "research_brief.gaps",
        "research_brief.ai_citations",
        "research_brief.serp.related_searches",
        "research_brief.serp.people_also_ask",
        "research_brief.benchmark",
        "research_brief.missing_data",
    }
)

LEGACY_TOKEN_RE = re.compile(r"\{\{row\.(L\d+-\d+)\.([A-Za-z0-9_]+)\}\}")
BRIEF_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_.])research_brief\.[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*"
)
FIELD_REF_RE = re.compile(
    r"(?<![A-Za-z0-9_-])L\d+-\d+\.[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*"
)
BRIEF_LINE_RE = re.compile(r"^-\s+(research_brief\.\S+)\s+(.*)$")


class ReportInputError(Exception):
    """An input file is unreadable or malformed."""


# ---------------------------------------------------------------- helpers


def stage_of(column: Mapping[str, Any]) -> str:
    level = column.get("waterfall_level")
    if isinstance(level, int) and not isinstance(level, bool):
        return f"L{level}"
    return str(column.get("field_id", "")).split("-")[0]


def _stage_sort_key(stage: str) -> int:
    digits = re.sub(r"\D", "", stage)
    return int(digits) if digits else 0


def _pct(part: int, whole: int) -> float:
    return round(100.0 * part / whole, 1) if whole else 0.0


def _types(node: Mapping[str, Any]) -> List[str]:
    value = node.get("type")
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [t for t in value if isinstance(t, str)]
    return []


def _is_nullable(node: Mapping[str, Any]) -> bool:
    enum = node.get("enum")
    return "null" in _types(node) or (isinstance(enum, list) and None in enum)


def _parse_ref(ref: str) -> Tuple[str, str]:
    root, _, rest = ref.partition(".")
    return root, rest.split(".")[0] if rest else ""


def _same_path(mention: str, ref: str) -> bool:
    return ref == mention or ref.startswith(mention + ".") or mention.startswith(ref + ".")


def _output_props(contract: Mapping[str, Any]) -> List[str]:
    schema = contract.get("output_schema")
    if not isinstance(schema, Mapping):
        return []
    props = schema.get("properties")
    if not isinstance(props, Mapping):
        return []
    return [name for name in props if name not in STATUS_FIELDS]


def _all_output_props(contract: Mapping[str, Any]) -> Set[str]:
    schema = contract.get("output_schema")
    if not isinstance(schema, Mapping):
        return set()
    props = schema.get("properties")
    return set(props) if isinstance(props, Mapping) else set()


def _is_json_ld_path(path: str) -> bool:
    """Return True for Schema.org JSON-LD subtrees, which cannot carry source_ref."""
    return "json_ld" in (seg.rstrip("[]") for seg in path.split(".") if seg)


def _is_passthrough_first_party_evidence(path: str, item_props: Mapping[str, Any]) -> bool:
    """Return True for pass-through first_party_evidence arrays whose items carry `source`."""
    leaf = path.split(".")[-1].rstrip("[]") if path else ""
    return leaf == "first_party_evidence" and "source" in item_props


def parse_fail_on(raw: Optional[Union[str, Sequence[str]]]) -> List[str]:
    """Parse comma-separated warning codes for --fail-on (case-insensitive, whitespace-tolerant)."""
    if raw is None:
        return []
    entries = [raw] if isinstance(raw, str) else list(raw)
    codes: List[str] = []
    seen: Set[str] = set()
    unknown: List[str] = []
    for entry in entries:
        for token in str(entry).split(","):
            code = token.strip().upper()
            if not code:
                continue
            if code not in WARNING_CODES:
                if code not in unknown:
                    unknown.append(code)
            elif code not in seen:
                seen.add(code)
                codes.append(code)
    if unknown:
        raise ReportInputError(
            f"unknown warning code(s) in --fail-on: {', '.join(unknown)} "
            f"(valid: {', '.join(WARNING_CODES)})"
        )
    if not codes:
        raise ReportInputError(
            f"invalid --fail-on value: expected one or more warning codes "
            f"({', '.join(WARNING_CODES)})"
        )
    return codes


def _schema_nodes(
    node: Mapping[str, Any],
    path: str,
    name: Optional[str],
    required: bool,
    out: List[Tuple[str, Optional[str], Mapping[str, Any], bool, bool]],
    parent_has_source_ref: bool = False,
) -> None:
    """Collect (path, property name or None, schema node, is_required, parent_has_source_ref)."""
    out.append((path, name, node, required, parent_has_source_ref))
    props = node.get("properties")
    if isinstance(props, dict):
        raw_req = node.get("required")
        req = {r for r in raw_req if isinstance(r, str)} if isinstance(raw_req, list) else set()
        has_source_ref = "source_ref" in props
        for key, sub in props.items():
            if isinstance(sub, dict):
                child = f"{path}.{key}" if path else key
                _schema_nodes(sub, child, key, key in req, out, has_source_ref)
    items = node.get("items")
    if isinstance(items, dict):
        _schema_nodes(items, f"{path}[]", None, False, out, False)


# ---------------------------------------------------------------- sections


def _coverage(
    spec_cols: Sequence[Mapping[str, Any]],
    stage_of_id: Mapping[str, str],
    contracted: Set[str],
    stages_order: Sequence[str],
) -> Dict[str, Any]:
    stages: Dict[str, Any] = {}
    for st in stages_order:
        ids = [c["field_id"] for c in spec_cols if stage_of_id[c["field_id"]] == st]
        with_contract = [i for i in ids if i in contracted]
        stages[st] = {
            "in_spec": len(ids),
            "with_contract": len(with_contract),
            "percent": _pct(len(with_contract), len(ids)),
            "without_contract": [i for i in ids if i not in contracted],
        }
    total = sum(s["in_spec"] for s in stages.values())
    done = sum(s["with_contract"] for s in stages.values())
    spec_ids = set(stage_of_id)
    return {
        "stages": stages,
        "overall": {"in_spec": total, "with_contract": done, "percent": _pct(done, total)},
        "contracts_not_in_spec": sorted(contracted - spec_ids),
    }


def _legacy_refs(
    spec_cols: Sequence[Mapping[str, Any]],
    stage_of_id: Mapping[str, str],
    contracted: Set[str],
) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    by_stage: Dict[str, int] = {}
    dp_total = 0
    si_total = 0
    for col in spec_cols:
        fid = col["field_id"]
        if fid in contracted:
            continue
        dp_count = len(LEGACY_TOKEN_RE.findall(str(col.get("dynamic_prompt") or "")))
        si_text = json.dumps(col.get("system_instruction"), ensure_ascii=False, allow_nan=False)
        si_count = len(LEGACY_TOKEN_RE.findall(si_text))
        dp_total += dp_count
        si_total += si_count
        if dp_count or si_count:
            st = stage_of_id[fid]
            rows.append(
                {
                    "field_id": fid,
                    "stage": st,
                    "dynamic_prompt": dp_count,
                    "system_instruction": si_count,
                }
            )
            by_stage[st] = by_stage.get(st, 0) + dp_count + si_count
    return {
        "dynamic_prompt": dp_total,
        "system_instruction": si_total,
        "total": dp_total + si_total,
        "by_stage": by_stage,
        "columns": rows,
    }


def _data_flow(
    spec_ids: Set[str],
    stage_of_id: Mapping[str, str],
    contracts: Mapping[str, Tuple[str, Mapping[str, Any]]],
    coverage: Mapping[str, Any],
    stages_order: Sequence[str],
) -> Dict[str, Any]:
    readers_of: Dict[Tuple[str, str], Set[str]] = {}
    dangling: List[Dict[str, str]] = []
    uncontracted_reads = 0
    for reader, (_, contract) in contracts.items():
        raw_reads = contract.get("reads")
        if not isinstance(raw_reads, list):
            continue
        for read in raw_reads:
            if not isinstance(read, Mapping):
                continue
            ref = str(read.get("ref", ""))
            root, field = _parse_ref(ref)
            if root in contracts:
                if field in _all_output_props(contracts[root][1]):
                    readers_of.setdefault((root, field), set()).add(reader)
                else:
                    dangling.append(
                        {"reader": reader, "ref": ref, "reason": "not an output of the producer"}
                    )
            elif root in spec_ids:
                uncontracted_reads += 1
            elif root in ("research_brief", "user_input"):
                continue
            else:
                dangling.append({"reader": reader, "ref": ref, "reason": "unknown root"})

    full = {st: not coverage["stages"][st]["without_contract"] for st in stages_order}
    edges: List[Dict[str, Any]] = []
    unread: Dict[str, List[Dict[str, str]]] = {"suspicious": [], "pending": []}
    for producer, (stage, contract) in contracts.items():
        for out in _output_props(contract):
            readers = sorted(readers_of.get((producer, out), set()))
            edges.append({"producer": producer, "output": out, "readers": readers})
            if readers:
                continue
            downstream = [s for s in stages_order if _stage_sort_key(s) > _stage_sort_key(stage)]
            entry = {"producer": producer, "output": out, "stage": stage}
            # With no downstream stages at all the test holds vacuously (last stage).
            if all(full[s] for s in downstream):
                unread["suspicious"].append(entry)
            else:
                unread["pending"].append(entry)
    return {
        "edges": edges,
        "unread_outputs": unread,
        "dangling_reads": dangling,
        "reads_of_uncontracted_columns": uncontracted_reads,
    }


def _fan_in(contracts: Mapping[str, Tuple[str, Mapping[str, Any]]]) -> List[Dict[str, Any]]:
    rows = [
        {"field_id": fid, "reads": len(contract.get("reads") or [])}
        for fid, (_, contract) in contracts.items()
        if len(contract.get("reads") or []) > FAN_IN_THRESHOLD
    ]
    return sorted(rows, key=lambda r: (-r["reads"], r["field_id"]))


def _lint_contract(contract: Mapping[str, Any], nullable: frozenset) -> List[Tuple[str, str]]:
    found: List[Tuple[str, str]] = []

    # W1 and W2 come from reads and rules.
    raw_reads = contract.get("reads")
    read_dicts = [r for r in raw_reads if isinstance(r, Mapping)] if isinstance(raw_reads, list) else []
    reads = [str(r.get("ref", "")) for r in read_dicts]
    for read in read_dicts:
        ref = str(read.get("ref", ""))
        if read.get("required") is True and ref.startswith("research_brief."):
            if any(ref == p or ref.startswith(p + ".") for p in nullable):
                found.append(("W1", f"required read {ref} can be null or empty in a normal run"))

    si = contract.get("system_instruction")
    raw_rules = si.get("rules") if isinstance(si, Mapping) else None
    rules = raw_rules if isinstance(raw_rules, list) else []
    seen: Set[str] = set()
    for rule in rules:
        text = str(rule)
        mentions = [m.group(0) for m in BRIEF_PATH_RE.finditer(text)]
        mentions += [m.group(0) for m in FIELD_REF_RE.finditer(text)]
        for mention in mentions:
            if mention in seen:
                continue
            seen.add(mention)
            if not any(_same_path(mention, ref) for ref in reads):
                found.append(
                    ("W2", f"rule mentions {mention}, which is not among this column's reads")
                )

    # W3 to W6 come from the output schema, walked at every depth.
    schema = contract.get("output_schema") or {}
    nodes: List[Tuple[str, Optional[str], Mapping[str, Any], bool, bool]] = []
    if isinstance(schema, dict):
        _schema_nodes(schema, "", None, False, nodes)
    for path, name, node, required, parent_has_source_ref in nodes:
        types = _types(node)
        is_json_ld = _is_json_ld_path(path)
        if name is not None:
            if "string" in types and "enum" not in node and name.endswith(W3_SUFFIXES):
                found.append(
                    ("W3", f"string output {path} has no enum; it probably should be an enum")
                )
            items = node.get("items")
            if (
                "array" in types
                and isinstance(items, dict)
                and _types(items) == ["string"]
                and "properties" not in items
                and not is_json_ld
                and not parent_has_source_ref
                and any(word in name.lower() for word in W4_FACT_WORDS)
            ):
                found.append(
                    (
                        "W4",
                        f"{path} is an array of plain strings; fact-like items probably need "
                        "objects with source_ref",
                    )
                )
            if (
                required
                and "[]" not in path
                and len(types) == 1
                and types[0] in ("number", "integer")
                and not _is_nullable(node)
            ):
                found.append(
                    (
                        "W6",
                        f"required {types[0]} {path} cannot be empty, which blocks the "
                        "INSUFFICIENT_INPUT state",
                    )
                )
        if "array" in types and isinstance(node.get("items"), dict):
            items = node["items"]
            if "object" in _types(items) or "properties" in items:
                item_props = items.get("properties") or {}
                if (
                    "source_ref" not in item_props
                    and not is_json_ld
                    and not _is_passthrough_first_party_evidence(path, item_props)
                ):
                    found.append(
                        ("W5", f"array {path} has object items without a source_ref property")
                    )
    return found


def _warnings(
    contracts: Mapping[str, Tuple[str, Mapping[str, Any]]], nullable: frozenset
) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    for fid, (_, contract) in contracts.items():
        for code, message in _lint_contract(contract, nullable):
            out.append({"code": code, "field_id": fid, "message": message})
    return out


# ---------------------------------------------------------------- public API


def build_report(
    spec_columns: Sequence[Mapping[str, Any]],
    contracts_by_stage: Mapping[str, Sequence[Mapping[str, Any]]],
    nullable_brief_paths: Iterable[str],
) -> Dict[str, Any]:
    """Build the coverage, legacy, data-flow, fan-in and lint report as a plain dict.

    spec_columns: the "columns" list of spec/spec.json.
    contracts_by_stage: {"L1": [column contract, ...], ...}.
    nullable_brief_paths: research_brief paths that can be null or empty.
    """
    spec_cols = [c for c in spec_columns if isinstance(c, dict) and c.get("field_id")]
    stage_of_id = {c["field_id"]: stage_of(c) for c in spec_cols}
    contracts: Dict[str, Tuple[str, Mapping[str, Any]]] = {}
    for stage, cols in contracts_by_stage.items():
        for contract in cols:
            contracts[contract["field_id"]] = (stage, contract)
    contracted = set(contracts)
    nullable = frozenset(nullable_brief_paths)
    stages_order = sorted(set(stage_of_id.values()), key=_stage_sort_key)

    coverage = _coverage(spec_cols, stage_of_id, contracted, stages_order)
    legacy = _legacy_refs(spec_cols, stage_of_id, contracted)
    data_flow = _data_flow(set(stage_of_id), stage_of_id, contracts, coverage, stages_order)
    fan_in = _fan_in(contracts)
    warnings = _warnings(contracts, nullable)
    counts = {code: 0 for code in WARNING_CODES}
    for w in warnings:
        counts[w["code"]] += 1
    return {
        "coverage": coverage,
        "legacy_refs": legacy,
        "data_flow": data_flow,
        "fan_in": fan_in,
        "warnings": warnings,
        "warning_counts": counts,
        "stage_order": stages_order,
    }


def parse_nullable_brief_paths(text: str) -> Set[str]:
    """Return research_brief paths whose description in BRIEF_FIELDS.md contains "or null"."""
    found: Set[str] = set()
    for line in text.splitlines():
        match = BRIEF_LINE_RE.match(line.strip())
        if match and "or null" in match.group(2):
            found.add(match.group(1))
    return found


def nullable_brief_paths_from_text(text: str) -> Set[str]:
    return parse_nullable_brief_paths(text) | set(EXTRA_NULLABLE_BRIEF_PATHS)


# ---------------------------------------------------------------- rendering


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]], markdown: bool) -> List[str]:
    cells = [[str(c) for c in row] for row in rows]
    if markdown:
        lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
        lines += ["| " + " | ".join(row) + " |" for row in cells]
        return lines
    widths = [len(h) for h in headers]
    for row in cells:
        for i, value in enumerate(row):
            widths[i] = max(widths[i], len(value))
    fmt = "  ".join("{:<%d}" % w for w in widths)
    lines = [fmt.format(*headers), fmt.format(*("-" * w for w in widths))]
    lines += [fmt.format(*row) for row in cells]
    return lines


def render(report: Mapping[str, Any], markdown: bool = False, limit: Optional[int] = 5) -> str:
    """Render the report as short tables (text) or Markdown. limit=None shows every row."""
    out: List[str] = []

    def head(title: str) -> None:
        out.append(("## " if markdown else "== ") + title + ("" if markdown else " =="))

    def capped(rows: List[Any]) -> List[Any]:
        if limit is None or len(rows) <= limit:
            return rows
        return rows[:limit] + [f"... {len(rows) - limit} more (use --md or --json)"]

    cov = report["coverage"]
    head("Coverage per stage")
    rows = [
        [st, s["in_spec"], s["with_contract"], f"{s['percent']}%", ", ".join(s["without_contract"]) or "-"]
        for st, s in cov["stages"].items()
    ]
    o = cov["overall"]
    rows.append(["TOTAL", o["in_spec"], o["with_contract"], f"{o['percent']}%", ""])
    out += _table(["stage", "in spec", "with contract", "percent", "without contract"], rows, markdown)
    out.append("")

    legacy = report["legacy_refs"]
    head("Legacy references in columns without a contract")
    out.append(
        f"{legacy['total']} tokens ({legacy['dynamic_prompt']} in dynamic_prompt, "
        f"{legacy['system_instruction']} in system_instruction) across {len(legacy['columns'])} columns"
    )
    out.append("")

    flow = report["data_flow"]
    unread = flow["unread_outputs"]
    head("Data flow")
    out.append(
        f"{len(flow['edges'])} contracted outputs; {len(unread['suspicious'])} unread with all "
        f"downstream contracted; {len(unread['pending'])} unread with downstream pending; "
        f"{len(flow['dangling_reads'])} dangling reads"
    )
    for entry in capped([f"{u['producer']}.{u['output']} ({u['stage']})" for u in unread["suspicious"]]):
        out.append(f"  unread (suspicious): {entry}")
    out.append("")

    head(f"Fan-in (more than {FAN_IN_THRESHOLD} reads)")
    fan = report["fan_in"]
    if fan:
        out += _table(
            ["field_id", "reads"], [[r["field_id"], r["reads"]] for r in fan], markdown
        )
    else:
        out.append("none")
    out.append("")

    head("Lint warnings")
    counts = report["warning_counts"]
    out += _table(
        ["code", "count"], [[code, counts.get(code, 0)] for code in WARNING_CODES], markdown
    )
    for code in WARNING_CODES:
        items = [w for w in report["warnings"] if w["code"] == code]
        if not items:
            continue
        out.append("")
        out.append(("### " if markdown else "") + code)
        rows = [[w["field_id"], w["message"]] for w in items]
        if limit is not None:
            rows = rows[:limit] + (
                [["...", f"{len(rows) - limit} more (use --md or --json)"]] if len(rows) > limit else []
            )
        out += _table(["field_id", "message"], rows, markdown)
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- CLI


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReportInputError(f"cannot read {path}: {exc}") from exc


def _load_contracts(directory: Path) -> Dict[str, List[Dict[str, Any]]]:
    if not directory.is_dir():
        raise ReportInputError(f"contracts directory not found: {directory}")
    by_stage: Dict[str, List[Dict[str, Any]]] = {}
    for path in sorted(directory.glob("*.json")):
        doc = _load_json(path)
        cols = doc.get("columns") if isinstance(doc, dict) else None
        if not isinstance(cols, list):
            raise ReportInputError(f"{path}: no top-level columns list")
        stage = str(doc.get("stage") or path.stem)
        by_stage.setdefault(stage, []).extend(
            c for c in cols if isinstance(c, dict) and c.get("field_id")
        )
    return by_stage


def _resolve_spec_path(spec_arg: Optional[str], contracts_dir: Path) -> Optional[Path]:
    if spec_arg is not None:
        return Path(spec_arg)
    workspace_root = contracts_dir.resolve().parent
    repo_root = workspace_root.parent
    candidates = (
        workspace_root / "spec" / "spec.json",
        repo_root
        / "waterfall-content-os"
        / "waterfall-content-os"
        / "data"
        / "imports"
        / "enterprise_v2"
        / "full_v3_clean_60col_production_spec.json",
        repo_root / "full_enterprise_waterfall_v4_8_audit_clean.json",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _load_nullable(
    brief_arg: Optional[str],
    spec_path: Optional[Path],
    contracts_dir: Optional[Path] = None,
) -> frozenset:
    if brief_arg is not None:
        path: Optional[Path] = Path(brief_arg)
    else:
        path = None
        candidates: List[Path] = []
        if spec_path is not None:
            candidates.append(spec_path.parent / "BRIEF_FIELDS.md")
        if contracts_dir is not None:
            candidates.append(contracts_dir.resolve().parent / "spec" / "BRIEF_FIELDS.md")
        for candidate in candidates:
            if candidate.is_file():
                path = candidate
                break
    if path is None:
        return frozenset(EXTRA_NULLABLE_BRIEF_PATHS)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ReportInputError(f"cannot read {path}: {exc}") from exc
    return frozenset(nullable_brief_paths_from_text(text))


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only coverage and lint report for column contracts.")
    parser.add_argument(
        "--spec",
        default=None,
        help="path to spec/spec.json (optional; auto-discovered when omitted)",
    )
    parser.add_argument("--contracts", required=True, help="directory of contracts/L*.json")
    parser.add_argument("--brief", default=None, help="BRIEF_FIELDS.md (default: next to the spec)")
    parser.add_argument(
        "--fail-on",
        action="append",
        default=None,
        metavar="CODES",
        help=(
            "comma-separated warning codes (e.g. W2,W6) that exit with code 1 "
            "when their count is > 0"
        ),
    )
    parser.add_argument("--json", action="store_true", help="print the report dict as JSON")
    parser.add_argument("--md", metavar="OUT.md", help="also write the report as Markdown")
    args = parser.parse_args(argv)

    try:
        for flag_name, raw_path in (
            ("--spec", args.spec),
            ("--contracts", args.contracts),
            ("--brief", args.brief),
            ("--md", args.md),
        ):
            if raw_path is not None and (not str(raw_path).strip() or "\x00" in str(raw_path)):
                raise ReportInputError(f"invalid {flag_name} path: {raw_path!r}")
        fail_on_codes = parse_fail_on(args.fail_on)
        contracts_dir = Path(args.contracts)
        spec_path = _resolve_spec_path(args.spec, contracts_dir)
        spec_cols: Optional[List[Dict[str, Any]]] = None
        if spec_path is not None:
            spec_doc = _load_json(spec_path)
            raw_spec_cols = spec_doc.get("columns") if isinstance(spec_doc, dict) else None
            if not isinstance(raw_spec_cols, list):
                raise ReportInputError(f"{spec_path}: no top-level columns list")
            spec_cols = [c for c in raw_spec_cols if isinstance(c, dict) and c.get("field_id")]
        contracts_by_stage = _load_contracts(contracts_dir)
        if spec_cols is None:
            spec_cols = [
                {
                    "field_id": c["field_id"],
                    "field_name": c.get("field_name", ""),
                    "waterfall_level": _stage_sort_key(stage),
                    "dynamic_prompt": "",
                    "system_instruction": {"rules": []},
                }
                for stage, cols in contracts_by_stage.items()
                for c in cols
            ]
        nullable = _load_nullable(args.brief, spec_path, contracts_dir)
        report = build_report(spec_cols, contracts_by_stage, nullable)
        if args.md is not None:
            try:
                Path(args.md).write_text(render(report, markdown=True, limit=None), encoding="utf-8")
            except OSError as exc:
                raise ReportInputError(f"cannot write {args.md}: {exc}") from exc
    except ReportInputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print(render(report, markdown=False, limit=5))

    triggered = [
        f"{code}={report['warning_counts'].get(code, 0)}"
        for code in fail_on_codes
        if report["warning_counts"].get(code, 0) > 0
    ]
    if triggered:
        print(f"fail-on gate triggered: {', '.join(triggered)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
