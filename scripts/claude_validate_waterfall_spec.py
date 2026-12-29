#!/usr/bin/env python3
"""Independent validator for the enterprise waterfall spec JSON.

Read-only. Every number is computed from the file; nothing is taken from the
spec's own `wiring_verification_audit` counters.

    python scripts/claude_validate_waterfall_spec.py <spec.json> [--json]

Exit code 0 = every check passes, 1 = at least one fails, 2 = cannot read file.
Checks correspond to docs/tasks/CLAUDE_AUDIT_v3_8.md (patch lists A and B).
"""
from __future__ import annotations

import collections
import json
import re
import sys

MODEL_IDS = ["wan2.7-image-pro", "qwen-image-3.0-pro", "wan3.0-video", "happyhorse-1.1", "s2.1-pro",
             "drama-3", "qwen-audio-3.0-tts-plus", "qwen3-tts-flash"]
ROUTING = "external_runtime_routing_config"
TOKEN = re.compile(r"\{\{\s*row\.(L\d-\d{3})")
FIELD_ID = re.compile(r"L\d-\d{3}")


def walk(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from walk(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk(v, f"{path}[{i}]")
    else:
        yield path, node


def top(path: str) -> str:
    return path.split(".")[1].split("[")[0]


def validate(d: dict) -> list[dict]:
    cols, retired = d.get("columns", []), d.get("retired_columns", [])
    active = {c["field_id"]: c for c in cols}
    retired_ids = {c["field_id"] for c in retired}
    live = {k: v for k, v in d.items() if k != "retired_columns"}
    live_text = json.dumps(live)
    out: list[dict] = []

    def check(ref, name, ok, detail):
        out.append({"ref": ref, "check": name, "passed": bool(ok), "detail": detail})

    check("base", "60 active / 176 retired, no ID overlap",
          len(cols) == 60 and len(retired) == 176 and not (set(active) & retired_ids),
          f"active={len(cols)} retired={len(retired)} overlap={sorted(set(active) & retired_ids)}")

    # dependency graph
    unknown = [(c["field_id"], x) for c in cols for x in c.get("depends_on", []) if x not in active]
    check("base", "every depends_on names an active column", not unknown, f"{unknown[:10]}")
    state: dict[str, int] = {}

    def cyclic(n):
        if state.get(n) == 1:
            return True
        if state.get(n) == 2:
            return False
        state[n] = 1
        hit = any(cyclic(x) for x in active[n].get("depends_on", []) if x in active)
        state[n] = 2
        return hit
    check("base", "dependency graph is acyclic", not any(cyclic(n) for n in active), "")

    undeclared = []
    for c in cols:
        body = json.dumps({k: v for k, v in c.items() if k != "upstream_left_to_right_tokens"})
        miss = sorted(u for u in set(TOKEN.findall(body)) if u not in c.get("depends_on", []) and u != c["field_id"])
        if miss:
            undeclared.append((c["field_id"], miss))
    check("A5", "every {{row.X}} token is declared in depends_on", not undeclared, f"{len(undeclared)} columns: {undeclared}")

    type_gap = [(c["field_id"], x) for c in cols for x in c.get("depends_on", [])
                if x in active and set(c.get("content_types", [])) - set(active[x].get("content_types", []))]
    check("base", "no dependency on a column absent for the same content type", not type_gap, f"{type_gap[:10]}")

    stale = sorted({m for m in FIELD_ID.findall(live_text) if m in retired_ids})
    check("A6", "no retired column referenced outside retired_columns", not stale, f"{stale}")

    check("A1", "no hard-coded cloud project (legalai-)", "legalai-" not in live_text, f"{live_text.count('legalai-')} occurrences")

    leaks = collections.defaultdict(set)
    for path, v in walk(live):
        if isinstance(v, str):
            for mid in MODEL_IDS:
                if mid in v and top(path) != ROUTING:
                    leaks[mid].add(top(path))
    check("A2/A3", "concrete model IDs only in external_runtime_routing_config", not leaks,
          {k: sorted(v) for k, v in leaks.items()})
    col_leaks = sorted({c["field_id"] for c in cols for mid in MODEL_IDS if mid in json.dumps(c)})
    check("B1", "no model ID or vendor name inside any column", not col_leaks, f"{col_leaks}")

    routing = d.get(ROUTING, {})
    providers = routing.get("providers") or {}
    names = set(providers.keys()) if isinstance(providers, dict) else {p.get("provider_id") for p in providers}
    need = {"alibaba", "happyhorse"} - names
    check("A4", "providers alibaba and happyhorse registered", not need, f"missing={sorted(need)} have={sorted(names)}")
    check("A11", "aliases is not a duplicate of tiers", routing.get("aliases") != routing.get("tiers") or "aliases" not in routing, "")

    check("A7", "one set of tier thresholds (no NEEDS_REFINEMENT / >=90 text)",
          "NEEDS_REFINEMENT" not in live_text and not re.search(r"MASTERPIECE \(>=90\)", live_text), "")

    peaks = collections.Counter()
    for path, v in walk(live):
        if isinstance(v, str):
            for m in re.findall(r"(-\d(?:\.\d)?)\s*dBTP", v):
                peaks[m] += 1
        elif isinstance(v, (int, float)) and not isinstance(v, bool) and re.search(r"true_peak|dbtp", path, re.I):
            peaks[str(v)] += 1
    check("A8", "one true-peak value", len(peaks) <= 1, dict(peaks))

    faq = active.get("L4-907", {}).get("output_contract", {})
    check("A9", "L4-907 list rule matches its 10-15 item schema",
          "VAL_LIST_MIN_5" not in faq.get("validation_rule_ids", []) and "at least 5" not in faq.get("resolved_output_contract_text", ""),
          f"rules={faq.get('validation_rule_ids')}")

    db_text = json.dumps(d.get("database_postgresql_schema", {}))
    check("A10", "site_base_url in upload table and enum multi_col_ag",
          "site_base_url" in db_text and "multi_col_af" not in live_text, f"enums={sorted(set(re.findall(r'multi_col_[a-z]+', live_text)))}")

    versions = collections.Counter()
    for path, v in walk(live):
        if top(path) == "columns":
            continue
        leaf = path.split(".")[-1]
        if re.search(r"(architecture_version|spec_version|schema_version|\$id)$", leaf) and isinstance(v, str):
            for m in re.findall(r"(?<![\d.])(\d\.\d)(?![\d])", v):
                versions[m] += 1
    check("A12", "one version number across spec/schema tags", len(versions) <= 1, dict(versions))

    det = [c for c in cols if c.get("abstract_tier_binding", {}).get("capability_tier") == "deterministic_tool_tier"]
    with_meta = [c["field_id"] for c in det if c.get("langfuse_wiring", {}).get("langfuse_prompt_name")
                 or c.get("langfuse_wiring", {}).get("approval_flow_trace_name")]
    check("A13", "deterministic nodes carry no prompt/approval metadata", not with_meta, f"{len(with_meta)} of {len(det)}")

    audit = d.get("wiring_verification_audit", {})
    check("B1", "wiring audit counters equal computed values",
          audit.get("undeclared_prompt_dependency_violations") == len(undeclared)
          and audit.get("hardcoded_model_id_violations_in_columns") == len(col_leaks),
          f"stored undeclared={audit.get('undeclared_prompt_dependency_violations')} computed={len(undeclared)}; "
          f"stored hardcoded={audit.get('hardcoded_model_id_violations_in_columns')} computed={len(col_leaks)}")

    queue_deps = active.get("L6-515", {}).get("depends_on", [])
    missing_media = [f for f in active if f.startswith("L5-") and f not in queue_deps and f != "L5-901"
                     and f not in json.dumps(active.get("L6-515", {}))]
    check("B2", "L6-515 lists or documents every L5 media column", not missing_media, f"{missing_media}")

    registry = d.get("validation_rules_registry", [])
    rest = json.dumps({k: v for k, v in d.items() if k not in ("retired_columns", "validation_rules_registry")})
    dead = [r.get("rule_id") for r in registry if rest.count('"%s"' % r.get("rule_id")) == 0 and r.get("is_active") is not False]
    check("B3", "no active registry rule with zero references", not dead, f"{dead}")
    used = {x for c in cols for x in c.get("output_contract", {}).get("validation_rule_ids", [])
            + c.get("output_contract", {}).get("hard_fail_rule_ids", [])}
    absent = sorted(used - {r.get("rule_id") for r in registry})
    check("base", "every rule used by a column exists in the registry", not absent, f"{absent}")

    col_text = json.dumps(cols).lower()
    check("B4", "Open Graph / X metadata produced by some column", bool(re.search(r"open ?graph|og:title|og_title", col_text)), "")
    check("B4", "author bio produced by some column", bool(re.search(r"author[_ ]bio", col_text)), "")
    with_status = sum(1 for c in retired if c.get("replacement_status"))
    check("B6", "every retired column has replacement_status", with_status == len(retired), f"{with_status} of {len(retired)}")

    low = live_text.lower()
    check("gate", "human review gate present", "human review" in low or "human_review" in low, "")
    check("gate", "first-party evidence input present", "first_party_evidence" in low or "first-party evidence" in low, "")
    check("gate", "research brief input wired (search-silo)", "research_brief" in low, "")
    return out


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    try:
        with open(argv[1], encoding="utf-8") as fh:
            spec = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f"cannot read {argv[1]}: {exc}")
        return 2
    results = validate(spec)
    failed = [r for r in results if not r["passed"]]
    if "--json" in argv:
        print(json.dumps({"file": argv[1], "spec_version": spec.get("spec_version"), "passed": len(results) - len(failed),
                          "failed": len(failed), "results": results}, indent=2, default=str))
    else:
        print(f"{argv[1]}  ({spec.get('spec_version')})")
        for r in results:
            line = f"  {'PASS' if r['passed'] else 'FAIL'}  [{r['ref']:5s}] {r['check']}"
            if not r["passed"] and r["detail"]:
                line += f"\n          {str(r['detail'])[:300]}"
            print(line)
        print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
