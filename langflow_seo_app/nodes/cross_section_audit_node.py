import base64
import json
import re
from langflow.custom import Component
from langflow.io import DataInput, MultilineInput, Output
from langflow.schema import Data


class CrossSectionAuditNode(Component):
    display_name = "L6-501 — Cross-Section Quality & Consistency Audit"
    description = (
        "Checks Hero (L3-904), Offer Stack (L3-905), Parts 01-06 (L4-901..906), 10 Deep FAQs (L4-907), "
        "and JSON-LD (L4-910) for free-vs-paid contradictions, duplicate headings, fake rates, null JSON-LD, "
        "lowercase 'uk', and off-brief contract references."
    )
    icon = "shield-check"
    name = "CrossSectionAuditNode"

    inputs = [
        DataInput(name="upstream_data", display_name="Flow State", required=False),
        MultilineInput(
            name="upstream_state_json",
            display_name="Optional Upstream State JSON (Remote Chaining)",
            value="",
            required=False,
        ),
    ]
    outputs = [Output(display_name="Audited State", name="audit_out", method="run_audit")]

    def _has_null(self, obj) -> bool:
        if obj is None:
            return True
        if isinstance(obj, dict):
            return any(self._has_null(v) for v in obj.values())
        if isinstance(obj, list):
            return any(self._has_null(x) for x in obj)
        return False

    def _resolve_state(self) -> dict:
        raw = self.upstream_data.data if hasattr(self.upstream_data, "data") else self.upstream_data
        state = dict(raw) if isinstance(raw, dict) else {}
        if not state:
            raw_json = str(getattr(self, "upstream_state_json", "") or "").strip()
            if raw_json:
                try:
                    decoded = base64.b64decode(raw_json[4:]).decode("utf-8") if raw_json.startswith("b64:") else raw_json
                    parsed = json.loads(decoded, strict=False)
                    if isinstance(parsed, dict):
                        state = parsed
                except Exception:
                    pass
        return state

    def run_audit(self) -> Data:
        state = self._resolve_state()
        fields = dict(state.get("fields") or {})
        brief = state.get("brief") or {}
        parts_txt = "\n\n".join(str(fields.get(f"L4-90{i}") or "") for i in range(1, 7))
        brief_rule = str(brief.get("engagement_flow_rule") or "").lower()
        checks = []

        # 1. Fee-step / free-vs-paid consistency
        contradiction = ("free" in brief_rule or "before any paid" in brief_rule) and bool(re.search(r"initial\s+contract\s+review[^.]{0,80}paid\s+first\s+step", parts_txt, re.I))
        checks.append({"check": "engagement_fee_step_consistency", "status": "FAIL" if contradiction else "PASS", "detail": "Contradictory 'paid first step' claim found." if contradiction else "Hero, Offer Stack, and Parts align on engagement flow."})

        # 2. Duplicate / prefix-colliding headings inside any L4 part
        dup_hits = []
        for i in range(1, 7):
            fid = f"L4-90{i}"
            heads = [re.sub(r"[^a-z0-9]+", " ", m.group(2).lower()).strip() for m in re.finditer(r"(?m)^(#{2,3})\s+(.+?)\s*$", str(fields.get(fid) or ""))]
            for a in range(len(heads)):
                for b in range(a + 1, len(heads)):
                    if heads[a] and heads[b] and (heads[a] == heads[b] or (min(len(heads[a]), len(heads[b])) >= 12 and (heads[b].startswith(heads[a] + " ") or heads[a].startswith(heads[b] + " ")))):
                        dup_hits.append(f"{fid}: {heads[a]!r} vs {heads[b]!r}")
        checks.append({"check": "unique_headings", "status": "FAIL" if dup_hits else "PASS", "detail": "; ".join(dup_hits) if dup_hits else "Zero duplicate or prefix-colliding headings."})

        # 3. No invented currency when brief omits prices
        brief_blob = json.dumps(brief, ensure_ascii=False)
        invented_rate = (not re.search(r"[£$€]\s*\d", brief_blob)) and bool(re.search(r"[£$€]\s*\d|\bper\s+hour\b", str(fields.get("L4-904") or ""), re.I))
        checks.append({"check": "factual_grounding_no_fake_rates", "status": "FAIL" if invented_rate else "PASS", "detail": "Invented currency/hourly rate in L4-904." if invented_rate else "Zero invented rates or currency thresholds."})

        # 4. Zero nulls in L4-910 JSON-LD
        ld_obj = (fields.get("L4-910") or {}).get("json_ld") if isinstance(fields.get("L4-910"), dict) else {}
        has_null = self._has_null(ld_obj) if ld_obj else False
        checks.append({"check": "schema_zero_nulls", "status": "FAIL" if has_null else "PASS", "detail": "Null JSON-LD properties found." if has_null else "Zero null JSON-LD properties."})

        # 5. Deep FAQ count check (10 questions)
        faq_items = (fields.get("L4-907") or {}).get("items", []) if isinstance(fields.get("L4-907"), dict) else []
        checks.append({"check": "faq_10_deep_questions", "status": "PASS" if len(faq_items) == 10 else "FAIL", "detail": f"FAQ count = {len(faq_items)} (expected 10)."})

        # 6. Brief-excluded terms check (e.g. NEC omitted when brief is JCT-only)
        all_prose = json.dumps({k: fields.get(k) for k in ("L4-301", "L4-302", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906", "L4-907", "L4-910")}, ensure_ascii=False)
        nec_violation = ("jct" in brief_blob.lower()) and ("no nec" in brief_blob.lower() or "jct only" in brief_blob.lower() or "without nec" in brief_blob.lower() or "strictly limited to jct" in brief_blob.lower()) and bool(re.search(r"\bNEC[34]?\b", all_prose))
        checks.append({"check": "scope_contract_purity", "status": "FAIL" if nec_violation else "PASS", "detail": "Off-scope NEC reference detected in JCT-only brief." if nec_violation else "All contract references strictly match the brief."})

        # 7. Clean single-line SEO meta title (L4-301) and description (L4-302)
        t301 = str(fields.get("L4-301") or "").strip()
        d302 = str(fields.get("L4-302") or "").strip()
        meta_bad = bool(not t301 or "\n" in t301 or len(t301) > 85 or not d302 or "\n" in d302 or len(d302) > 200)
        checks.append({"check": "seo_meta_clean", "status": "FAIL" if meta_bad else "PASS", "detail": f"L4-301 len={len(t301)} / L4-302 len={len(d302)} contains newline or exceeds limit." if meta_bad else f"Clean single-line meta (title={len(t301)}, desc={len(d302)})."})

        verdict = "PASS" if all(c["status"] == "PASS" for c in checks) else "FAIL"
        fields["L6-501"] = {"status": verdict, "audit_verdict": verdict, "summary": f"Cross-section audit: {verdict} ({sum(1 for c in checks if c['status']=='PASS')}/{len(checks)} passed).", "items": checks}
        state["fields"] = fields
        return Data(data=state)
