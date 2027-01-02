#!/usr/bin/env python3
"""Stdlib-only unified release-readiness gate for langflow_seo_app."""
from __future__ import annotations

import argparse
import ast
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

APP_DIR = Path(__file__).resolve().parent
REPO_ROOT = APP_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app import policy_scorecard

DEFAULT_POLICY_PATH = policy_scorecard.DEFAULT_POLICY_PATH
DEFAULT_FLOWS_DIR = policy_scorecard.DEFAULT_FLOWS_DIR
DEFAULT_NODES_DIR = APP_DIR / "nodes"

BANNED_EXACT_MODELS: frozenset[str] = frozenset(
    {
        "gemini-3.1-pro-preview",
        "gemini-3-flash-preview",
        "gemini-2.5-flash",
        "claude-haiku-5-5",
    }
)
BANNED_MODEL_SUBSTRINGS: tuple[str, ...] = ("legalai", "sft")

PACK_FILES: tuple[str, ...] = (
    "article.html",
    "article.md",
    "faq_10_deep.json",
    "schema_graph.json",
    "html_audit_report.json",
    "webpage_63col.csv",
    "webpage_63col.xlsx",
)

_CELL_REF_RE = re.compile(r"^([A-Z]+)\d+$")

DOMAIN_BLEED_RE = re.compile(
    r"\b(?:jct|hgcra|nec[34]?|adjudicat\w*|written fee proposal|three fee tiers|statutory workflow|tier 1|pay less notice|free confidential initial enquiry)\b",
    re.IGNORECASE,
)


def check_nodes_purity(nodes_dir: str | Path | None = None) -> dict[str, Any]:
    """Parse every *.py in nodes_dir with ast and fail on syntax errors or langflow_seo_app/parent imports."""
    resolved_nodes = Path(nodes_dir) if nodes_dir is not None else DEFAULT_NODES_DIR
    offenders: list[dict[str, Any]] = []
    if not resolved_nodes.is_dir():
        offenders.append(
            {
                "file": resolved_nodes.name,
                "path": str(resolved_nodes),
                "line": None,
                "kind": "missing_dir",
                "detail": "nodes directory does not exist",
            }
        )
        return {
            "passed": False,
            "nodes_dir": str(resolved_nodes),
            "files_checked": 0,
            "offenders": offenders,
        }

    py_files = sorted(p for p in resolved_nodes.iterdir() if p.is_file() and p.suffix == ".py")
    if not py_files:
        offenders.append(
            {
                "file": resolved_nodes.name,
                "path": str(resolved_nodes),
                "line": None,
                "kind": "empty_dir",
                "detail": "no .py files found in nodes directory",
            }
        )
        return {
            "passed": False,
            "nodes_dir": str(resolved_nodes),
            "files_checked": 0,
            "offenders": offenders,
        }

    for fpath in py_files:
        try:
            source = fpath.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            offenders.append(
                {
                    "file": fpath.name,
                    "path": str(fpath),
                    "line": None,
                    "kind": "read_error",
                    "detail": f"{type(exc).__name__}: {exc}",
                }
            )
            continue

        try:
            tree = ast.parse(source, filename=str(fpath))
        except SyntaxError as exc:
            offenders.append(
                {
                    "file": fpath.name,
                    "path": str(fpath),
                    "line": exc.lineno,
                    "kind": "syntax_error",
                    "detail": str(exc.msg),
                }
            )
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "langflow_seo_app" or alias.name.startswith("langflow_seo_app."):
                        offenders.append(
                            {
                                "file": fpath.name,
                                "path": str(fpath),
                                "line": node.lineno,
                                "kind": "forbidden_import",
                                "detail": f"import {alias.name}",
                            }
                        )
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if node.level >= 2:
                    dots = "." * node.level
                    offenders.append(
                        {
                            "file": fpath.name,
                            "path": str(fpath),
                            "line": node.lineno,
                            "kind": "parent_relative_import",
                            "detail": f"from {dots}{mod} import ...",
                        }
                    )
                elif mod == "langflow_seo_app" or mod.startswith("langflow_seo_app."):
                    offenders.append(
                        {
                            "file": fpath.name,
                            "path": str(fpath),
                            "line": node.lineno,
                            "kind": "forbidden_import",
                            "detail": f"from {mod} import ...",
                        }
                    )

    return {
        "passed": len(offenders) == 0,
        "nodes_dir": str(resolved_nodes),
        "files_checked": len(py_files),
        "offenders": offenders,
    }


def _banned_model_reason(val: Any) -> str | None:
    if not isinstance(val, str):
        return None
    ml = val.strip().lower()
    if not ml:
        return None
    if ml in BANNED_EXACT_MODELS:
        return f"banned model '{val.strip()}'"
    for sub in BANNED_MODEL_SUBSTRINGS:
        if sub in ml:
            return f"forbidden substring '{sub}' in '{val.strip()}'"
    return None


def _extract_field_value(container: dict[str, Any], key: str) -> tuple[bool, Any]:
    if key not in container:
        return False, None
    raw = container[key]
    if isinstance(raw, dict) and "value" in raw:
        return True, raw.get("value")
    return True, raw


