#!/usr/bin/env python3
"""Apply the audit fixes (docs/tasks/CLAUDE_AUDIT_v3_8.md, lists A and B) to a waterfall spec JSON.

    python scripts/claude_patch_waterfall_spec.py <input.json> <output.json>

Never modifies the input. Idempotent: running it on its own output changes nothing more.
This patches the SPEC FILE only. The generator scripts that export the spec and the runtime
code must be changed to match, otherwise the next export reintroduces every defect.
"""
from __future__ import annotations

import copy
import datetime
import json
import re
import sys

ROUTING = "external_runtime_routing_config"
TIERS_REF = ROUTING + ".tiers"
MODEL_ID = re.compile(r"wan2\.7-image-pro|qwen-image-3\.0-pro|wan3\.0-video|happyhorse-1\.1(?:-[a-z0-9]+)?|"
                      r"(?:fish-audio-)?s2\.1-pro|(?:fish-audio-)?drama-3|qwen-audio-3\.0-tts-plus|qwen3-tts-flash")
STOP = {"section", "block", "copy", "plan", "pack", "report", "options", "source", "notes", "note", "label",
        "map", "summary", "lines", "text", "the", "and", "for", "json", "markdown", "list", "brief", "items"}
LOG: list[str] = []


def log(ref: str, msg: str) -> None:
    LOG.append(f"[{ref}] {msg}")


def walk_strings(node, fn):
    """Apply fn to every string value in place."""
    if isinstance(node, dict):
        for k, v in list(node.items()):
            if isinstance(v, str):
                node[k] = fn(v)
            else:
                walk_strings(v, fn)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            if isinstance(v, str):
                node[i] = fn(v)
            else:
                walk_strings(v, fn)


def add_once(lst: list, item) -> bool:
    if item in lst:
        return False
    lst.append(item)
    return True


def must_do(col: dict, line: str) -> None:
    add_once(col["system_instruction"].setdefault("must_do", []), line)


def schema_prop(col: dict, name: str, spec: dict, required: bool = False) -> None:
    for key in ("json_schema", "value_json_schema"):
        sch = col.get("output_contract", {}).get(key)
        if isinstance(sch, dict) and isinstance(sch.get("properties"), dict):
            sch["properties"].setdefault(name, copy.deepcopy(spec))
            if required and isinstance(sch.get("required"), list):
                add_once(sch["required"], name)


