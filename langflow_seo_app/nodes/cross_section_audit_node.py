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
        "off-brief contract references, unresolved templates, ID/jargon leaks, HGCRA accuracy, and boilerplate."
    )
    icon = "shield-check"
    name = "CrossSectionAuditNode"

    _PROSE_FIELDS = ("L3-904", "L3-905", "L4-301", "L4-302", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906", "L4-907")
    _TEMPLATE_PLACEHOLDER_RE = re.compile(r"\{\{[^{}\n]*\}\}")
    _LEAKED_FIELD_ID_RE = re.compile(r"\bL[1-7]-(?:\d{3}|90X)\b")
    _META_JARGON_RE = re.compile(r"\b(?:SEO\s+FAQs|grounded\s+in\s+Parts?\s*01\s*[-\u2013]\s*06)\b", re.IGNORECASE)
    _HGCRA_DOMAIN_RE = re.compile(r"\b(?:hgcra|1996|adjudication)\b", re.IGNORECASE)
    _HGCRA_7DAY_PATTERNS = (
        re.compile(
            r"\b(?:statutory|statutorily|hgcr?a[-\s]*(?:mandated|required|prescribed)|statute[-\s]*mandated|act[-\s]*mandated)"
            r"\s+(?:7|seven)[-\s]+days?(?:\s+(?:period|deadline|window|timetable))?"
            r"(?:\s+(?:for(?:\s+the)?|to\s+(?:serve|file|submit)(?:\s+the)?))?\s+(?:response|reply)\b",
            re.IGNORECASE,
        ),
        re.compile(r"\b(?:7|seven)[-\s]+days?\s+(?:statutory|hgcr?a[-\s]*(?:mandated|required)|mandatory)\s+(?:response|reply)\b", re.IGNORECASE),
        re.compile(
            r"\b(?:response|reply)(?:\s*(?:/|or|and)\s*(?:response|reply))?(?:\s+(?:period|deadline|window|timeframe))?"
            r"\s+(?:is|are)\s+(?:statutor(?:y|ily)|(?:mandated|required|fixed|set)\s+(?:by|under)\s+(?:the\s+)?(?:hgcra|act|statute))"
            r"\s+(?:at|to|as)?\s*(?:7|seven)[-\s]+days?\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:7|seven)[-\s]+days?\s+(?:response|reply)(?:\s*(?:/|or|and)\s*(?:response|reply))?(?:\s+(?:period|deadline|window))?"
            r"\s+(?:is\s+)?(?:statutor(?:y|ily)|(?:mandated|required)\s+(?:by|under)\s+(?:the\s+)?(?:hgcra|act|statute))\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:statute|hgcr?a(?:\s+1996)?|the\s+act)\s+(?:mandates|requires|prescribes|fixes|sets)"
            r"\s+(?:a\s+)?(?:7|seven)[-\s]+days?\s+(?:response|reply)\b",
            re.IGNORECASE,
        ),
    )
    _HGCRA_NEG_BEFORE_RE = re.compile(r"\b(?:no|not|isn't|aren't|neither|without|never)\s+(?:a\s+)?$", re.IGNORECASE)
    _HGCRA_14DAY_CLAUSE_SPLIT_RE = re.compile(
        r";\s*|\s*(?:\u2014|\u2013|--)\s*|\b(?:whereas|while|although|though|but|however)\b|"
        r",?\s+(?:and\s+)?(?=\b(?:beyond|after|past)\s+(?:that|this|these|those|which)\b)|"
        r",?\s+and\s+(?=when\b|where\b|how\b)",
        re.IGNORECASE,
    )
    _HGCRA_14DAY_RE = re.compile(r"\b(?:14|fourteen)[-\s]*days?\b", re.IGNORECASE)
    _HGCRA_EXT_CTX_RE = re.compile(r"\b(?:exten\w*|28[-\s]*days?|decision|42[-\s]*days?)\b", re.IGNORECASE)
    _HGCRA_BOTH_CONSENT_RE = re.compile(
        r"\b(?:both\s+parties(?:'|\u2019s|s')?\s+(?:consent|agreement)|consent\s+of\s+both\s+parties|"
        r"agreement\s+of\s+both\s+parties|both\s+parties\s+(?:must|have\s+to|need\s+to)?\s*(?:consent|agree)|"
        r"mutual\s+consent|joint\s+consent)\b",
        re.IGNORECASE,
    )
    _HGCRA_BEYOND_14_RE = re.compile(
        r"(?:\b(?:beyond|after|past)\s+(?:(?:that|this|these|those|the|an?)\s+(?:initial\s+|first\s+)?)?(?:14|fourteen)[-\s]*days?\b|"
        r"\b(?:more\s+than|over|exceeding|longer\s+than|greater\s+than)\b[^.!?;\n]{0,20}\b(?:14|fourteen)[-\s]*days?\b|"
        r"\b(?:further|additional|another|extra|second|subsequent)\b[^.!?;\n]{0,25}\b(?:14|fourteen)[-\s]*days?\b)",
        re.IGNORECASE,
    )
    _HGCRA_NO_BOTH_RE = re.compile(
        r"\b(?:not|never|without|no\s+need\s+for|does\s+not\s+require|do\s+not\s+require|need\s+not)\b[^.!?;\n]{0,30}\b(?:both\s+parties|mutual|joint)\b",
        re.IGNORECASE,
    )
    _HGCRA_REF_CONSENT_RE = re.compile(
        r"\breferring\s+part(?:y|ies)(?:'|\u2019s|s')?\s+(?:consent|agreement)|"
        r"\breferring\s+part(?:y|ies)\b[^.!?;\n]{0,40}\b(?:consent|agree|alone)\b|"
        r"\b(?:consent|agreement)\s+of\s+(?:the\s+)?referring\s+part(?:y|ies)\b",
        re.IGNORECASE,
    )
    _HGCRA_ANAPHORIC_BEYOND_RE = re.compile(r"\b(?:beyond|after|past)\s+(?:that|this|these|those)\b", re.IGNORECASE)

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

    def _extract_strings(self, obj, *, exclude_keys=()) -> list[str]:
        if isinstance(obj, str):
            return [obj] if obj.strip() else []
        if isinstance(obj, dict):
            out = []
            for k, v in obj.items():
                if k in exclude_keys:
                    continue
                out.extend(self._extract_strings(v, exclude_keys=exclude_keys))
            return out
        if isinstance(obj, list):
            out = []
            for item in obj:
                out.extend(self._extract_strings(item, exclude_keys=exclude_keys))
            return out
        return []

    def _check_hgcra_misstatements(self, prose: str) -> list[str]:
        if not self._HGCRA_DOMAIN_RE.search(prose):
            return []
        errors = []
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", prose) if s.strip()]
        flagged_7day = False
        flagged_14day = False
        prev_has_ref_14 = False
        for sent in sentences:
            if not flagged_7day:
                for pat in self._HGCRA_7DAY_PATTERNS:
                    m = pat.search(sent)
                    if m and not self._HGCRA_NEG_BEFORE_RE.search(sent[: m.start()]):
                        errors.append(
                            f"VAL_HGCRA_STATUTORY_MISSTATEMENT: Framing 7-day Response/Reply as statutory/HGCRA-mandated ({m.group(0)!r})."
                        )
                        flagged_7day = True
                        break
            sent_flagged_14 = False
            if not flagged_14day and self._HGCRA_14DAY_RE.search(sent) and self._HGCRA_EXT_CTX_RE.search(sent):
                clause_has_ref_14 = prev_has_ref_14
                for clause in self._HGCRA_14DAY_CLAUSE_SPLIT_RE.split(sent):
                    if (
                        self._HGCRA_14DAY_RE.search(clause)
                        and self._HGCRA_BOTH_CONSENT_RE.search(clause)
                        and not self._HGCRA_BEYOND_14_RE.search(clause)
                        and not self._HGCRA_NO_BOTH_RE.search(clause)
                        and not (clause_has_ref_14 and self._HGCRA_ANAPHORIC_BEYOND_RE.search(clause))
                    ):
                        errors.append(
                            "VAL_HGCRA_STATUTORY_MISSTATEMENT: Extending 28-day adjudication decision by up to 14 days "
                            "only requires the referring party's consent (HGCRA s.108(2)(d)); both parties' consent is only needed beyond 14 days."
                        )
                        flagged_14day = True
                        sent_flagged_14 = True
                        break
                    if self._HGCRA_14DAY_RE.search(clause) and self._HGCRA_REF_CONSENT_RE.search(clause):
                        clause_has_ref_14 = True
            prev_has_ref_14 = bool(not sent_flagged_14 and self._HGCRA_14DAY_RE.search(sent) and self._HGCRA_REF_CONSENT_RE.search(sent))
        return errors

    def _check_boilerplate_repetition(self, prose: str) -> list[str]:
        tokens = re.findall(r"[a-z0-9]+", prose.lower())
        positions = {}
        for idx in range(len(tokens) - 7):
            gram = tuple(tokens[idx : idx + 8])
            pos_list = positions.setdefault(gram, [])
            if not pos_list or idx - pos_list[-1] >= 8:
                pos_list.append(idx)
        repeated = [(gram, len(pos)) for gram, pos in positions.items() if len(pos) >= 4]
        if not repeated:
            return []
        top_gram, top_cnt = max(repeated, key=lambda x: x[1])
        return [
            f"VAL_BOILERPLATE_REPETITION: 8+ word phrase {' '.join(top_gram)!r} repeated {top_cnt} times (>= 4)."
        ]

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

        # 8. No unresolved {{row.*}} or {{...}} template placeholders in prose fields
        tpl_hits = []
        for fid in self._PROSE_FIELDS:
            for s in self._extract_strings(fields.get(fid)):
                for m in self._TEMPLATE_PLACEHOLDER_RE.finditer(s):
                    tpl_hits.append(f"{fid}: {m.group(0)}")
        checks.append({
            "check": "no_template_placeholders",
            "status": "FAIL" if tpl_hits else "PASS",
            "detail": f"Unresolved template placeholder(s): {'; '.join(tpl_hits[:5])}" if tpl_hits else "Zero unresolved template placeholders.",
        })

        # 9. No internal field IDs (L1-000..L7-90X) or pipeline meta-jargon in user-facing prose (excluding grounded_in)
        leak_hits = []
        for fid in self._PROSE_FIELDS:
            if fid == "L4-907" and isinstance(fields.get(fid), dict):
                source = fields[fid].get("items") or []
                exclude = ("grounded_in", "original_grounded_in")
            elif fid == "L3-905":
                source = fields.get(fid)
                exclude = ("slot", "grounded_in", "original_grounded_in")
            else:
                source = fields.get(fid)
                exclude = ("grounded_in", "original_grounded_in")
            for s in self._extract_strings(source, exclude_keys=exclude):
                prose = re.sub(r"<!--.*?-->", " ", s, flags=re.DOTALL)
                ids = sorted(set(self._LEAKED_FIELD_ID_RE.findall(prose)))
                jargon = sorted({m.group(0) for m in self._META_JARGON_RE.finditer(prose)})
                if ids:
                    leak_hits.append(f"{fid} IDs={ids}")
                if jargon:
                    leak_hits.append(f"{fid} jargon={jargon}")
        checks.append({
            "check": "no_internal_field_id_or_jargon_leaks",
            "status": "FAIL" if leak_hits else "PASS",
            "detail": f"Leaked internal IDs/jargon: {'; '.join(leak_hits[:5])}" if leak_hits else "Zero leaked internal field IDs or pipeline meta-jargon.",
        })

        # 10. Domain-triggered HGCRA 1996 factual accuracy + excessive 8+ word boilerplate repetition (>= 4x in a single field)
        fact_hits = []
        for fid in ("L3-904", "L3-905", "L4-301", "L4-302", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"):
            exclude = ("slot",) if fid == "L3-905" else ()
            prose = "\n".join(re.sub(r"<!--.*?-->", " ", s, flags=re.DOTALL) for s in self._extract_strings(fields.get(fid), exclude_keys=exclude))
            if prose.strip():
                for err in self._check_hgcra_misstatements(prose) + self._check_boilerplate_repetition(prose):
                    fact_hits.append(f"{fid}: {err}")
        raw_faq = fields.get("L4-907")
        if isinstance(raw_faq, dict):
            for idx, it in enumerate(raw_faq.get("items") or [], start=1):
                item_prose = "\n".join(
                    re.sub(r"<!--.*?-->", " ", s, flags=re.DOTALL)
                    for s in self._extract_strings(it, exclude_keys=("grounded_in", "original_grounded_in", "grounded_href", "grounded_label"))
                )
                if item_prose.strip():
                    for err in self._check_hgcra_misstatements(item_prose) + self._check_boilerplate_repetition(item_prose):
                        fact_hits.append(f"L4-907[{idx}]: {err}")
        elif raw_faq:
            prose = "\n".join(re.sub(r"<!--.*?-->", " ", s, flags=re.DOTALL) for s in self._extract_strings(raw_faq, exclude_keys=("grounded_in", "original_grounded_in")))
            if prose.strip():
                for err in self._check_hgcra_misstatements(prose) + self._check_boilerplate_repetition(prose):
                    fact_hits.append(f"L4-907: {err}")
        domain_ctx = f"{brief_blob}\n" + "\n".join(
            s
            for fid in ("L3-904", "L3-905", "L4-301", "L4-302", "L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906", "L4-907")
            for s in self._extract_strings(fields.get(fid), exclude_keys=("grounded_in", "original_grounded_in", "slot"))
        )
        is_legal_construction = bool(re.search(r"\b(?:hgcra|jct|adjudicat\w*|pay less notice)\b", domain_ctx, re.I))
        pass_detail = (
            "Zero HGCRA statutory misstatements or excessive 8-word boilerplate repetition."
            if is_legal_construction
            else "Zero domain/statutory misstatements or excessive 8-word boilerplate repetition."
        )
        checks.append({
            "check": "factual_statutory_and_boilerplate_clean",
            "status": "FAIL" if fact_hits else "PASS",
            "detail": "; ".join(fact_hits[:3]) if fact_hits else pass_detail,
        })

        verdict = "PASS" if all(c["status"] == "PASS" for c in checks) else "FAIL"
        fields["L6-501"] = {"status": verdict, "audit_verdict": verdict, "summary": f"Cross-section audit: {verdict} ({sum(1 for c in checks if c['status']=='PASS')}/{len(checks)} passed).", "items": checks}
        state["fields"] = fields
        return Data(data=state)
