import base64
import json
import os
import re
import sys
import time
import types
import urllib.parse
import urllib.request
from langflow.custom import Component
from langflow.io import DataInput, IntInput, MultilineInput, Output
from langflow.schema import Data

_UNAPPROVED_MODELS = frozenset({
    "gemini-3.1-pro-preview",
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
    "claude-haiku-5-5",
})
_LEAKED_COLUMN_ID_RE = re.compile(r"\bL[1-7]-(?:\d{3}|90X)\b")
_TEMPLATE_LEAK_RE = re.compile(r"\{\{\s*(?:row\.[^}]+|[^}]+)\}\}")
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


def _assert_approved_model(model_id: str) -> str:
    m = str(model_id or "").strip()
    ml = m.lower()
    if not m or ml in _UNAPPROVED_MODELS or "legalai" in ml or "sft" in ml:
        raise ValueError(f"Unapproved model blocked: {model_id!r}")
    return m


def _get_prompt_cache() -> dict[tuple[str, str, str], tuple[float, str]]:
    mod_name = "_langflow_seo_prompt_cache"
    mod = sys.modules.get(mod_name)
    if mod is None:
        mod = types.ModuleType(mod_name)
        mod.store = {}
        sys.modules[mod_name] = mod
    store = getattr(mod, "store", None)
    if not isinstance(store, dict):
        store = {}
        mod.store = store
    return store