def patch(d: dict) -> dict:
    cols = d["columns"]
    A = {c["field_id"]: c for c in cols}
    version = str(d.get("architecture_version", "0.0"))
    live_keys = [k for k in d if k != "retired_columns"]
    rt = d["runtime_and_self_improvement_configurations"]
    routing = d[ROUTING]

    # ---- A1 project and bucket placeholders
    n = [0]

    def unpin(s: str) -> str:
        t = re.sub(r"gs://legalai-\d+-seo-waterfall-v2-assets", "gs://${GCS_ASSETS_BUCKET}", s)
        t = re.sub(r"legalai-\d+", "${GCP_PROJECT}", t)
        n[0] += t != s
        return t
    for k in live_keys:
        if isinstance(d[k], str):
            d[k] = unpin(d[k])
        else:
            walk_strings(d[k], unpin)
    if n[0]:
        log("A1", f"replaced hard-coded project/bucket in {n[0]} strings with ${{GCP_PROJECT}} / ${{GCS_ASSETS_BUCKET}}")

    # ---- A8 one true-peak value (-1.5 dBTP), before engines are moved
    prof = d["multimodal_render_engine_profiles"]
    peak = [0]

    def fix_peak(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if re.search(r"true_peak|dbtp", k, re.I) and isinstance(v, (int, float)) and not isinstance(v, bool) and v != -1.5:
                    node[k] = -1.5
                    peak[0] += 1
                else:
                    fix_peak(v)
        elif isinstance(node, list):
            for v in node:
                fix_peak(v)
    fix_peak(prof)
    fix_peak(routing)
    if peak[0]:
        log("A8", f"set {peak[0]} true-peak ceilings to -1.5 dBTP")

    # ---- A2/A3 model IDs live only in the routing config
    if isinstance(prof.get("engines"), dict) and prof["engines"]:
        routing.setdefault("render_engines", {}).update(prof.pop("engines"))
        prof["engines_ref"] = ROUTING + ".render_engines"
        log("A3", "moved multimodal_render_engine_profiles.engines to external_runtime_routing_config.render_engines")
    for tier, cfg in (prof.get("render_tiers") or {}).items():
        if not isinstance(cfg, dict):
            continue
        rtier = routing["tiers"].get(tier, {})
        if isinstance(cfg.get("candidates"), list) and any(MODEL_ID.search(str(x)) for x in cfg["candidates"]):
            rtier.setdefault("render_model_candidates", cfg["candidates"])
            cfg["candidates"] = f"ref:{TIERS_REF}.{tier}.render_model_candidates"
        for src, dst in (("primary_engine", "render_model"), ("fallback_engine", "fallback_render_model")):
            if isinstance(cfg.get(src), str) and MODEL_ID.search(cfg[src]):
                rtier.setdefault(dst, cfg[src])
                cfg[src] = f"ref:{TIERS_REF}.{tier}.{dst}"
                log("A3", f"render_tiers.{tier}.{src} now references the routing config")
    audit = d["wiring_verification_audit"]
    for key, dst in (("fish_audio_tts_primary", "render_model"), ("fish_audio_tts_fallback", "fallback_render_model")):
        if key in audit and MODEL_ID.search(str(audit[key])):
            audit[key.replace("fish_audio_", "")] = f"ref:{TIERS_REF}.tts_tier.{dst}"
            del audit[key]
    if "fish_audio_tts_verified" in audit:
        audit["tts_verified"] = audit.pop("fish_audio_tts_verified")

    def scrub(s: str) -> str:
        t = s.replace("Primary Fish Audio TTS engine (s2.1-pro).", f"Primary TTS engine, resolved from {TIERS_REF}.tts_tier.render_model.")
        t = t.replace("Fallback Fish Audio expressive engine (drama-3).", f"Fallback TTS engine, resolved from {TIERS_REF}.tts_tier.fallback_render_model.")
        t = re.sub(r"\s*\((?:incl\. )?[^()]*?(?:s2\.1-pro|drama-3)[^()]*\)", "", t)
        t = re.sub(r"Fish Audio human-natural TTS", "Human-natural TTS", t)
        t = re.sub(r"Fish Audio(?: TTS)?", "TTS", t)
        t = re.sub(r"Wan/Qwen image", "image", t)
        t = re.sub(r"Wan/HappyHorse video", "video", t)
        t = MODEL_ID.sub("the routed engine", t)
        return re.sub(r"\bTTS TTS\b", "TTS", t)
    before = json.dumps({k: d[k] for k in live_keys if k != ROUTING})
    for k in live_keys:
        if k != ROUTING and not isinstance(d[k], str):
            walk_strings(d[k], scrub)
    if json.dumps({k: d[k] for k in live_keys if k != ROUTING}) != before:
        log("A2", "removed vendor and model names from columns and descriptive text outside the routing config")

    # ---- A4 providers for every render model
    providers = routing.setdefault("providers", {})
    known = {m for p in providers.values() for m in p.get("models", [])}
    render_models: list[str] = []
    for cfg in routing["tiers"].values():
        for key in ("render_model", "fallback_render_model"):
            if cfg.get(key):
                add_once(render_models, cfg[key])
        for m in cfg.get("render_model_candidates", []) or []:
            add_once(render_models, m)
    for m in render_models:
        if m in known:
            continue
        pid, name = ("happyhorse", "HappyHorse video generation") if m.startswith("happyhorse") else \
                    ("alibaba", "Alibaba Model Studio (Wan and Qwen image, video and audio)")
        entry = providers.setdefault(pid, {"display_name": name, "models": []})
        if add_once(entry["models"], m):
            log("A4", f"registered {m} under provider {pid}")

    # ---- A11 aliases must not duplicate tiers
    if routing.get("aliases") == routing.get("tiers") and "aliases" in routing:
        routing["aliases"] = {name: {"$ref": f"#/{ROUTING}/tiers/{name}"} for name in routing["tiers"]}
        log("A11", "aliases converted from a copy of tiers to a pointer map")

    # ---- A5 declare every row token
    token = re.compile(r"\{\{\s*row\.(L\d-\d{3})")
    for c in cols:
        body = json.dumps({k: v for k, v in c.items() if k != "upstream_left_to_right_tokens"})
        for ref in sorted(set(token.findall(body))):
            if ref != c["field_id"] and ref in A and ref not in c["depends_on"]:
                c["depends_on"].append(ref)
                log("A5", f"{c['field_id']}: declared dependency on {ref}")

    # ---- B2 asset queue inputs
    q = A["L6-515"]
    for fid in ("L5-907", "L5-908", "L5-913"):
        if fid in A and set(q["content_types"]) <= set(A[fid]["content_types"]) and add_once(q["depends_on"], fid):
            log("B2", f"L6-515: added dependency on {fid}")
    if "L5-905" in A and "L5-905" not in json.dumps(q):
        q["optional_inputs"] = [{"field_id": "L5-905", "when_content_types": A["L5-905"]["content_types"],
                                 "note": "Commercial-only gallery prompts. Read when present; never required."}]
        must_do(q, "Include L5-905 gallery prompts in the queue when the row's content type produces them; "
                   "their absence on editorial and technical archetypes is not an error.")
        log("B2", "L6-515: L5-905 documented as an optional input")

    # ---- B4 Open Graph / X metadata and author bio
    m = A["L6-502"]
    must_do(m, "Emit Open Graph (og:title, og:description, og:type, og:url, og:image) and X card tags, derived "
               "deterministically from L4-301, L4-302, L4-303 and L5-902. No model call.")
    schema_prop(m, "open_graph", {"type": "object", "description": "og:title, og:description, og:type, og:url, og:image."})
    schema_prop(m, "x_card", {"type": "object", "description": "twitter:card, twitter:title, twitter:description, twitter:image."})
    g = A["L4-910"]
    must_do(g, "Emit a Person or Organization author node carrying author_bio, built only from the row's "
               "first_party_evidence. When no author evidence is supplied, omit the node; never invent an author.")
    schema_prop(g, "author_bio", {"type": ["string", "null"], "description": "Verifiable author bio from first-party evidence, or null."})
    log("B4", "L6-502 now specifies Open Graph / X card output; L4-910 now specifies an evidence-based author_bio")

    # ---- A6 references to retired columns in playbooks
    fixes = {
        "verify local/market relevance report (L6-509) matches actual scope":
            "verify the market and locality scope in the quality report (L6-501) matches the page's actual scope",
        "Include a verifiable author bio (L4-355) linked via @id in L4-910":
            "Include the evidence-based author_bio from L4-910, linked via @id in its entity graph",
        "supplied L1-012 compliance_requirements":
            "the compliance requirements supplied in the base brief (L1-000)",
    }
    hits = [0]

    def repoint(s: str) -> str:
        t = s
        for old, new in fixes.items():
            t = t.replace(old, new)
        hits[0] += t != s
        return t
    for k in live_keys:
        if k != "columns" and not isinstance(d[k], str):
            walk_strings(d[k], repoint)
    if hits[0]:
        log("A6", f"repointed {hits[0]} playbook references from retired columns to active ones")

    # ---- A7 tier thresholds text
    def tiers(s: str) -> str:
        return s.replace("MASTERPIECE (>=90), PUBLICATION_READY (>=80), NEEDS_REFINEMENT (>=65), BELOW_BAR (<65)",
                         "MASTERPIECE (>=92), PUBLICATION_READY (>=82), NEEDS_POLISH (>=70), BELOW_BAR (<70)")
    before = json.dumps(d["excel_workbook_63col_schema"])
    walk_strings(d["excel_workbook_63col_schema"], tiers)
    if json.dumps(d["excel_workbook_63col_schema"]) != before:
        log("A7", "Excel tier description aligned with the scorer (92/82/70, NEEDS_POLISH)")

    # ---- A9 FAQ list rule matches the 10-15 item schema
    registry = d["validation_rules_registry"]
    new_rule = {"rule_id": "VAL_LIST_RANGE_10_15", "rule_name": "List has 10 to 15 items", "rule_type": "list_len_range",
                "rule_config_json": {"min_len": 10, "max_len": 15}, "severity": "error"}
    if not any(r.get("rule_id") == new_rule["rule_id"] for r in registry):
        registry.append(new_rule)
    faq = A["L4-907"]
    oc = faq["output_contract"]
    if "VAL_LIST_MIN_5" in oc.get("validation_rule_ids", []):
        oc["validation_rule_ids"] = ["VAL_LIST_RANGE_10_15" if x == "VAL_LIST_MIN_5" else x for x in oc["validation_rule_ids"]]
        faq["validation_rules"] = [copy.deepcopy(new_rule) if r.get("rule_id") == "VAL_LIST_MIN_5" else r
                                   for r in faq.get("validation_rules", [])]
        oc["resolved_output_contract_text"] = oc.get("resolved_output_contract_text", "").replace(
            "at least 5 items", "between 10 and 15 items")
        log("A9", "L4-907 bound to VAL_LIST_RANGE_10_15; contract text now says 10 to 15 items")

    # ---- A10 site_base_url in the upload table, enum multi_col_ag
    for t in d["database_postgresql_schema"].get("tables", []):
        if t.get("table_name") == "excel_upload_rows" and not any(c.get("name") == "site_base_url" for c in t["columns"]):
            idx = next((i for i, c in enumerate(t["columns"]) if c.get("name") == "target_market"), len(t["columns"]) - 1)
            t["columns"].insert(idx + 1, {"name": "site_base_url", "sql_type": "TEXT", "nullable": True})
            log("A10", "excel_upload_rows: added site_base_url TEXT")
    af = [0]

    def ag(s: str) -> str:
        af[0] += "multi_col_af" in s
        return s.replace("multi_col_af", "multi_col_ag")
    for k in live_keys:
        if not isinstance(d[k], str):
            walk_strings(d[k], ag)
    if af[0]:
        log("A10", f"upload_mode enum multi_col_af -> multi_col_ag in {af[0]} places")

    # ---- A13 deterministic nodes carry no prompt/approval metadata
    cleared = 0
    for c in cols:
        if c["abstract_tier_binding"].get("capability_tier") == "deterministic_tool_tier":
            w = c["langfuse_wiring"]
            if w.get("langfuse_prompt_name") or w.get("approval_flow_trace_name"):
                w["langfuse_prompt_name"] = None
                w["approval_flow_trace_name"] = None
                cleared += 1
    if cleared:
        log("A13", f"cleared prompt and approval metadata on {cleared} deterministic nodes")

    # ---- B3 dead validation rules
    rest = json.dumps({k: v for k, v in d.items() if k not in ("retired_columns", "validation_rules_registry")})
    for r in registry:
        if rest.count('"%s"' % r.get("rule_id")) == 0 and r.get("is_active") is not False:
            r["is_active"] = False
            r["inactive_reason"] = "No active column references this rule."
            log("B3", f"rule {r.get('rule_id')} marked inactive")

    # ---- gates: research brief, first-party evidence, human review
    rt.setdefault("research_brief_contract", {
        "source": "search-silo (see search-silo/docs/PIPELINE_INTEGRATION.md)",
        "path_pattern": "<briefs_dir>/<domain>/<keyword-slug>.json",
        "row_fields": ["research_brief_path", "research_brief_sha256"],
        "rule": "Research columns use only what the research_brief contains. Where the brief lists an input under "
                "missing_data, the column outputs INSUFFICIENT_DATA: <reason> and stops. It never estimates.",
        "consumers": ["L2-101", "L2-102", "L2-901", "L2-902", "L3-901", "L3-902", "L4-910"],
    })
    rt.setdefault("first_party_evidence_contract", {
        "input": "first_party_evidence block inside the base brief (L1-000): real projects, measured numbers, "
                 "credentials, named people, review excerpts, each with a source the business can show.",
        "rule": "L4-904 and the author node in L4-910 use only first_party_evidence. When it is empty, L4-904 outputs "
                "INSUFFICIENT_EVIDENCE and the row cannot pass the publish gate.",
    })
    rt.setdefault("human_review_gate", {
        "required": True,
        "applies_before": "any CMS publish or release bundle",
        "enforced_by": "L6-502",
        "rule": "No row is publish-ready until a named person has completed human review: facts checked against "
                "sources, first-party evidence confirmed, titles, meta descriptions, structured data and alt text read.",
        "record": ["human_review.approved_by", "human_review.approved_at", "human_review.notes"],
        "automated_gates_are_not_a_substitute": True,
    })
    base = A["L1-000"]
    must_do(base, "Parse an optional first_party_evidence block and the research_brief_path / research_brief_sha256 "
                  "fields. Pass them through unchanged; never fill them in.")
    schema_prop(base, "first_party_evidence", {"type": ["array", "object", "null"], "description": "Evidence supplied by the business."})
    schema_prop(base, "research_brief_path", {"type": ["string", "null"]})
    schema_prop(base, "research_brief_sha256", {"type": ["string", "null"]})
    proof = A["L4-904"]
    must_do(proof, "Use only the row's first_party_evidence for proof, cases, numbers and credentials. When it is "
                   "empty, output exactly INSUFFICIENT_EVIDENCE and nothing else.")
    ctx = proof["system_instruction"].get("dynamic_context_skeleton")
    if isinstance(ctx, dict) and "first_party_evidence" not in ctx:
        ctx["first_party_evidence"] = "{{row.L1-000.excel_base_brief}}"
    add_once(proof["depends_on"], "L1-000")
    for fid in ("L2-101", "L2-102", "L2-901", "L2-902", "L3-901", "L3-902"):
        if fid in A:
            must_do(A[fid], "Read the row's research_brief. Use only data it contains; where it lists an input under "
                            "missing_data, output INSUFFICIENT_DATA: <reason> for that part. Never estimate search data.")
    if "L6-501" in A:
        must_do(A["L6-501"], "Fail the row when a research column returned INSUFFICIENT_DATA or L4-904 returned "
                             "INSUFFICIENT_EVIDENCE, and name the missing input.")
    must_do(m, "Set publish_status to AWAITING_HUMAN_REVIEW. Mark a row publish-ready only when human_review.approved_by "
               "and human_review.approved_at are present.")
    schema_prop(m, "publish_status", {"type": "string", "enum": ["AWAITING_HUMAN_REVIEW", "APPROVED_FOR_PUBLISH", "BLOCKED"]}, required=True)
    schema_prop(m, "human_review", {"type": ["object", "null"], "description": "approved_by, approved_at, notes."})
    log("gate", "added research brief contract, first-party evidence contract and human review gate; wired the consuming columns")

    # ---- B6 per-column replacement status on retired columns
    text = {f: (c["field_name"] + " " + json.dumps(c["system_instruction"].get("objective", "")) + " "
                + " ".join((c["output_contract"].get("json_schema") or {}).get("properties", {}).keys())).lower()
            for f, c in A.items()}
    override = {"og_title": "L6-502", "og_description": "L6-502", "x_title": "L6-502", "x_description": "L6-502",
                "author_bio_block": "L4-910"}
    counts = {"covered_by": 0, "stage_level_only": 0, "dropped": 0}
    for r in d["retired_columns"]:
        name = r["field_name"]
        toks = [t for t in name.lower().split("_") if t not in STOP and len(t) > 2]
        claimed = set(re.findall(r"L\d-\d{3}", r.get("replaced_by", "")))
        for mm in re.finditer(r"(L\d)-(\d{3})\.\.(?:L\d-)?(\d{3})", r.get("replaced_by", "")):
            claimed |= {f"{mm.group(1)}-{i:03d}" for i in range(int(mm.group(2)), int(mm.group(3)) + 1)}
        if name in override:
            status = f"covered_by:{override[name]}"
        else:
            full = [f for f, t in text.items() if toks and all(tok in t for tok in toks)]
            full.sort(key=lambda f: (f not in claimed, f))
            anywhere = any(tok in t for t in text.values() for tok in toks)
            if full:
                status = "covered_by:" + ",".join(full[:3])
            elif toks and not anywhere:
                status = "dropped"
            else:
                status = "stage_level_only:" + r.get("replaced_by", "")
        r["replacement_status"] = status
        counts[status.split(":")[0]] += 1
    rt["retired_column_replacement_method"] = (
        "covered_by = an active column's name, objective or output keys contain every distinguishing word of the "
        "retired column's name; dropped = no active column contains any of them; stage_level_only = only the "
        "stage-level claim exists and no specific column was matched. Word matching is a heuristic; review before relying on it.")
    log("B6", f"replacement_status set on {len(d['retired_columns'])} retired columns: {counts}")

    # ---- A12 one version number
    def reversion(s: str) -> str:
        return re.sub(r"(?<![\d.])\d\.\d(?![\d])", version, s)
    changed = 0
    d["spec_version"] = f"enterprise_waterfall_v{version}_audit_patched_60col_production_spec"

    def fix_versions(node):
        nonlocal changed
        if isinstance(node, dict):
            for k, v in node.items():
                if re.search(r"(architecture_version|schema_version|\$id)$", k) and isinstance(v, str):
                    nv = reversion(v)
                    changed += nv != v
                    node[k] = nv
                elif k == "spec_version" and isinstance(v, str) and node is not d:
                    nv = reversion(v)
                    changed += nv != v
                    node[k] = nv
                elif k != "columns" and k != "retired_columns":
                    fix_versions(v)
        elif isinstance(node, list):
            for v in node:
                fix_versions(v)
    fix_versions(d)
    if changed:
        log("A12", f"normalised {changed} version tags to {version}")

    # ---- B1 recompute the audit counters from the data
    undeclared = 0
    for c in cols:
        body = json.dumps({k: v for k, v in c.items() if k != "upstream_left_to_right_tokens"})
        undeclared += any(u not in c["depends_on"] and u != c["field_id"] for u in set(token.findall(body)))
    audit["undeclared_prompt_dependency_violations"] = undeclared
    audit["hardcoded_model_id_violations_in_columns"] = sum(1 for c in cols if MODEL_ID.search(json.dumps(c)))
    audit["counters_recomputed_by"] = "scripts/claude_patch_waterfall_spec.py"
    rt["audit_patch"] = {"tool": "scripts/claude_patch_waterfall_spec.py", "base_architecture_version": version,
                         "applied_at": rt.get("audit_patch", {}).get("applied_at") or datetime.date.today().isoformat(),
                         "scope": "spec file only; generator scripts and runtime code must be changed to match"}
    return d


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    with open(argv[1], encoding="utf-8") as fh:
        spec = json.load(fh)
    out = patch(copy.deepcopy(spec))
    with open(argv[2], "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    for line in LOG:
        print(line)
    print(f"\nwrote {argv[2]} ({len(LOG)} change groups)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