def check_model_allowlist(
    policy_path: str | Path | None = None,
    flows_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Scan routing policy and flow node model fields for banned or unapproved model IDs."""
    resolved_policy = Path(policy_path) if policy_path is not None else DEFAULT_POLICY_PATH
    resolved_flows = Path(flows_dir) if flows_dir is not None else DEFAULT_FLOWS_DIR
    offenders: list[dict[str, Any]] = []

    if not resolved_policy.is_file():
        offenders.append(
            {
                "file": resolved_policy.name,
                "path": str(resolved_policy),
                "field": "<file>",
                "model": "",
                "reason": "policy file missing",
            }
        )
    else:
        try:
            policy_raw = json.loads(resolved_policy.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            offenders.append(
                {
                    "file": resolved_policy.name,
                    "path": str(resolved_policy),
                    "field": "<file>",
                    "model": "",
                    "reason": f"invalid policy JSON: {type(exc).__name__}",
                }
            )
            policy_raw = None

        if policy_raw is not None and not isinstance(policy_raw, dict):
            offenders.append(
                {
                    "file": resolved_policy.name,
                    "path": str(resolved_policy),
                    "field": "<file>",
                    "model": "",
                    "reason": "policy root must be a JSON object",
                }
            )
        elif isinstance(policy_raw, dict):
            defaults = policy_raw.get("defaults")
            if isinstance(defaults, dict):
                for key in ("model_id", "fallback_model", "judge_model"):
                    val = defaults.get(key)
                    reason = _banned_model_reason(val)
                    if reason:
                        offenders.append(
                            {
                                "file": resolved_policy.name,
                                "path": str(resolved_policy),
                                "field": f"defaults.{key}",
                                "model": str(val),
                                "reason": reason,
                            }
                        )
            columns = policy_raw.get("columns")
            if isinstance(columns, dict):
                for fid, entry in sorted(columns.items()):
                    if not isinstance(entry, dict):
                        continue
                    for key in ("model_id", "fallback_model", "judge_model"):
                        val = entry.get(key)
                        reason = _banned_model_reason(val)
                        if reason:
                            offenders.append(
                                {
                                    "file": resolved_policy.name,
                                    "path": str(resolved_policy),
                                    "field": f"columns.{fid}.{key}",
                                    "model": str(val),
                                    "reason": reason,
                                }
                            )

    flows_checked = 0
    if not resolved_flows.is_dir():
        offenders.append(
            {
                "file": resolved_flows.name,
                "path": str(resolved_flows),
                "field": "<dir>",
                "model": "",
                "reason": "flows directory missing",
            }
        )
    else:
        flow_files = sorted(
            p
            for p in resolved_flows.iterdir()
            if p.is_file() and p.suffix == ".json" and p.name != policy_scorecard.MANIFEST_FILENAME
        )
        for fpath in flow_files:
            flows_checked += 1
            try:
                flow_raw = json.loads(fpath.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                offenders.append(
                    {
                        "file": fpath.name,
                        "path": str(fpath),
                        "field": "<file>",
                        "model": "",
                        "reason": f"invalid flow JSON: {type(exc).__name__}",
                    }
                )
                continue
            if not isinstance(flow_raw, dict):
                offenders.append(
                    {
                        "file": fpath.name,
                        "path": str(fpath),
                        "field": "<file>",
                        "model": "",
                        "reason": "flow root must be a JSON object",
                    }
                )
                continue

            data_obj = flow_raw.get("data")
            nodes = data_obj.get("nodes") if isinstance(data_obj, dict) else []
            if not isinstance(nodes, list):
                continue

            for idx, node in enumerate(nodes):
                if not isinstance(node, dict):
                    continue
                node_id = str(node.get("id") or f"node[{idx}]")
                nd = node.get("data") if isinstance(node.get("data"), dict) else {}
                nd_node = nd.get("node") if isinstance(nd.get("node"), dict) else {}
                tmpl = nd_node.get("template") if isinstance(nd_node.get("template"), dict) else {}

                scopes: list[tuple[str, dict[str, Any]]] = [
                    ("template", tmpl),
                    ("data", nd),
                    ("node", node),
                ]
                for scope_name, scope_dict in scopes:
                    for key in ("model_id", "model_name", "fallback_model"):
                        found, val = _extract_field_value(scope_dict, key)
                        if not found:
                            continue
                        reason = _banned_model_reason(val)
                        if reason:
                            offenders.append(
                                {
                                    "file": fpath.name,
                                    "path": str(fpath),
                                    "field": f"{node_id}.{scope_name}.{key}",
                                    "model": str(val),
                                    "reason": reason,
                                }
                            )

    return {
        "passed": len(offenders) == 0,
        "policy_checked": str(resolved_policy),
        "flows_dir": str(resolved_flows),
        "flows_checked": flows_checked,
        "offenders": offenders,
    }


def check_policy_scorecard(
    policy_path: str | Path | None = None,
    flows_dir: str | Path | None = None,
    *,
    check_langfuse: bool = False,
    allow_secret_manager: bool = True,
    min_llm_coverage: float | None = None,
    min_score: float | None = None,
    timeout_s: int = 10,
) -> dict[str, Any]:
    """Run policy_scorecard.build_scorecard and enforce policy status, min_score, coverage, and Langfuse sync."""
    scorecard = policy_scorecard.build_scorecard(
        policy_path=policy_path,
        flows_dir=flows_dir,
        check_langfuse=check_langfuse,
        min_score=min_score,
        timeout_s=timeout_s,
        allow_secret_manager=allow_secret_manager,
    )
    failures: list[str] = []

    if scorecard.get("policy_status") != "ok":
        failures.append(f"policy_status={scorecard.get('policy_status')!r} (expected 'ok')")

    if not scorecard.get("gate_passed", False):
        below = scorecard.get("below_min_score") or []
        failures.append(f"min_score gate failed: {len(below)} field(s) below {min_score}")

    if min_llm_coverage is not None:
        cov = float(scorecard.get("llm_coverage_pct") or 0.0)
        threshold = float(min_llm_coverage)
        if cov < threshold:
            failures.append(f"llm_coverage_pct={cov}% < min_llm_coverage={threshold}%")

    if check_langfuse:
        lf = scorecard.get("langfuse_sync")
        promoted = int(scorecard.get("promoted_count") or 0)
        if not isinstance(lf, dict):
            failures.append("langfuse_sync missing despite check_langfuse=True")
        else:
            status = lf.get("status")
            synced = int(lf.get("synced_count") or 0)
            missing = int(lf.get("missing_count") or 0)
            errors = int(lf.get("error_count") or 0)
            if status != "ok" or synced != promoted or missing != 0 or errors != 0:
                failures.append(
                    f"langfuse_sync status={status!r} synced={synced}/{promoted} missing={missing} error={errors}"
                )

    return {
        "passed": len(failures) == 0,
        "min_llm_coverage": min_llm_coverage,
        "failures": failures,
        "scorecard": scorecard,
    }


def _count_null_values(node: Any) -> int:
    if node is None:
        return 1
    if isinstance(node, dict):
        return sum(_count_null_values(v) for v in node.values())
    if isinstance(node, list):
        return sum(_count_null_values(el) for el in node)
    return 0


def _col_letters_to_idx(letters: str) -> int:
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - 64)
    return idx - 1


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _read_xlsx_rows_stdlib(xlsx_bytes: bytes) -> list[list[str]]:
    """Read worksheet rows from an OOXML .xlsx payload using stdlib zipfile + ElementTree."""
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
        names = set(zf.namelist())
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root:
                if _local_tag(si.tag) != "si":
                    continue
                parts = [el.text or "" for el in si.iter() if _local_tag(el.tag) == "t"]
                shared_strings.append("".join(parts))

        sheet_name = "xl/worksheets/sheet1.xml"
        if sheet_name not in names:
            candidates = sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            if not candidates:
                raise ValueError("No worksheet XML found in .xlsx archive")
            sheet_name = candidates[0]

        root = ET.fromstring(zf.read(sheet_name))

    rows: list[list[str]] = []
    for row_el in root.iter():
        if _local_tag(row_el.tag) != "row":
            continue
        vals: list[str] = []
        for c_el in row_el:
            if _local_tag(c_el.tag) != "c":
                continue
            cell_type = c_el.attrib.get("t", "")
            text = ""
            if cell_type == "inlineStr":
                for child in c_el:
                    if _local_tag(child.tag) == "is":
                        parts = [el.text or "" for el in child.iter() if _local_tag(el.tag) == "t"]
                        text = "".join(parts)
                        break
            elif cell_type == "s":
                v_el = next((ch for ch in c_el if _local_tag(ch.tag) == "v"), None)
                if v_el is not None and v_el.text is not None:
                    s_idx = int(v_el.text.strip())
                    if 0 <= s_idx < len(shared_strings):
                        text = shared_strings[s_idx]
            else:
                v_el = next((ch for ch in c_el if _local_tag(ch.tag) == "v"), None)
                if v_el is not None and v_el.text is not None:
                    text = v_el.text

            ref = c_el.attrib.get("r", "")
            match = _CELL_REF_RE.match(ref)
            if match:
                col_idx = _col_letters_to_idx(match.group(1))
                if col_idx >= len(vals):
                    vals.extend([""] * (col_idx - len(vals) + 1))
                vals[col_idx] = text
            else:
                vals.append(text)
        rows.append(vals)
    return rows


def check_pack_validation(pack_dir: str | Path) -> dict[str, Any]:
    """Validate the 7-file deliverable pack (existence, non-empty, 10 FAQs, 0 schema nulls, html_audit, 2x63 xlsx)."""
    resolved_pack = Path(pack_dir)
    missing_files: list[str] = []
    empty_files: list[str] = []
    issues: list[str] = []

    if not resolved_pack.is_dir():
        issues.append(f"Pack directory does not exist: {resolved_pack}")
        return {
            "passed": False,
            "pack_dir": str(resolved_pack),
            "expected_files": list(PACK_FILES),
            "missing_files": list(PACK_FILES),
            "empty_files": [],
            "faq_count": 0,
            "schema_null_values": None,
            "html_audit_passed": None,
            "xlsx_rows": 0,
            "xlsx_cols": [],
            "xlsx_active_filled": 0,
            "xlsx_active_total": 60,
            "xlsx_empty_active_columns": [],
            "issues": issues,
        }

    for fname in PACK_FILES:
        fpath = resolved_pack / fname
        if not fpath.is_file():
            missing_files.append(fname)
            issues.append(f"Missing required pack file: {fname}")
            continue
        if fpath.stat().st_size == 0 or (
            fname != "webpage_63col.xlsx" and not fpath.read_text(encoding="utf-8", errors="replace").strip()
        ):
            empty_files.append(fname)
            issues.append(f"Empty required pack file: {fname}")

    faq_count = 0
    faq_path = resolved_pack / "faq_10_deep.json"
    if faq_path.is_file() and faq_path.stat().st_size > 0:
        try:
            faq_obj = json.loads(faq_path.read_text(encoding="utf-8"))
            if isinstance(faq_obj, list):
                faq_count = len(faq_obj)
                if faq_count != 10:
                    issues.append(f"faq_10_deep.json expected 10 FAQs, got {faq_count}")
            else:
                issues.append(f"faq_10_deep.json expected list, got {type(faq_obj).__name__}")
        except (OSError, ValueError) as exc:
            issues.append(f"faq_10_deep.json invalid JSON: {type(exc).__name__}: {exc}")

    schema_null_values: int | None = None
    schema_path = resolved_pack / "schema_graph.json"
    if schema_path.is_file() and schema_path.stat().st_size > 0:
        try:
            schema_obj = json.loads(schema_path.read_text(encoding="utf-8"))
            schema_null_values = _count_null_values(schema_obj)
            if schema_null_values > 0:
                issues.append(f"schema_graph.json contains {schema_null_values} null value(s)")
        except (OSError, ValueError) as exc:
            issues.append(f"schema_graph.json invalid JSON: {type(exc).__name__}: {exc}")

    html_audit_passed: bool | None = None
    audit_path = resolved_pack / "html_audit_report.json"
    if audit_path.is_file() and audit_path.stat().st_size > 0:
        try:
            audit_obj = json.loads(audit_path.read_text(encoding="utf-8"))
            if isinstance(audit_obj, dict):
                passed_val = audit_obj.get("passed")
                html_audit_passed = passed_val is True
                if not html_audit_passed:
                    issues.append(f"html_audit_report.json passed={passed_val!r} (expected True)")
            else:
                issues.append(f"html_audit_report.json expected dict, got {type(audit_obj).__name__}")
        except (OSError, ValueError) as exc:
            issues.append(f"html_audit_report.json invalid JSON: {type(exc).__name__}: {exc}")

    xlsx_rows = 0
    xlsx_cols: list[int] = []
    xlsx_active_filled = 0
    xlsx_empty_active_columns: list[str] = []
    xlsx_path = resolved_pack / "webpage_63col.xlsx"
    if xlsx_path.is_file() and xlsx_path.stat().st_size > 0:
        try:
            rows = _read_xlsx_rows_stdlib(xlsx_path.read_bytes())
            xlsx_rows = len(rows)
            xlsx_cols = [len(r) for r in rows]
            if xlsx_rows != 2:
                issues.append(f"webpage_63col.xlsx expected 2 rows, got {xlsx_rows}")
            for row_idx, r in enumerate(rows[:2], start=1):
                if len(r) != 63:
                    issues.append(f"webpage_63col.xlsx row {row_idx} expected 63 cols, got {len(r)}")
            if xlsx_rows >= 2:
                headers = rows[0]
                data_row = rows[1]
                for i in range(60):
                    val = data_row[i] if i < len(data_row) else ""
                    if not str(val).strip():
                        col_label = headers[i] if i < len(headers) and headers[i] else f"col_{i + 1}"
                        xlsx_empty_active_columns.append(col_label)
                xlsx_active_filled = 60 - len(xlsx_empty_active_columns)
                if xlsx_active_filled != 60:
                    issues.append(
                        f"webpage_63col.xlsx active columns filled {xlsx_active_filled}/60: "
                        f"{xlsx_empty_active_columns}"
                    )
        except Exception as exc:
            issues.append(f"webpage_63col.xlsx unreadable: {type(exc).__name__}: {exc}")

    return {
        "passed": len(issues) == 0,
        "pack_dir": str(resolved_pack),
        "expected_files": list(PACK_FILES),
        "missing_files": missing_files,
        "empty_files": empty_files,
        "faq_count": faq_count,
        "schema_null_values": schema_null_values,
        "html_audit_passed": html_audit_passed,
        "xlsx_rows": xlsx_rows,
        "xlsx_cols": xlsx_cols,
        "xlsx_active_filled": xlsx_active_filled,
        "xlsx_active_total": 60,
        "xlsx_empty_active_columns": xlsx_empty_active_columns,
        "issues": issues,
    }


def _find_domain_bleed_matches(text: str) -> list[str]:
    if not text:
        return []
    seen: set[str] = set()
    matches: list[str] = []
    for m in DOMAIN_BLEED_RE.finditer(text):
        tok = m.group(0)
        key = tok.lower()
        if key not in seen:
            seen.add(key)
            matches.append(tok)
    return matches


def check_prompt_domain_agnostic(policy_path: str | Path | None = None) -> dict[str, Any]:
    """Scan defaults and every column's prompt_overlay + system_overlay for hardcoded domain-bleed phrases."""
    resolved_policy = Path(policy_path) if policy_path is not None else DEFAULT_POLICY_PATH
    offenders: list[dict[str, Any]] = []
    columns_checked = 0
    defaults_checked = False

    if not resolved_policy.is_file():
        offenders.append({"field_id": "<file>", "matches": ["policy file missing"]})
    else:
        try:
            policy_raw = json.loads(resolved_policy.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            offenders.append({"field_id": "<file>", "matches": [f"invalid policy JSON: {type(exc).__name__}"]})
            policy_raw = None

        if policy_raw is not None and not isinstance(policy_raw, dict):
            offenders.append({"field_id": "<file>", "matches": ["policy root must be a JSON object"]})
        elif isinstance(policy_raw, dict):
            defaults = policy_raw.get("defaults")
            if isinstance(defaults, dict):
                defaults_checked = True
                combined = "\n".join(
                    part
                    for part in (defaults.get("system_overlay"), defaults.get("prompt_overlay"))
                    if isinstance(part, str) and part
                )
                matches = _find_domain_bleed_matches(combined)
                if matches:
                    offenders.append({"field_id": "defaults", "matches": matches})

            columns = policy_raw.get("columns")
            if isinstance(columns, dict):
                for fid, entry in sorted(columns.items()):
                    if not isinstance(entry, dict):
                        continue
                    columns_checked += 1
                    combined = "\n".join(
                        part
                        for part in (entry.get("system_overlay"), entry.get("prompt_overlay"))
                        if isinstance(part, str) and part
                    )
                    matches = _find_domain_bleed_matches(combined)
                    if matches:
                        offenders.append({"field_id": str(fid), "matches": matches})

    return {
        "passed": len(offenders) == 0,
        "policy_checked": str(resolved_policy),
        "defaults_checked": defaults_checked,
        "columns_checked": columns_checked,
        "offenders": offenders,
    }


def _model_vendor(model_id: Any) -> str:
    """Classify a model ID into its vendor family ('anthropic', 'deepseek', or 'other')."""
    if not isinstance(model_id, str):
        return "other"
    ml = model_id.strip().lower()
    if ml.startswith("claude"):
        return "anthropic"
    if ml.startswith("deepseek"):
        return "deepseek"
    return "other"


def check_judge_vendors(
    policy_path: str | Path | None = None,
    *,
    require_cross_vendor: bool = False,
) -> dict[str, Any]:
    """Audit cross-vendor vs same-vendor judge coverage across policy columns."""
    resolved_policy = Path(policy_path) if policy_path is not None else DEFAULT_POLICY_PATH
    cross_vendor_count = 0
    same_vendor_fields: list[str] = []
    unknown_vendor_fields: list[str] = []
    judge_split: dict[str, int] = {}
    total_columns = 0
    load_error: str | None = None

    if not resolved_policy.is_file():
        load_error = "policy file missing"
    else:
        try:
            policy_raw = json.loads(resolved_policy.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            load_error = f"invalid policy JSON: {type(exc).__name__}"
            policy_raw = None

        if load_error is None and not isinstance(policy_raw, dict):
            load_error = "policy root must be a JSON object"
        elif isinstance(policy_raw, dict):
            columns = policy_raw.get("columns")
            if isinstance(columns, dict):
                for fid, entry in sorted(columns.items()):
                    if not isinstance(entry, dict):
                        continue
                    total_columns += 1
                    cand_model = entry.get("model_id")
                    judge_model = entry.get("judge_model")
                    judge_key = (
                        judge_model.strip()
                        if isinstance(judge_model, str) and judge_model.strip()
                        else "(missing)"
                    )
                    judge_split[judge_key] = judge_split.get(judge_key, 0) + 1

                    cand_vendor = _model_vendor(cand_model)
                    judge_vendor = _model_vendor(judge_model)
                    if cand_vendor == "other" or judge_vendor == "other":
                        unknown_vendor_fields.append(str(fid))
                    elif cand_vendor == judge_vendor:
                        same_vendor_fields.append(str(fid))
                    else:
                        cross_vendor_count += 1

    if load_error is not None:
        unknown_vendor_fields.append("<file>")

    same_vendor_count = len(same_vendor_fields)
    unknown_count = len(unknown_vendor_fields)
    has_gap = same_vendor_count > 0 or unknown_count > 0

    if require_cross_vendor:
        passed = not has_gap
        status = "PASS" if passed else "FAIL"
    else:
        passed = True
        status = "WARN" if has_gap else "INFO"

    if load_error is not None:
        summary = f"0/0 cross-vendor ({load_error})"
    else:
        same_desc = (
            f"{same_vendor_count}/{total_columns} same-vendor: [{', '.join(same_vendor_fields)}]"
            if same_vendor_fields
            else f"0/{total_columns} same-vendor"
        )
        parts = [f"{cross_vendor_count}/{total_columns} cross-vendor", same_desc]
        if unknown_vendor_fields:
            parts.append(f"{unknown_count}/{total_columns} unknown-vendor: [{', '.join(unknown_vendor_fields)}]")
        summary = ", ".join(parts)

    return {
        "passed": passed,
        "status": status,
        "require_cross_vendor": require_cross_vendor,
        "policy_checked": str(resolved_policy),
        "total_columns": total_columns,
        "cross_vendor_count": cross_vendor_count,
        "same_vendor_count": same_vendor_count,
        "same_vendor_fields": same_vendor_fields,
        "unknown_vendor_fields": unknown_vendor_fields,
        "judge_split": dict(sorted(judge_split.items())),
        "summary": summary,
    }


def check_e2e_report(report_json: str | Path) -> dict[str, Any]:
    """Validate an E2E chain report.json against Cycle 9 release-readiness criteria."""
    resolved_path = Path(report_json)
    failures: list[str] = []
    all_passed: Any = None
    columns_filled: Any = None
    empty_columns: Any = None
    audit_verdict: Any = None
    html_audit_passed: Any = None
    publish_status: Any = None
    gate_findings: Any = None

    if not resolved_path.is_file():
        failures.append(f"report JSON does not exist: {resolved_path}")
    else:
        try:
            data = json.loads(resolved_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            failures.append(f"invalid report JSON: {type(exc).__name__}: {exc}")
            data = None

        if data is not None and not isinstance(data, dict):
            failures.append(f"report root must be a JSON object, got {type(data).__name__}")
        elif isinstance(data, dict):
            all_passed = data.get("all_passed")
            if all_passed is not True:
                failures.append(f"all_passed={all_passed!r} (expected True)")

            columns_filled = data.get("columns_filled")
            if isinstance(columns_filled, bool) or columns_filled != 60:
                failures.append(f"columns_filled={columns_filled!r} (expected 60)")

            empty_columns = data.get("empty_columns")
            if empty_columns != []:
                failures.append(f"empty_columns={empty_columns!r} (expected [])")

            l6_501 = data.get("l6_501")
            if not isinstance(l6_501, dict):
                failures.append(
                    f"l6_501 missing or invalid type {type(l6_501).__name__} (expected dict with audit_verdict='PASS')"
                )
            else:
                audit_verdict = l6_501.get("audit_verdict")
                if audit_verdict != "PASS":
                    failures.append(f"l6_501.audit_verdict={audit_verdict!r} (expected 'PASS')")

            html_audit = data.get("html_audit")
            if not isinstance(html_audit, dict):
                failures.append(
                    f"html_audit missing or invalid type {type(html_audit).__name__} (expected dict with passed=True)"
                )
            else:
                html_audit_passed = html_audit.get("passed")
                if html_audit_passed is not True:
                    failures.append(f"html_audit.passed={html_audit_passed!r} (expected True)")

            l6_502 = data.get("l6_502")
            if not isinstance(l6_502, dict):
                failures.append(
                    f"l6_502 missing or invalid type {type(l6_502).__name__} "
                    "(expected dict with publish_status='AWAITING_HUMAN_REVIEW' and gate_findings=[])"
                )
            else:
                publish_status = l6_502.get("publish_status")
                gate_findings = l6_502.get("gate_findings")
                if publish_status != "AWAITING_HUMAN_REVIEW":
                    failures.append(
                        f"l6_502.publish_status={publish_status!r} (expected 'AWAITING_HUMAN_REVIEW')"
                    )
                if gate_findings != []:
                    failures.append(f"l6_502.gate_findings={gate_findings!r} (expected [])")

    return {
        "passed": len(failures) == 0,
        "report_json": str(resolved_path),
        "all_passed": all_passed,
        "columns_filled": columns_filled,
        "empty_columns": empty_columns,
        "l6_501_audit_verdict": audit_verdict,
        "html_audit_passed": html_audit_passed,
        "l6_502_publish_status": publish_status,
        "l6_502_gate_findings": gate_findings,
        "failures": failures,
    }


def verify_release(
    policy_path: str | Path | None = None,
    flows_dir: str | Path | None = None,
    nodes_dir: str | Path | None = None,
    *,
    check_langfuse: bool = False,
    allow_secret_manager: bool = True,
    min_llm_coverage: float | None = None,
    min_score: float | None = None,
    pack_dir: str | Path | None = None,
    report_json: str | Path | None = None,
    require_cross_vendor: bool = False,
    timeout_s: int = 10,
) -> dict[str, Any]:
    """Run all release-readiness checks and return a structured pass/fail report."""
    nodes_res = check_nodes_purity(nodes_dir=nodes_dir)
    allowlist_res = check_model_allowlist(policy_path=policy_path, flows_dir=flows_dir)
    policy_res = check_policy_scorecard(
        policy_path=policy_path,
        flows_dir=flows_dir,
        check_langfuse=check_langfuse,
        allow_secret_manager=allow_secret_manager,
        min_llm_coverage=min_llm_coverage,
        min_score=min_score,
        timeout_s=timeout_s,
    )
    agnostic_res = check_prompt_domain_agnostic(policy_path=policy_path)
    judge_res = check_judge_vendors(policy_path=policy_path, require_cross_vendor=require_cross_vendor)
    pack_res = check_pack_validation(pack_dir) if pack_dir is not None else None
    e2e_res = check_e2e_report(report_json) if report_json is not None else None

    checks: dict[str, Any] = {
        "nodes_purity": nodes_res,
        "model_allowlist": allowlist_res,
        "policy_scorecard": policy_res,
        "prompt_domain_agnostic": agnostic_res,
        "judge_vendors": judge_res,
        "pack_validation": pack_res,
        "e2e_report": e2e_res,
    }
    enabled_checks = ["nodes_purity", "model_allowlist", "policy_scorecard", "prompt_domain_agnostic"]
    if require_cross_vendor:
        enabled_checks.append("judge_vendors")
    if pack_res is not None:
        enabled_checks.append("pack_validation")
    if e2e_res is not None:
        enabled_checks.append("e2e_report")

    failed_checks = [name for name in enabled_checks if not checks[name]["passed"]]
    return {
        "passed": len(failed_checks) == 0,
        "enabled_checks": enabled_checks,
        "failed_checks": failed_checks,
        "checks": checks,
        "judge_vendor_summary": judge_res,
    }


def format_markdown(report: dict[str, Any]) -> str:
    """Render a crisp, deterministic, ASCII-safe Markdown release-readiness report."""
    checks = report.get("checks") or {}
    nodes_res = checks.get("nodes_purity") or {}
    allow_res = checks.get("model_allowlist") or {}
    pol_res = checks.get("policy_scorecard") or {}
    agn_res = checks.get("prompt_domain_agnostic") or {}
    judge_res = report.get("judge_vendor_summary") or checks.get("judge_vendors") or {}
    sc = pol_res.get("scorecard") or {}
    stats = sc.get("score_stats") or {}
    lf = sc.get("langfuse_sync")
    pack_res = checks.get("pack_validation")
    e2e_res = checks.get("e2e_report")

    verdict = "PASS" if report.get("passed") else "FAIL"
    lines: list[str] = [
        "# Release Readiness Gate",
        "",
        f"- **Verdict:** `{verdict}`",
        f"- **Enabled Checks:** `{', '.join(report.get('enabled_checks') or [])}`",
        f"- **Failed Checks:** `{', '.join(report.get('failed_checks') or []) or 'none'}`",
        "",
        "| Check | Status | Summary |",
        "| --- | --- | --- |",
        (
            f"| `nodes_purity` | {'PASS' if nodes_res.get('passed') else 'FAIL'} | "
            f"{nodes_res.get('files_checked', 0)} file(s), {len(nodes_res.get('offenders') or [])} offender(s) |"
        ),
        (
            f"| `model_allowlist` | {'PASS' if allow_res.get('passed') else 'FAIL'} | "
            f"policy + {allow_res.get('flows_checked', 0)} flow(s), {len(allow_res.get('offenders') or [])} offender(s) |"
        ),
        (
            f"| `policy_scorecard` | {'PASS' if pol_res.get('passed') else 'FAIL'} | "
            f"status={sc.get('policy_status')}, promoted={sc.get('promoted_count')}/{sc.get('total_llm_columns')} "
            f"({sc.get('llm_coverage_pct')}%), mean={stats.get('mean')}, min={stats.get('min')}"
            + (
                f", langfuse={lf.get('status')} ({lf.get('synced_count')}/{sc.get('promoted_count')})"
                if isinstance(lf, dict)
                else ""
            )
            + " |"
        ),
        (
            f"| `prompt_domain_agnostic` | {'PASS' if agn_res.get('passed') else 'FAIL'} | "
            f"{agn_res.get('columns_checked', 0)} column(s), {len(agn_res.get('offenders') or [])} offender(s) |"
        ),
        (
            f"| `judge_vendors` | {judge_res.get('status', 'INFO')} | "
            f"{judge_res.get('summary', '')} |"
        ),
    ]
    if pack_res is not None:
        lines.append(
            f"| `pack_validation` | {'PASS' if pack_res.get('passed') else 'FAIL'} | "
            f"xlsx={pack_res.get('xlsx_rows')}x{pack_res.get('xlsx_cols')}, "
            f"active={pack_res.get('xlsx_active_filled')}/{pack_res.get('xlsx_active_total')}, "
            f"faqs={pack_res.get('faq_count')}, nulls={pack_res.get('schema_null_values')}, "
            f"html_audit={pack_res.get('html_audit_passed')} |"
        )
    else:
        lines.append("| `pack_validation` | SKIPPED | `--pack-dir` not provided |")

    if e2e_res is not None:
        empty_cols = e2e_res.get("empty_columns")
        empty_desc = len(empty_cols) if isinstance(empty_cols, list) else empty_cols
        lines.append(
            f"| `e2e_report` | {'PASS' if e2e_res.get('passed') else 'FAIL'} | "
            f"all_passed={e2e_res.get('all_passed')}, filled={e2e_res.get('columns_filled')}/60, "
            f"empty={empty_desc}, l6_501={e2e_res.get('l6_501_audit_verdict')}, "
            f"html_audit={e2e_res.get('html_audit_passed')}, l6_502={e2e_res.get('l6_502_publish_status')} |"
        )
    else:
        lines.append("| `e2e_report` | SKIPPED | `--report-json` not provided |")

    if nodes_res.get("offenders"):
        lines.extend(["", "## AST Purity Offenders", ""])
        for off in nodes_res["offenders"]:
            loc = f":{off['line']}" if off.get("line") else ""
            lines.append(f"- `{off['file']}{loc}` ({off['kind']}): {off['detail']}")

    if allow_res.get("offenders"):
        lines.extend(["", "## Model Allowlist Offenders", ""])
        for off in allow_res["offenders"]:
            lines.append(f"- `{off['file']}` `{off['field']}`: {off['reason']}")

    if pol_res.get("failures"):
        lines.extend(["", "## Policy Scorecard Failures", ""])
        for msg in pol_res["failures"]:
            lines.append(f"- {msg}")

    if agn_res.get("offenders"):
        lines.extend(["", "## Prompt Domain-Agnostic Offenders", ""])
        for off in agn_res["offenders"]:
            matches_str = ", ".join(repr(m) for m in (off.get("matches") or []))
            lines.append(f"- `{off['field_id']}`: {matches_str}")

    if isinstance(pack_res, dict) and pack_res.get("issues"):
        lines.extend(["", "## Pack Validation Issues", ""])
        for msg in pack_res["issues"]:
            lines.append(f"- {msg}")

    if isinstance(e2e_res, dict) and e2e_res.get("failures"):
        lines.extend(["", "## E2E Report Failures", ""])
        for msg in e2e_res["failures"]:
            lines.append(f"- {msg}")

    if isinstance(judge_res, dict) and (
        judge_res.get("same_vendor_fields")
        or judge_res.get("unknown_vendor_fields")
        or judge_res.get("judge_split")
    ):
        split_str = (
            ", ".join(f"`{k}`={v}" for k, v in (judge_res.get("judge_split") or {}).items())
            or "none"
        )
        lines.extend(
            [
                "",
                "## Judge Vendor Coverage",
                "",
                f"- **Status:** `{judge_res.get('status', 'INFO')}` ({judge_res.get('summary', '')})",
                f"- **Judge Split:** {split_str}",
            ]
        )
        if judge_res.get("same_vendor_fields"):
            lines.append(
                "- **Same-Vendor Fields:** "
                + ", ".join(f"`{fid}`" for fid in judge_res["same_vendor_fields"])
            )
        if judge_res.get("unknown_vendor_fields"):
            lines.append(
                "- **Unknown-Vendor Fields:** "
                + ", ".join(f"`{fid}`" for fid in judge_res["unknown_vendor_fields"])
            )

    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Unified stdlib-only release-readiness gate for langflow_seo_app."
    )
    parser.add_argument("--policy", default=str(DEFAULT_POLICY_PATH), help="Path to optimal_routing_policy.json")
    parser.add_argument("--flows-dir", default=str(DEFAULT_FLOWS_DIR), help="Path to flows directory")
    parser.add_argument("--nodes-dir", default=str(DEFAULT_NODES_DIR), help="Path to standalone nodes directory")
    parser.add_argument("--check-langfuse", action="store_true", help="Verify read-only Langfuse prompt sync (requires 100% synced)")
    parser.add_argument(
        "--no-secret-manager",
        action="store_true",
        help="Skip GCP Secret Manager fallback when Langfuse env vars are missing",
    )
    parser.add_argument(
        "--min-llm-coverage",
        type=float,
        default=None,
        help="Minimum required LLM column coverage percentage (0..100, default: none)",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=None,
        help="Minimum required score for promoted columns in policy_scorecard (default: none)",
    )
    parser.add_argument(
        "--pack-dir",
        default=None,
        help="Optional deliverable pack directory to validate (7 files, 10 FAQs, 0 schema nulls, html_audit, 2x63 xlsx)",
    )
    parser.add_argument(
        "--report-json",
        default=None,
        help="Optional E2E report.json path to validate (all_passed, 60/60 cols, l6_501 PASS, html_audit, l6_502 AWAITING_HUMAN_REVIEW)",
    )
    parser.add_argument(
        "--require-cross-vendor",
        action="store_true",
        help="Fail release gate if any policy column uses a same-vendor or unknown-vendor judge",
    )
    parser.add_argument("--json", action="store_true", help="Output deterministic JSON instead of Markdown")
    args = parser.parse_args(argv)

    if args.min_llm_coverage is not None and not (0.0 <= args.min_llm_coverage <= 100.0):
        parser.error("--min-llm-coverage must be between 0 and 100")

    report = verify_release(
        policy_path=args.policy,
        flows_dir=args.flows_dir,
        nodes_dir=args.nodes_dir,
        check_langfuse=args.check_langfuse,
        allow_secret_manager=not args.no_secret_manager,
        min_llm_coverage=args.min_llm_coverage,
        min_score=args.min_score,
        pack_dir=args.pack_dir,
        report_json=args.report_json,
        require_cross_vendor=args.require_cross_vendor,
    )
    if args.json:
        sys.stdout.write(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(format_markdown(report))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