def _fetch_langfuse_prompt(field_id: str, ttl_s: int = 300) -> str:
    """Best-effort process-level cached fetch of production prompt overlay from Langfuse."""
    fid = str(field_id or "").strip()
    host = (os.getenv("LANGFUSE_HOST") or os.getenv("SEO_LANGFUSE_HOST") or "").strip().rstrip("/")
    pk = (os.getenv("LANGFUSE_PUBLIC_KEY") or os.getenv("SEO_LANGFUSE_PUBLIC_KEY") or "").strip()
    sk = (os.getenv("LANGFUSE_SECRET_KEY") or os.getenv("SEO_LANGFUSE_SECRET_KEY") or "").strip()
    if not (fid and host and pk and sk):
        return ""
    cache_key = (host, pk, fid)
    now = time.monotonic()
    cache = _get_prompt_cache()
    if ttl_s > 0:
        hit = cache.get(cache_key)
        if hit is not None and hit[0] > now:
            return hit[1]
    try:
        auth = base64.b64encode(f"{pk}:{sk}".encode("utf-8")).decode("ascii")
        prompt_name = fid if fid.startswith("seo-") else f"seo-{fid}"
        encoded = urllib.parse.quote(prompt_name, safe="")
        url = f"{host}/api/public/v2/prompts/{encoded}?label=production"
        req = urllib.request.Request(
            url,
            headers={"Authorization": f"Basic {auth}", "Accept": "application/json"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        raw_prompt = payload.get("prompt") if isinstance(payload, dict) else ""
        if isinstance(raw_prompt, list):
            prompt_txt = "\n".join(str(m.get("content") or "") for m in raw_prompt if isinstance(m, dict)).strip()
        else:
            prompt_txt = str(raw_prompt or "").strip()
        if prompt_txt:
            if ttl_s > 0:
                cache[cache_key] = (now + ttl_s, prompt_txt)
            return prompt_txt
    except Exception:
        pass
    return ""


def _check_hgcra_misstatements(prose: str) -> list[str]:
    if not _HGCRA_DOMAIN_RE.search(prose):
        return []
    errors: list[str] = []
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", prose) if s.strip()]
    flagged_7day = False
    flagged_14day = False
    prev_has_ref_14 = False
    for sent in sentences:
        if not flagged_7day:
            for pat in _HGCRA_7DAY_PATTERNS:
                m = pat.search(sent)
                if m and not _HGCRA_NEG_BEFORE_RE.search(sent[: m.start()]):
                    errors.append(
                        f"VAL_HGCRA_STATUTORY_MISSTATEMENT: Framing 7-day Response/Reply as statutory/HGCRA-mandated ({m.group(0)!r})."
                    )
                    flagged_7day = True
                    break
        sent_flagged_14 = False
        if not flagged_14day and _HGCRA_14DAY_RE.search(sent) and _HGCRA_EXT_CTX_RE.search(sent):
            clause_has_ref_14 = prev_has_ref_14
            for clause in _HGCRA_14DAY_CLAUSE_SPLIT_RE.split(sent):
                if (
                    _HGCRA_14DAY_RE.search(clause)
                    and _HGCRA_BOTH_CONSENT_RE.search(clause)
                    and not _HGCRA_BEYOND_14_RE.search(clause)
                    and not _HGCRA_NO_BOTH_RE.search(clause)
                    and not (clause_has_ref_14 and _HGCRA_ANAPHORIC_BEYOND_RE.search(clause))
                ):
                    errors.append(
                        "VAL_HGCRA_STATUTORY_MISSTATEMENT: Extending 28-day adjudication decision by up to 14 days "
                        "only requires the referring party's consent (HGCRA s.108(2)(d)); both parties' consent is only needed beyond 14 days."
                    )
                    flagged_14day = True
                    sent_flagged_14 = True
                    break
                if _HGCRA_14DAY_RE.search(clause) and _HGCRA_REF_CONSENT_RE.search(clause):
                    clause_has_ref_14 = True
        prev_has_ref_14 = bool(not sent_flagged_14 and _HGCRA_14DAY_RE.search(sent) and _HGCRA_REF_CONSENT_RE.search(sent))
    return errors


def _validate_faq_payload(payload: object, expected_count: int) -> list[str]:
    if not isinstance(payload, dict):
        return ["VAL_FAQ_FORMAT: Response must be a JSON object with an 'items' list."]
    items = payload.get("items")
    if not isinstance(items, list):
        return ["VAL_FAQ_FORMAT: Missing 'items' list in FAQ JSON response."]
    errs: list[str] = []
    if len(items) != expected_count:
        errs.append(f"VAL_FAQ_COUNT: Expected exactly {expected_count} FAQ items, got {len(items)}.")
    for idx, it in enumerate(items, start=1):
        if not isinstance(it, dict):
            errs.append(f"VAL_FAQ_ITEM: FAQ #{idx} must be a JSON object.")
            continue
        q = str(it.get("question") or "")
        a = str(it.get("answer") or "")
        qa = f"{q}\n{a}"
        leaked_ids = sorted(set(_LEAKED_COLUMN_ID_RE.findall(qa)))
        if leaked_ids:
            errs.append(f"VAL_FACTUAL_META_LEAKAGE: FAQ #{idx} leaks internal column ID(s): {leaked_ids}.")
        tmpl_hits = sorted(set(_TEMPLATE_LEAK_RE.findall(qa)))
        if tmpl_hits:
            errs.append(f"VAL_TEMPLATE_LEAK: FAQ #{idx} leaks unresolved template placeholder(s): {tmpl_hits}.")
        meta_hits = sorted({m.group(0) for m in _META_JARGON_RE.finditer(qa)})
        if meta_hits:
            errs.append(f"VAL_FACTUAL_META_LEAKAGE: FAQ #{idx} leaks internal meta-jargon: {meta_hits}.")
        for h_err in _check_hgcra_misstatements(qa):
            errs.append(f"FAQ #{idx}: {h_err}")
    return errs


def _call_faq_llm(system: str, prompt: str, *, preferred_model: str = "deepseek-reasoner") -> dict:
    """Call approved LLM routes (DeepSeek Reasoner primary, DeepSeek Chat, Anthropic, or STATELESS_LLM_PROXY_URL)."""
    pref = _assert_approved_model(preferred_model)
    sys_msg = system if "json" in f"{system}\n{prompt}".lower() else f"{system}\n\nReturn valid JSON only."
    ds_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    anth_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    proxy_base = os.getenv("STATELESS_LLM_PROXY_URL", "").strip().rstrip("/")
    proxy_url = (f"{proxy_base}/v1/chat/completions" if not proxy_base.endswith("/chat/completions") else proxy_base) if proxy_base else ""

    routes: list[tuple[str, str, str]] = []
    seen_routes: set[tuple[str, str]] = set()

    def _add_route(kind: str, model: str, url: str) -> None:
        m = _assert_approved_model(model)
        if (kind, m) not in seen_routes:
            seen_routes.add((kind, m))
            routes.append((kind, m, url))

    if pref.startswith("claude"):
        if anth_key:
            _add_route("anthropic", pref, "https://api.anthropic.com/v1/messages")
        if ds_key:
            _add_route("deepseek", "deepseek-reasoner", "https://api.deepseek.com/chat/completions")
            _add_route("deepseek", "deepseek-chat", "https://api.deepseek.com/chat/completions")
        if proxy_url:
            _add_route("proxy", pref, proxy_url)
            _add_route("proxy", "deepseek-reasoner", proxy_url)
            _add_route("proxy", "deepseek-chat", proxy_url)
    elif pref.startswith("deepseek"):
        if ds_key:
            _add_route("deepseek", pref, "https://api.deepseek.com/chat/completions")
            _add_route("deepseek", "deepseek-chat" if pref != "deepseek-chat" else "deepseek-reasoner", "https://api.deepseek.com/chat/completions")
        if anth_key:
            _add_route("anthropic", "claude-sonnet-5-6", "https://api.anthropic.com/v1/messages")
        if proxy_url:
            _add_route("proxy", pref, proxy_url)
            if pref != "deepseek-chat":
                _add_route("proxy", "deepseek-chat", proxy_url)
    else:
        if proxy_url:
            _add_route("proxy", pref, proxy_url)
        if ds_key:
            _add_route("deepseek", "deepseek-reasoner", "https://api.deepseek.com/chat/completions")
            _add_route("deepseek", "deepseek-chat", "https://api.deepseek.com/chat/completions")
        if anth_key:
            _add_route("anthropic", "claude-sonnet-5-6", "https://api.anthropic.com/v1/messages")

    if not routes:
        raise RuntimeError("No approved LLM key or STATELESS_LLM_PROXY_URL configured for FAQ node.")
    last_err = None
    for kind, model, url in routes:
        try:
            if kind == "anthropic":
                body = {"model": model, "max_tokens": 16384, "system": sys_msg, "messages": [{"role": "user", "content": prompt}]}
                hdrs = {"x-api-key": anth_key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"}
            else:
                body = {"model": model, "messages": [{"role": "system", "content": sys_msg}, {"role": "user", "content": prompt}]}
                if model != "deepseek-reasoner":
                    body["response_format"] = {"type": "json_object"}
                hdrs = {"Content-Type": "application/json"}
                tok = ds_key if kind == "deepseek" else os.getenv("STATELESS_LLM_PROXY_API_KEY", "").strip()
                if tok:
                    hdrs["Authorization"] = f"Bearer {tok}"
            req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=hdrs, method="POST")
            with urllib.request.urlopen(req, timeout=240) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            raw = (
                "".join(str(b.get("text") or "") for b in data.get("content", []) if isinstance(b, dict))
                if kind == "anthropic"
                else str(data["choices"][0]["message"]["content"] or "")
            ).strip()
            if raw.startswith("```"):
                raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
                raw = re.sub(r"\s*```$", "", raw)
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                m = re.search(r"\{[\s\S]*\}", raw)
                if not m:
                    raise
                return json.loads(m.group(0))
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"All approved FAQ LLM routes failed: {last_err}")


class ArticleSectionExtractorNode(Component):
    display_name = "FAQ 1/4 — Extract Article Sections"
    description = "Parses Parts 01-06 into exact heading + anchor slices for zero off-by-one FAQ grounding."
    icon = "list-tree"
    name = "ArticleSectionExtractorNode"
    inputs = [
        DataInput(name="upstream_data", display_name="Flow 04 State", required=False),
        MultilineInput(
            name="upstream_state_json",
            display_name="Optional Upstream State JSON (Remote Chaining)",
            value="",
            required=False,
        ),
    ]
    outputs = [Output(display_name="Sections Context", name="sections_out", method="extract_sections")]

    def extract_sections(self) -> Data:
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
        fields = state.get("fields") or {}
        sections = []
        for idx in range(1, 7):
            fid = f"L4-90{idx}"
            txt = str(fields.get(fid) or "")
            heads = [m.group(2).strip() for m in re.finditer(r"(?m)^(#{2,3})\s+(.+?)\s*$", txt)]
            sections.append({"part_n": idx, "field_id": fid, "headings": heads, "excerpt": txt[:2000]})
        state["faq_sections"] = sections
        return Data(data=state)


class SEOQuestionMinerNode(Component):
    display_name = "FAQ 2/4 — Mine 10 Deep SEO Questions"
    description = "Generates exactly 10 deep, non-overlapping, article-specific SEO/buyer questions mapped to exact Part IDs."
    icon = "search"
    name = "SEOQuestionMinerNode"
    inputs = [
        DataInput(name="upstream_data", display_name="Sections Context", required=True),
        IntInput(name="question_count", display_name="Exact Question Count", value=10),
    ]
    outputs = [Output(display_name="Mined Questions", name="questions_out", method="mine_questions")]

    def mine_questions(self) -> Data:
        state = dict(self.upstream_data.data if hasattr(self.upstream_data, "data") else (self.upstream_data or {}))
        sections = state.get("faq_sections") or []
        brief = state.get("brief") or {}
        cnt = int(self.question_count or 10)
        if bool(state.get("dry_run")):
            state["faq_plan"] = [
                {"index": i + 1, "question": f"How does aspect {i + 1} of {brief.get('main_keyword', 'this service')} work in practice?", "grounded_in": f"L4-90{(i % 6) + 1}", "seo_intent": f"deep-query-{i + 1}"}
                for i in range(cnt)
            ]
            return Data(data=state)
        prompt = (
            f"Design EXACTLY {cnt} deep, specific, non-overlapping SEO and buyer-objection FAQ questions "
            "drawn directly from the article sections below (NO generic filler questions). "
            "Focus strictly on the contract forms and statutes present in the brief; never ask about or mention excluded/unmentioned contract forms. "
            "Return STRICT JSON: {\"questions\": [{\"question\": ..., \"grounded_in\": \"L4-90X\", \"seo_intent\": ...}]}.\n\n"
            f"BRIEF: {json.dumps(brief, ensure_ascii=False)}\nSECTIONS: {json.dumps(sections, ensure_ascii=False)}"
        )
        payload = _call_faq_llm("You are a senior SEO strategist. Output valid JSON only.", prompt)
        state["faq_plan"] = (payload.get("questions") or [])[:cnt]
        return Data(data=state)


class DeepFAQAuthorNode(Component):
    display_name = "FAQ 3/4 — Write 10 Deep Grounded Answers"
    description = "Authors 10 substantive (50-110 word) SEO-rich answers strictly grounded in Parts 01-06 with zero contradictions."
    icon = "message-square-text"
    name = "DeepFAQAuthorNode"
    inputs = [DataInput(name="upstream_data", display_name="Mined Questions", required=True)]
    outputs = [Output(display_name="Authored FAQs", name="faqs_out", method="author_faqs")]

    def author_faqs(self) -> Data:
        state = dict(self.upstream_data.data if hasattr(self.upstream_data, "data") else (self.upstream_data or {}))
        plan = state.get("faq_plan") or []
        brief = state.get("brief") or {}
        fields = dict(state.get("fields") or {})
        if bool(state.get("dry_run")):
            items = [
                {
                    "question": q["question"],
                    "answer": (
                        f"This detailed explanation covers {q['question']} strictly from the published scope for "
                        f"{brief.get('main_keyword', 'the service')}. {brief.get('engagement_flow_rule', '')} "
                        "Every step, boundary, and deliverable aligns directly with the corresponding section above so readers receive clear, accurate, non-contradictory guidance before requesting a quote."
                    ),
                    "grounded_in": q.get("grounded_in", "L4-901"),
                    "seo_intent": q.get("seo_intent", ""),
                }
                for q in plan
            ]
            fields["L4-907"] = {"summary": f"{len(items)} deep article-specific SEO FAQs.", "items": items}
            state["fields"] = fields
            return Data(data=state)
        parts_text = {f"L4-90{i}": str(fields.get(f"L4-90{i}") or "") for i in range(1, 7)}
        expected_count = int(state.get("faq_expected_count") or len(plan) or 10)
        brief_blob = json.dumps(brief, ensure_ascii=False)
        lf_overlay = _fetch_langfuse_prompt("L4-907", ttl_s=300)
        state.setdefault("prompt_sources", {})["L4-907"] = "langfuse" if lf_overlay else "local_node"

        base_system = "You write accurate, deep SEO FAQs strictly grounded in the article. JSON only."
        extra_rules = [
            "NO INTERNAL IDS OR JARGON: Never emit internal column IDs (L1-xxx..L7-xxx), unresolved {{row.*}} placeholders, or 'SEO FAQs' meta-jargon in any question or answer.",
        ]
        if _HGCRA_DOMAIN_RE.search(brief_blob):
            extra_rules.append(
                "HGCRA 1996 ACCURACY: A 7-day Response/Reply is NOT statutory (set by adjudicator directions; only Referral Notice has a 7-day statutory period). "
                "Extending the 28-day decision by up to 14 days requires ONLY the referring party's consent (HGCRA s.108(2)(d)); both parties' consent is only needed beyond 14 days."
            )
        base_prompt = (
            f"Write substantive, authoritative 3-5 sentence answers (55-120 words each) for EVERY question in FAQ_PLAN (EXACTLY {expected_count} items). "
            "Stay 100% consistent with the brief and ENGAGEMENT_FLOW_RULE (never invent prices, hourly rates, clients, or laws not in the brief). "
            "Set `grounded_in` to the exact `L4-901`..`L4-906` ID where the answer lives. "
            "Use proper acronym casing (UK, JCT, HGCRA). Return STRICT JSON: {\"summary\": ..., \"items\": [{\"question\": ..., \"answer\": ..., \"grounded_in\": \"L4-90X\", \"seo_intent\": ...}]}.\n"
            + "\n".join(extra_rules)
            + f"\n\nBRIEF: {brief_blob}\nFAQ_PLAN: {json.dumps(plan, ensure_ascii=False)}\nPARTS: {json.dumps(parts_text, ensure_ascii=False)}"
        )
        already_present = bool(
            lf_overlay
            and (
                lf_overlay in base_prompt
                or lf_overlay in base_system
                or lf_overlay in str(state.get("system_instruction") or "")
                or lf_overlay in str(state.get("dynamic_prompt") or "")
            )
        )
        if lf_overlay and not already_present:
            base_prompt = f"{base_prompt}\n\nLANGFUSE PRODUCTION OVERLAY:\n{lf_overlay}"

        max_attempts = 3
        cur_prompt = base_prompt
        res: dict = {}
        for attempt in range(max_attempts):
            res = _call_faq_llm(base_system, cur_prompt, preferred_model="deepseek-reasoner")
            faq_errs = _validate_faq_payload(res, expected_count)
            if not faq_errs or attempt >= max_attempts - 1:
                break
            cur_prompt = (
                f"{base_prompt}\n\nSELF-HEAL FIX REQUIRED (fix ALL items and return complete JSON with EXACTLY {expected_count} items):\n- "
                + "\n- ".join(faq_errs)
            )
        fields["L4-907"] = res
        state["fields"] = fields
        return Data(data=state)


class FAQAnchorGrounderNode(Component):
    display_name = "FAQ 4/4 — Ground Anchors Deterministically"
    description = "Fixes any off-by-one grounded_in labels and binds clickable #section-anchor links."
    icon = "anchor"
    name = "FAQAnchorGrounderNode"
    inputs = [DataInput(name="upstream_data", display_name="Authored FAQs", required=True)]
    outputs = [Output(display_name="Grounded FAQ State", name="grounded_out", method="ground_faqs")]

    _KNOWN_ACRONYMS = {
        "uk": "UK", "usa": "USA", "eu": "EU", "uae": "UAE",
        "jct": "JCT", "nec": "NEC", "nec3": "NEC3", "nec4": "NEC4", "hgcra": "HGCRA",
        "seo": "SEO", "geo": "GEO", "b2b": "B2B", "b2c": "B2C", "saas": "SaaS",
        "api": "API", "ssr": "SSR", "json-ld": "JSON-LD", "html": "HTML", "css": "CSS",
        "faq": "FAQ", "roi": "ROI", "sla": "SLA", "cta": "CTA", "gbp": "GBP",
        "vat": "VAT", "gdpr": "GDPR", "hipaa": "HIPAA", "iam": "IAM", "sql": "SQL",
        "crm": "CRM", "erp": "ERP", "pdf": "PDF", "rics": "RICS", "riba": "RIBA",
        "tcc": "TCC", "ai": "AI",
    }
    _ACRONYM_SKIP_RE = re.compile(r"(```[\s\S]*?```|`[^`]*`|\]\([^)]*\)|https?://\S+|<[^>]+>)")
    _ACRONYM_TOKEN_RE = re.compile(
        r"(?<![A-Za-z0-9/.\-_])("
        + "|".join(re.escape(k) for k in sorted(_KNOWN_ACRONYMS, key=len, reverse=True))
        + r")(?![A-Za-z0-9\-_])",
        re.IGNORECASE,
    )
    _STOPWORDS = frozenset({
        "the", "and", "for", "that", "with", "this", "from", "are", "was", "were", "will", "would",
        "could", "should", "have", "has", "had", "not", "but", "what", "when", "where", "which",
        "who", "how", "why", "can", "does", "did", "you", "your", "our", "they", "their", "them",
        "into", "over", "under", "about", "after", "before", "between", "during", "without", "within",
        "more", "most", "some", "any", "each", "only", "also", "than", "then", "there", "here", "such",
        "been", "being", "may", "might", "must", "shall", "its", "it", "is", "in", "on", "of", "to",
        "at", "by", "as", "an", "or", "if", "so", "no", "yes", "do", "we", "he", "she", "be", "up",
    })
    _HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
    _PART_META = (
        ("L4-901", 1, "Overview"),
        ("L4-902", 2, "Core Scope"),
        ("L4-903", 3, "Process & Engagement"),
        ("L4-904", 4, "Methodology & Pricing Criteria"),
        ("L4-905", 5, "Pitfalls & Boundaries"),
        ("L4-906", 6, "Next Steps"),
    )
    _TRAILING_GROUNDED_RE = re.compile(
        r"(?:(?:^|(?<=[.!?\n]))\s*(?:\*|\(|\[)?\s*Grounded\s+in\s+(?:\[[^\]]+\]\([^)]*\)[^\n]*|(?:Part\s*0?[1-6]|L4-90[1-6])(?!\s+of\b)[^\n]*)"
        r"|\s+(?:\*|\(|\[)\s*Grounded\s+in\s+(?:\[[^\]]+\]\([^)]*\)[^\n]*|(?:Part\s*0?[1-6]|L4-90[1-6])[^\n]*))\s*$",
        re.IGNORECASE,
    )

    def _norm_acronyms(self, text: str) -> str:
        s = str(text or "")
        if not s:
            return s
        chunks = self._ACRONYM_SKIP_RE.split(s)
        for idx in range(0, len(chunks), 2):
            chunks[idx] = self._ACRONYM_TOKEN_RE.sub(
                lambda m: self._KNOWN_ACRONYMS[m.group(1).lower()] if m.group(1) == m.group(1).lower() else m.group(1),
                chunks[idx],
            )
        return "".join(chunks)

    def _tokens(self, text: str) -> list[str]:
        clean = re.sub(r"[*_`#\[\]()]", " ", str(text or "")).lower()
        return [t for t in re.findall(r"[a-z0-9]+", clean) if t not in self._STOPWORDS and (len(t) >= 3 or t.isdigit())]

    def _strip_trailing_grounded(self, text: str) -> str:
        return self._TRAILING_GROUNDED_RE.sub("", str(text or "")).strip()

    def _build_parts_and_slices(self, fields: dict) -> tuple[list[dict], list[dict]]:
        seen: dict[str, int] = {}

        def _make_slug(text: str) -> str:
            plain = re.sub(r"[*_`]", "", str(text or "")).lower()
            plain = re.sub(r"[^\w\s\-]", "", plain)
            base = re.sub(r"\s+", "-", plain.strip()) or "section"
            n = seen.get(base, 0)
            seen[base] = n + 1
            return base if n == 0 else f"{base}-{n}"

        hero = fields.get("L3-904") if isinstance(fields.get("L3-904"), dict) else {}
        seo_title = self._norm_acronyms(str(fields.get("L4-301") or hero.get("headline") or "Service Guide").strip())
        h1 = self._norm_acronyms(str(hero.get("headline") or seo_title).strip())
        _make_slug(h1)
        _make_slug("Table of Contents")

        parts: list[dict] = []
        slices: list[dict] = []
        for fid, n, default_role in self._PART_META:
            raw = str(fields.get(fid) or "").strip()
            if not raw:
                continue
            lines = raw.replace("\r\n", "\n").split("\n")
            title = default_role
            if lines and (hm0 := self._HEADING_RE.match(lines[0].strip())):
                title = re.sub(r"^part\s*0?\d+\s*[:\u2013\u2014\-]\s*", "", hm0.group(2), flags=re.I).strip()
                lines = lines[1:]
            norm_title = self._norm_acronyms(f"Part {n:02d}: {title}")
            body = self._norm_acronyms("\n".join(lines).strip())
            full_md = f"## {norm_title}\n\n{body}\n"
            md_lines = full_md.replace("\r\n", "\n").split("\n")
            headings: list[tuple[int, str, str]] = []
            h_idxs: list[int] = []
            in_fence = False
            for idx_ln, ln in enumerate(md_lines):
                if ln.strip().startswith("```"):
                    in_fence = not in_fence
                    continue
                if not in_fence and not ln.lstrip().startswith(">") and (hm := self._HEADING_RE.match(ln.strip())):
                    ht = hm.group(2).strip()
                    headings.append((len(hm.group(1)), ht, _make_slug(ht)))
                    h_idxs.append(idx_ln)
            parts.append({"n": n, "field_id": fid, "title": norm_title, "body_md": full_md, "headings": headings})
            for k, (lvl, htext, hid) in enumerate(headings):
                start = h_idxs[k]
                end = h_idxs[k + 1] if k + 1 < len(h_idxs) else len(md_lines)
                slices.append({
                    "part_n": n,
                    "field_id": fid,
                    "level": lvl,
                    "is_wrapper": k == 0,
                    "heading": htext,
                    "anchor_id": hid,
                    "text": "\n".join(md_lines[start:end]),
                })
        return parts, slices

    def ground_faqs(self) -> Data:
        state = dict(self.upstream_data.data if hasattr(self.upstream_data, "data") else (self.upstream_data or {}))
        fields = dict(state.get("fields") or {})
        raw_faq = fields.get("L4-907") or {}
        raw_items = list(raw_faq.get("items") or []) if isinstance(raw_faq, dict) else []
        parts, slices = self._build_parts_and_slices(fields)

        if not raw_items or not parts:
            cleaned = []
            for raw_it in raw_items:
                if not isinstance(raw_it, dict):
                    continue
                it = dict(raw_it)
                it["question"] = self._norm_acronyms(str(it.get("question") or "").strip())
                it["answer"] = self._strip_trailing_grounded(self._norm_acronyms(str(it.get("answer") or "").strip()))
                cleaned.append(it)
            state["faq_items_count"] = len(cleaned)
            fields["L4-907"] = {"summary": self._norm_acronyms(str(raw_faq.get("summary", "")) if isinstance(raw_faq, dict) else ""), "items": cleaned}
            state["fields"] = fields
            return Data(data=state)

        by_part: dict[int, list[dict]] = {}
        part_toks: dict[int, list[str]] = {}
        part_head_toks: dict[int, set[str]] = {}
        for p in parts:
            pn = int(p["n"])
            by_part[pn] = [sl for sl in slices if sl["part_n"] == pn]
            part_toks[pn] = self._tokens(p["body_md"])
            part_head_toks[pn] = set(self._tokens(" ".join(ht for _l, ht, _h in p["headings"])))

        all_toks = {t for ts in part_toks.values() for t in ts}
        doc_n = max(1, len(parts))
        idf = {t: 1.0 + max(0.0, (doc_n - sum(1 for ts in part_toks.values() if t in ts)) / doc_n) * 2.0 for t in all_toks}
        part_by_n = {int(p["n"]): p for p in parts}

        items: list[dict] = []
        for raw_it in raw_items:
            if not isinstance(raw_it, dict):
                continue
            it = dict(raw_it)
            q_txt = self._norm_acronyms(str(it.get("question") or "").strip())
            a_txt = self._strip_trailing_grounded(self._norm_acronyms(str(it.get("answer") or "").strip()))
            it["question"] = q_txt
            it["answer"] = a_txt
            q_list = self._tokens(q_txt)
            a_list = self._tokens(a_txt)
            q_set, a_set = set(q_list), set(a_list)
            q_bg = {(q_list[i], q_list[i + 1]) for i in range(len(q_list) - 1)}

            m_claim = re.search(r"(?:L4-90|part\s*0?)([1-6])", str(it.get("grounded_in") or ""), re.I)
            claimed_n = int(m_claim.group(1)) if m_claim else 0

            scores: dict[int, float] = {}
            for pn, ts in part_toks.items():
                t_set = set(ts)
                p_bg = {(ts[i], ts[i + 1]) for i in range(len(ts) - 1)}
                scores[pn] = (
                    sum(idf.get(t, 1.0) * (1.8 if t in q_set else 0.7) for t in (q_set | a_set) & t_set)
                    + len(q_bg & p_bg) * 2.5
                    + len(q_set & part_head_toks[pn]) * 3.0
                )
            best_n = max(scores, key=lambda pn: scores[pn])
            chosen_n = best_n
            if claimed_n in scores and best_n != claimed_n:
                if scores[best_n] < max(scores[claimed_n] * 1.12, scores[claimed_n] + 0.4):
                    chosen_n = claimed_n

            p_match = part_by_n[chosen_n]
            sub_slices = by_part.get(chosen_n) or []
            best_sl = sub_slices[0] if sub_slices else None
            best_sc = -1.0
            for sl in sub_slices:
                st = self._tokens(sl["text"])
                s_set = set(st)
                s_bg = {(st[i], st[i + 1]) for i in range(len(st) - 1)}
                sh_set = set(self._tokens(sl["heading"]))
                bonus = 0.0 if (sl["is_wrapper"] and len(sub_slices) > 1) else 0.3
                sc = (
                    sum(idf.get(t, 1.0) * (1.8 if t in q_set else 0.7) for t in (q_set | a_set) & s_set)
                    + len(q_bg & s_bg) * 2.5
                    + len(q_set & sh_set) * 3.5
                    + bonus
                )
                if sc > best_sc:
                    best_sc = sc
                    best_sl = sl

            it["grounded_in"] = str(p_match["field_id"])
            it["grounded_label"] = f"Part {chosen_n:02d}"
            it["grounded_heading"] = str(best_sl["heading"]) if best_sl else str(p_match.get("title") or "")
            it["grounded_href"] = f"#{best_sl['anchor_id']}" if best_sl else ""
            it["original_grounded_in"] = str(raw_it.get("grounded_in") or "")
            it["regounded"] = bool(claimed_n and claimed_n != chosen_n)
            items.append(it)

        state["faq_items_count"] = len(items)
        fields["L4-907"] = {"summary": self._norm_acronyms(str(raw_faq.get("summary", ""))), "items": items}
        state["fields"] = fields
        return Data(data=state)
