import base64
import json
import os
import re
import sys
import time
import types
import urllib.parse
import urllib.request
import uuid
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, MultilineInput, Output, StrInput
from langflow.schema import Data

_PART_ORDER = ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906")
_PROCESS_LEAK_RE = re.compile(
    r"(?mi)^#{1,4}\s+(?:self[-\s]*verification\s+checklist|verification\s+checklist|"
    r"editorial\s+(?:checklist|notes)|quality\s+(?:checklist|audit\s+notes)|"
    r"audit\s+checklist|prompt\s+compliance|internal\s+qa)\b"
)
_TRANSITION_SENT_RE = re.compile(r"(?i)\b(?:the\s+next\s+section|in\s+the\s+next\s+section|the\s+following\s+section)\b")
_CURRENCY_OR_RATE_RE = re.compile(r"(?:[£$€]\s*\d[\d,]*(?:\.\d+)?|\b(?:per\s+hour|/hr|/hour|hourly\s+rate\s+of)\b)", re.I)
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


class ColumnLLMNode(Component):
    display_name = "Editable Column Node"
    description = (
        "Executes one column from the 60/236-column registry using editable system instruction, "
        "dynamic prompt, approved LLM routing, and automatic hygiene checks."
    )
    icon = "cpu"
    name = "ColumnLLMNode"

    inputs = [
        DataInput(name="upstream_data", display_name="Upstream Flow State", required=False),
        MultilineInput(
            name="upstream_state_json",
            display_name="Optional Upstream State JSON (Remote Chaining)",
            value="",
            required=False,
        ),
        StrInput(name="field_id", display_name="Column Field ID", value=""),
        StrInput(name="field_name", display_name="Column Name", value=""),
        StrInput(name="output_type", display_name="Output Type (text/markdown/json)", value="json"),
        StrInput(name="model_name", display_name="Approved Primary Model", value="deepseek-chat"),
        StrInput(name="fallback_model", display_name="Approved Fallback Model", value="deepseek-reasoner"),
        MultilineInput(name="system_instruction", display_name="System Instruction", value=""),
        MultilineInput(name="dynamic_prompt", display_name="Dynamic Prompt Template", value=""),
        BoolInput(name="is_deterministic", display_name="Deterministic Tool Node (0 LLM)", value=False),
    ]

    outputs = [Output(display_name="Updated Flow State", name="state_out", method="run_column")]

    def _assert_approved(self, model_id: str) -> str:
        banned = {"gemini-3.1-pro-preview", "gemini-3-flash-preview", "gemini-2.5-flash", "claude-haiku-5-5"}
        ml = str(model_id or "").strip().lower()
        if not ml or ml in banned or "legalai" in ml or "sft" in ml:
            raise ValueError(f"Unapproved model blocked: {model_id!r}")
        return str(model_id).strip()

    def _extract_json(self, raw: str):
        s = raw.strip()
        if s.startswith("```"):
            s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.I)
            s = re.sub(r"\s*```$", "", s)
        try:
            return json.loads(s)
        except json.JSONDecodeError:
            m = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", s)
            if not m:
                raise
            return json.loads(m.group(1))

    def _log_langfuse_generation(self, trace_name: str, model_id: str, latency_ms: float, status: str) -> None:
        host = (os.getenv("LANGFUSE_HOST") or os.getenv("SEO_LANGFUSE_HOST") or "").strip().rstrip("/")
        pk = (os.getenv("LANGFUSE_PUBLIC_KEY") or os.getenv("SEO_LANGFUSE_PUBLIC_KEY") or "").strip()
        sk = (os.getenv("LANGFUSE_SECRET_KEY") or os.getenv("SEO_LANGFUSE_SECRET_KEY") or "").strip()
        if not (host and pk and sk):
            return
        try:
            auth = base64.b64encode(f"{pk}:{sk}".encode("utf-8")).decode("ascii")
            body = {
                "batch": [
                    {
                        "id": f"evt-{uuid.uuid4()}",
                        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "type": "generation-create",
                        "body": {
                            "id": f"gen-{uuid.uuid4()}",
                            "name": trace_name,
                            "model": model_id,
                            "metadata": {
                                "field_id": str(self.field_id or ""),
                                "status": status,
                                "latency_ms": round(latency_ms, 2),
                            },
                        },
                    }
                ]
            }
            req = urllib.request.Request(
                f"{host}/api/public/ingestion",
                data=json.dumps(body).encode("utf-8"),
                headers={"Authorization": f"Basic {auth}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5):
                pass
        except Exception:
            pass

    def _call_llm(self, system_txt: str, prompt_txt: str, expect_json: bool) -> tuple[object, str]:
        candidates = [self._assert_approved(self.model_name), self._assert_approved(self.fallback_model)]
        for extra in ("claude-sonnet-5-6", "deepseek-reasoner"):
            if extra not in candidates:
                candidates.append(extra)
        last_err = None
        cur_prompt = prompt_txt
        trace_name = f"langflow.{str(self.field_id or '').strip() or 'column'}"
        for idx, m in enumerate(candidates):
            sys_msg = system_txt
            if expect_json and "json" not in f"{system_txt}\n{cur_prompt}".lower():
                sys_msg = f"{system_txt}\n\nReturn valid JSON only."
            anth_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
            ds_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
            proxy_base = os.getenv("STATELESS_LLM_PROXY_URL", "").strip().rstrip("/")
            is_anthropic = False
            if m.lower().startswith("claude") and anth_key:
                is_anthropic = True
                url = "https://api.anthropic.com/v1/messages"
                body = {"model": m, "max_tokens": 32768, "system": sys_msg, "messages": [{"role": "user", "content": cur_prompt}]}
                hdrs = {"x-api-key": anth_key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"}
            elif m.lower().startswith("deepseek") and ds_key:
                url = "https://api.deepseek.com/chat/completions"
                body = {"model": m, "messages": [{"role": "system", "content": sys_msg}, {"role": "user", "content": cur_prompt}]}
                if expect_json and m != "deepseek-reasoner":
                    body["response_format"] = {"type": "json_object"}
                hdrs = {"Authorization": f"Bearer {ds_key}", "Content-Type": "application/json"}
            elif proxy_base:
                url = f"{proxy_base}/v1/chat/completions" if not proxy_base.endswith("/chat/completions") else proxy_base
                body = {"model": m, "messages": [{"role": "system", "content": sys_msg}, {"role": "user", "content": cur_prompt}]}
                if expect_json:
                    body["response_format"] = {"type": "json_object"}
                hdrs = {"Content-Type": "application/json"}
                proxy_key = os.getenv("STATELESS_LLM_PROXY_API_KEY", "").strip()
                if proxy_key:
                    hdrs["Authorization"] = f"Bearer {proxy_key}"
            else:
                continue
            t0 = time.perf_counter()
            try:
                req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=hdrs, method="POST")
                with urllib.request.urlopen(req, timeout=240) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                txt = (
                    "".join(str(b.get("text") or "") for b in payload.get("content", []) if isinstance(b, dict))
                    if is_anthropic
                    else str(payload["choices"][0]["message"]["content"] or "")
                )
                parsed = self._extract_json(txt) if expect_json else txt.strip()
                self._log_langfuse_generation(trace_name, m, (time.perf_counter() - t0) * 1000.0, "ok")
                return parsed, m
            except Exception as exc:
                last_err = exc
                self._log_langfuse_generation(trace_name, m, (time.perf_counter() - t0) * 1000.0, f"retry_{idx}")
                if expect_json and isinstance(exc, (json.JSONDecodeError, ValueError)):
                    cur_prompt = f"{prompt_txt}\n\nFix invalid/truncated JSON ({exc}). Return ONE complete valid JSON object."
        raise RuntimeError(f"ColumnLLMNode {self.field_id} failed on all approved routes: {last_err}")

    def _deterministic_value(self, state: dict) -> object:
        fid = str(self.field_id or "")
        brief = state.get("brief") or {}
        fields = state.get("fields") or {}
        if fid == "L1-902":
            return {"status": "OK", "suppress_reactive_rewrites": False, "note": "No active core update window flagged."}
        if fid == "L4-909":
            text = "\n\n".join(str(fields.get(k) or "") for k in ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"))
            sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+", text) if x.strip()]
            return {"status": "OK", "sentence_count": len(sents), "word_count": len(text.split())}
        if fid == "L6-515":
            present = [k for k in sorted(fields) if k.startswith("L5-")]
            return {"status": "OK", "queued_media_fields": present, "count": len(present)}
        if fid == "L6-901":
            return {"status": "OK", "ssr_token_parity_target": 0.99}
        if fid == "L6-902":
            return {"status": "OK", "telemetry_status": "PRE_PUBLISH_NO_FIELD_RUM"}
        if fid == "L6-903":
            return {"status": "OK", "telemetry_status": "PRE_PUBLISH_AWAITING_STORE_EVENTS"}
        return {"status": "OK", "field_id": fid, "keyword": brief.get("main_keyword", "")}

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

    def _resolve_templates(self, template_str: str, fields: dict, brief: dict) -> str:
        s = str(template_str or "")
        if "{{" not in s:
            return s

        def _fmt(val: object) -> str:
            if val is None:
                return ""
            return val if isinstance(val, str) else json.dumps(val, ensure_ascii=False)

        topics_outcome = (
            fields.get("L1-904")
            if fields.get("L1-904") not in (None, "")
            else (
                {"topics": brief.get("topics", []), "desired_outcome": brief.get("desired_outcome", "")}
                if (brief.get("topics") or brief.get("desired_outcome"))
                else ""
            )
        )
        brief_map = {
            "analysis_date": brief.get("analysis_date", ""),
            "content_type_profile": brief.get("content_type_profile") or fields.get("L1-901", ""),
            "excel_base_brief": fields.get("L1-000") if fields.get("L1-000") not in (None, "") else brief,
            "keyword": brief.get("main_keyword") or fields.get("L1-001", ""),
            "location": brief.get("target_market") or fields.get("L1-002", ""),
            "overall_site_description": brief.get("overall_site_description") or fields.get("L1-903", ""),
            "page_topics_and_outcome": topics_outcome,
            "brand_name": brief.get("brand_name", ""),
            "site_base_url": brief.get("site_base_url", ""),
            "webpage_kind": brief.get("webpage_kind", ""),
            "desired_outcome": brief.get("desired_outcome", ""),
            "source_text": brief.get("source_text", ""),
            "engagement_flow_rule": brief.get("engagement_flow_rule", ""),
        }
        row_fallbacks = {
            "L1-000": brief,
            "L1-001": brief.get("main_keyword", ""),
            "L1-002": brief.get("target_market", ""),
            "L1-007": brief.get("site_base_url", ""),
            "L1-901": brief.get("content_type_profile", ""),
            "L1-903": brief.get("overall_site_description", ""),
            "L1-904": topics_outcome,
        }

        def _repl_row(m: re.Match[str]) -> str:
            ref_id = m.group(1).strip()
            subkey = (m.group(2) or "").strip()
            val = fields.get(ref_id)
            if val in (None, ""):
                val = row_fallbacks.get(ref_id)
            if val not in (None, ""):
                if subkey and isinstance(val, dict) and subkey in val:
                    return _fmt(val[subkey])
                return _fmt(val)
            if subkey and subkey in brief_map:
                return _fmt(brief_map[subkey])
            return ""

        s = re.sub(r"\{\{\s*row\.([A-Za-z0-9_-]+)(?:\.([A-Za-z0-9_.-]+))?\s*\}\}", _repl_row, s)

        def _repl_bare(m: re.Match[str]) -> str:
            key = m.group(1).strip()
            if key in brief_map:
                return _fmt(brief_map[key])
            if key in fields:
                return _fmt(fields[key])
            if isinstance(brief, dict) and key in brief:
                return _fmt(brief[key])
            return ""

        return re.sub(r"\{\{\s*([A-Za-z0-9_.-]+)\s*\}\}", _repl_bare, s)

    def _extract_headings(self, md: str) -> list[tuple[int, str]]:
        out: list[tuple[int, str]] = []
        in_fence = False
        for ln in md.splitlines():
            if ln.strip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            m = re.match(r"^(#{2,3})\s+(.+?)\s*$", ln.strip())
            if m:
                out.append((len(m.group(1)), m.group(2).strip()))
        return out

    def _norm_heading(self, text: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()

    def _extract_transition_sentences(self, block: str) -> list[str]:
        found: list[str] = []
        for raw_s in re.split(r"(?<=[.!?])\s+|\n{2,}", block):
            ns = re.sub(r"\s+", " ", raw_s).strip().lower()
            if len(ns) >= 40 and _TRANSITION_SENT_RE.search(ns):
                found.append(ns)
        return found

    def _check_hgcra_misstatements(self, prose: str) -> list[str]:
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

    def _extract_strings(self, obj: object, *, exclude_keys: tuple[str, ...] = ()) -> list[str]:
        if isinstance(obj, str):
            return [obj] if obj.strip() else []
        if isinstance(obj, dict):
            out: list[str] = []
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

    def _find_repeated_8grams(self, prose: str) -> list[tuple[str, int]]:
        tokens = re.findall(r"[a-z0-9]+", str(prose or "").lower())
        positions: dict[tuple[str, ...], list[int]] = {}
        for idx in range(len(tokens) - 7):
            gram = tuple(tokens[idx : idx + 8])
            pos_list = positions.setdefault(gram, [])
            if not pos_list or idx - pos_list[-1] >= 8:
                pos_list.append(idx)
        repeated = [(gram, pos_list) for gram, pos_list in positions.items() if len(pos_list) >= 4]
        if not repeated:
            return []
        repeated.sort(key=lambda item: (-len(item[1]), item[1][0]))
        selected: list[tuple[str, int]] = []
        used_anchors: list[list[int]] = []
        for gram, pos_list in repeated:
            if any(
                len(pos_list) == len(prev) and all(abs(a - b) < 8 for a, b in zip(pos_list, prev))
                for prev in used_anchors
            ):
                continue
            selected.append((" ".join(gram), len(pos_list)))
            used_anchors.append(pos_list)
            if len(selected) >= 3:
                break
        return selected

    def _check_boilerplate_repetition(self, prose: str) -> list[str]:
        repeated = self._find_repeated_8grams(prose)
        if not repeated:
            return []
        return [
            f"VAL_BOILERPLATE_REPETITION: Your previous draft repeated the phrase {phrase!r} {cnt} times (>= 4). "
            "Rephrase or vary wording so no 8-word sequence appears more than 3 times in this field."
            for phrase, cnt in repeated
        ]

    def _check_l4_hygiene(self, part_id: str, text: str, prior_parts: dict, brief_text: str) -> list[str]:
        if part_id not in _PART_ORDER or not str(text or "").strip():
            return []
        errors: list[str] = []
        m_leak = _PROCESS_LEAK_RE.search(text)
        if m_leak:
            errors.append(f"VAL_L4_PROCESS_LEAKAGE: Remove meta-process heading {m_leak.group(0).strip()!r}.")
        if part_id != "L4-901" and not text.lstrip().startswith("##"):
            errors.append(f"VAL_L4_ORPHAN_OPENING: Begin {part_id} immediately with a '##' heading.")

        heads = self._extract_headings(text)
        for i in range(len(heads)):
            na = self._norm_heading(heads[i][1])
            if not na:
                continue
            for j in range(i + 1, len(heads)):
                nb = self._norm_heading(heads[j][1])
                if not nb:
                    continue
                if na == nb or (min(len(na), len(nb)) >= 12 and (nb.startswith(na + " ") or na.startswith(nb + " "))):
                    errors.append(
                        f"VAL_L4_INTRA_PART_HEADING_DUPLICATION: Duplicate/prefix-colliding headings "
                        f"({heads[i][1]!r} vs {heads[j][1]!r})."
                    )
                    break

        cur_trans = self._extract_transition_sentences(text)
        if cur_trans and len(cur_trans) > len(set(cur_trans)):
            errors.append(f"VAL_L4_TRANSITION_DUPLICATION: Repeated transitional sentence within {part_id}.")
        idx = _PART_ORDER.index(part_id)
        prior_trans: set[str] = set()
        for pfid in _PART_ORDER[:idx]:
            ptxt = str(prior_parts.get(pfid) or "")
            if ptxt.strip():
                prior_trans.update(self._extract_transition_sentences(ptxt))
        if any(s in prior_trans for s in cur_trans):
            errors.append(f"VAL_L4_TRANSITION_DUPLICATION: Transitional sentence echoed from earlier part in {part_id}.")

        if idx > 0:
            prev_fid = _PART_ORDER[idx - 1]
            prev_txt = str(prior_parts.get(prev_fid) or "")
            if prev_txt.strip():
                prev_norm = re.sub(r"\s+", " ", prev_txt).strip().lower()
                cur_norm = re.sub(r"\s+", " ", text).strip().lower()
                if len(prev_norm) >= 240 and prev_norm[:240] in cur_norm:
                    errors.append(f"VAL_L4_PRIOR_PART_DUPLICATION: Copied opening text from {prev_fid}.")
                prev_h3 = {self._norm_heading(h) for lvl, h in self._extract_headings(prev_txt) if lvl == 3}
                cur_h3 = {self._norm_heading(h) for lvl, h in heads if lvl == 3}
                dup_h3 = sorted((prev_h3 & cur_h3) - {""})
                if len(dup_h3) >= 2:
                    errors.append(f"VAL_L4_PRIOR_PART_DUPLICATION: Repeated H3 headings from {prev_fid}: {dup_h3[:4]}.")

        if part_id == "L4-904" and not re.search(r"[£$€]\s*\d", brief_text):
            if _CURRENCY_OR_RATE_RE.search(text):
                errors.append(
                    "VAL_L4_INVENTED_CURRENCY_OR_RATE: Brief omits prices/rates; remove all invented currency "
                    "amounts (£/$/€) and hourly rates from L4-904."
                )

        prose = re.sub(r"<!--.*?-->", " ", text, flags=re.DOTALL)
        tmpl_hits = sorted(set(_TEMPLATE_LEAK_RE.findall(prose)))
        if tmpl_hits:
            errors.append(f"VAL_TEMPLATE_LEAK: Unresolved template placeholder(s) in prose: {tmpl_hits}.")
        leaked_ids = sorted(set(_LEAKED_COLUMN_ID_RE.findall(prose)))
        if leaked_ids:
            errors.append(f"VAL_FACTUAL_META_LEAKAGE: Leaked internal column ID(s) in prose: {leaked_ids}.")
        meta_hits = sorted({m.group(0) for m in _META_JARGON_RE.finditer(prose)})
        if meta_hits:
            errors.append(f"VAL_FACTUAL_META_LEAKAGE: Leaked internal pipeline meta-jargon: {meta_hits}.")
        errors.extend(self._check_hgcra_misstatements(prose))
        errors.extend(self._check_boilerplate_repetition(prose))
        return errors

    def _clean_single_line_meta(self, raw: str) -> str:
        lines = [re.sub(r"\s+", " ", ln).strip() for ln in str(raw or "").splitlines() if ln.strip()]
        label_re = re.compile(r"^(?:seo\s+title|meta\s+title|title|meta\s+description|seo\s+description|description)\s*:\s*", re.I)
        chosen = ""
        for ln in lines:
            cand = ln.strip('"\'*#`-• ')
            if label_re.match(cand):
                cand = label_re.sub("", cand).strip().strip('"\'*#` ')
                if cand:
                    chosen = cand
                    break
                continue
            if cand.endswith(":") and len(lines) > 1 and any(c for c in lines[1:]):
                continue
            if cand:
                chosen = cand
                break
        if not chosen and lines:
            chosen = label_re.sub("", lines[0].strip('"\'*#`-• ')).strip().strip('"\'*#` ')
        return re.sub(r"\s+", " ", chosen).strip()

    def _shorten_at_boundary(self, text: str, max_len: int, *, min_len: int = 0, add_period: bool = False) -> str:
        s = re.sub(r"\s+", " ", str(text or "")).strip()
        if len(s) <= max_len:
            return s
        for sep in (" | ", " — ", " - ", ": "):
            if sep in s:
                head = s.split(sep, 1)[0].strip()
                if min_len <= len(head) <= max_len:
                    return head
        if add_period:
            last_dot = s.rfind(". ", 0, max_len)
            if last_dot >= max(min_len - 1, 40):
                return s[: last_dot + 1].strip()
        cut = s[: (max_len - 1 if add_period else max_len)]
        if len(s) > len(cut) and s[len(cut)] != " ":
            if " " in cut:
                cut = cut.rsplit(" ", 1)[0]
        cut = cut.rstrip(",;:-—– ")
        if add_period and cut and cut[-1] not in ".!?":
            cut = f"{cut}."
        return cut

    def run_column(self) -> Data:
        state = self._resolve_state()
        fields = dict(state.get("fields") or {})
        meta = dict(state.get("model_used") or {})
        fid = str(self.field_id or "").strip()
        if bool(self.is_deterministic):
            fields[fid] = self._deterministic_value(state)
            meta[fid] = "python_stdlib_tool"
            state["fields"], state["model_used"] = fields, meta
            return Data(data=state)

        brief = state.get("brief") or {}
        if bool(state.get("dry_run")):
            out_type = str(self.output_type or "json").lower()
            if fid in ("L4-901", "L4-902", "L4-903", "L4-904", "L4-905", "L4-906"):
                n = int(fid[-1])
                fields[fid] = f"## Part {n:02d}: {self.field_name.replace('_', ' ').title()}\n\nStructured content for {brief.get('main_keyword', 'topic')} grounded in the supplied brief and {brief.get('engagement_flow_rule', '')}.\n"
            elif fid == "L4-301":
                fields[fid] = f"{brief.get('main_keyword', 'Service').title()} | {brief.get('brand_name', 'Practice')}"
            elif fid == "L4-302":
                fields[fid] = str(brief.get("overall_site_description") or f"Overview of {brief.get('main_keyword', 'service')}.")[:155]
            elif fid == "L4-303":
                fields[fid] = re.sub(r"[^a-z0-9]+", "-", str(brief.get("main_keyword") or "page").lower()).strip("-")
            elif fid == "L3-904":
                fields[fid] = {"headline": brief.get("main_keyword", "Service").title(), "subheadline": brief.get("overall_site_description", ""), "primary_cta": "Request Free Initial Enquiry"}
            elif fid == "L3-905":
                fields[fid] = {"summary": "Quote-driven fixed-scope offer stack.", "items": [{"slot": "primary_outcome", "copy": "Written fee proposal before any paid work begins."}, {"slot": "primary_cta", "copy": "Request Free Initial Enquiry"}, {"slot": "scope_boundary", "copy": "Advisory support only; no guaranteed outcomes."}], "risk_reversal_guarantee": "No obligation before you approve a written fee proposal."}
            elif out_type in ("text", "markdown"):
                fields[fid] = f"Deterministic {fid} output for {brief.get('main_keyword', 'topic')}."
            else:
                fields[fid] = {"summary": f"Deterministic {fid} ({self.field_name})", "items": [{"title": self.field_name, "detail": str(brief.get("main_keyword") or "topic")}]}
            meta[fid] = "dry_run"
            state["fields"], state["model_used"] = fields, meta
            return Data(data=state)

        sys_inst = self._resolve_templates(str(self.system_instruction or "Follow instructions precisely."), fields, brief)
        dyn_prompt = self._resolve_templates(str(self.dynamic_prompt or ""), fields, brief)
        ctx_snippet = json.dumps({"brief": brief, "available_fields": dict(fields)}, ensure_ascii=False)
        brief_blob = json.dumps(brief, ensure_ascii=False)
        extra_rules: list[str] = [
            f"ENGAGEMENT RULE: {brief.get('engagement_flow_rule', '')}",
            "SCOPE FIDELITY: Reference ONLY the contract forms, statutes, services, and facts stated in the brief.",
            "NO INTERNAL IDS OR JARGON: Never emit internal column IDs, unresolved template placeholders, or pipeline meta-jargon in prose.",
        ]
        if fid == "L4-301":
            extra_rules.append("STRICT SEO TITLE OUTPUT: Return ONLY one plain-text line (45-60 characters) with zero markdown, quotes, labels, or commentary.")
        elif fid == "L4-302":
            extra_rules.append("STRICT META DESCRIPTION OUTPUT: Return ONLY one plain-text line (120-160 characters) with zero markdown, quotes, labels, or commentary.")
        elif fid in _PART_ORDER:
            extra_rules.append(
                "L4 STRUCTURE RULES: (1) Parts 02-06 MUST start immediately with a '##' heading. "
                "(2) Every H2/H3 heading MUST be unique with no prefix collisions. "
                "(3) NEVER emit meta-process checklists ('Self-verification checklist', 'Editorial notes', 'Audit checklist')."
            )
            prior_h = [
                f"{k}: " + "; ".join(ln.lstrip("# ").strip() for ln in str(fields.get(k) or "").splitlines() if ln.startswith(("## ", "### ")))
                for k in _PART_ORDER
                if k < fid and fields.get(k)
            ]
            if prior_h:
                extra_rules.append("PRIOR PART HEADINGS (DO NOT REPEAT): " + " | ".join(prior_h))
            if fid == "L4-904" and not re.search(r"[£$€]\s*\d", brief_blob):
                extra_rules.append(
                    "STRICT NO-INVENTED-FIGURES: The brief omits prices or hourly rates; do NOT invent ANY currency amounts (£/$/€) or hourly rates."
                )
            if _HGCRA_DOMAIN_RE.search(brief_blob):
                extra_rules.append(
                    "HGCRA 1996 ACCURACY: A 7-day Response/Reply is NOT statutory (set by adjudicator directions; only Referral Notice has a 7-day statutory period). "
                    "Extending the 28-day decision by up to 14 days requires ONLY the referring party's consent (HGCRA s.108(2)(d)); both parties' consent is only needed beyond 14 days."
                )
        elif fid == "L4-910":
            extra_rules.append("ZERO NULL PROPERTIES RULE: Never emit null values in JSON-LD; populate datePublished/dateModified and author cleanly.")
        extra_rules.append(
            "NO BOILERPLATE REPETITION: Vary wording naturally so no 8-word phrase appears 4 or more times in this field."
        )

        raw_sys = str(self.system_instruction or "")
        raw_dyn = str(self.dynamic_prompt or "")
        lf_overlay = _fetch_langfuse_prompt(fid, ttl_s=300) if fid else ""
        state.setdefault("prompt_sources", {})[fid] = "langfuse" if lf_overlay else "local_node"

        prompt_full = f"{dyn_prompt}\n" + "\n".join(extra_rules) + f"\n\nSTRICT BRIEF & UPSTREAM CONTEXT:\n{ctx_snippet}"
        already_present = bool(
            lf_overlay
            and (
                lf_overlay in raw_sys
                or lf_overlay in raw_dyn
                or lf_overlay in sys_inst
                or lf_overlay in dyn_prompt
            )
        )
        if lf_overlay and not already_present:
            resolved_overlay = self._resolve_templates(lf_overlay, fields, brief)
            prompt_full = f"{prompt_full}\n\nLANGFUSE PRODUCTION OVERLAY:\n{resolved_overlay}"
        expect_json = str(self.output_type or "json").lower() == "json"
        max_attempts = 3
        val: object = ""
        used = ""
        cur_prompt = prompt_full
        best_cand: tuple[tuple[int, int], object, str] | None = None
        for attempt in range(max_attempts):
            val, used = self._call_llm(sys_inst, cur_prompt, expect_json)
            if fid in _PART_ORDER and isinstance(val, str):
                hyg_errs = self._check_l4_hygiene(fid, val, fields, brief_blob)
                if hyg_errs:
                    prose = re.sub(r"<!--.*?-->", " ", val, flags=re.DOTALL)
                    rep_sum = sum(cnt for _, cnt in self._find_repeated_8grams(prose))
                    score = (len(hyg_errs), rep_sum)
                    if best_cand is None or score < best_cand[0]:
                        best_cand = (score, val, used)
                    if attempt < max_attempts - 1:
                        cur_prompt = (
                            f"{prompt_full}\n\nHYGIENE FIX REQUIRED (fix ALL items and return the complete corrected section):\n- "
                            + "\n- ".join(hyg_errs)
                        )
                        continue
                    val, used = best_cand[1], best_cand[2]
            elif fid in ("L4-301", "L4-302") and isinstance(val, str):
                cleaned = self._clean_single_line_meta(val)
                min_len, max_len = (45, 60) if fid == "L4-301" else (120, 160)
                meta_errs: list[str] = []
                if _TEMPLATE_LEAK_RE.search(cleaned) or _LEAKED_COLUMN_ID_RE.search(cleaned) or _META_JARGON_RE.search(cleaned):
                    meta_errs.append("Remove leaked template placeholders, internal column IDs, or 'SEO FAQs' jargon.")
                if len(cleaned) < min_len or len(cleaned) > max_len:
                    meta_errs.append(f"Target length is {min_len}-{max_len} characters (currently {len(cleaned)} chars).")
                meta_errs.extend(self._check_boilerplate_repetition(cleaned))
                shortened = self._shorten_at_boundary(cleaned, max_len, min_len=min_len, add_period=(fid == "L4-302"))
                if meta_errs:
                    rep_sum = sum(cnt for _, cnt in self._find_repeated_8grams(cleaned))
                    score = (len(meta_errs), rep_sum)
                    if best_cand is None or score < best_cand[0]:
                        best_cand = (score, shortened, used)
                    if attempt < max_attempts - 1:
                        cur_prompt = f"{prompt_full}\n\nHYGIENE FIX REQUIRED:\n- " + "\n- ".join(meta_errs)
                        continue
                    val, used = best_cand[1], best_cand[2]
                else:
                    val = shortened
            else:
                exclude = ("slot",) if fid == "L3-905" else ()
                prose = "\n".join(
                    re.sub(r"<!--.*?-->", " ", s, flags=re.DOTALL)
                    for s in self._extract_strings(val, exclude_keys=exclude)
                )
                bp_errs = self._check_boilerplate_repetition(prose)
                if bp_errs:
                    rep_sum = sum(cnt for _, cnt in self._find_repeated_8grams(prose))
                    score = (len(bp_errs), rep_sum)
                    if best_cand is None or score < best_cand[0]:
                        best_cand = (score, val, used)
                    if attempt < max_attempts - 1:
                        fmt_note = (
                            "ONE complete valid JSON array matching the required schema"
                            if isinstance(val, list)
                            else "ONE complete valid JSON object matching the required schema"
                        ) if expect_json else "the complete corrected output"
                        cur_prompt = (
                            f"{prompt_full}\n\nHYGIENE FIX REQUIRED (fix ALL items and return {fmt_note}):\n- "
                            + "\n- ".join(bp_errs)
                        )
                        continue
                    val, used = best_cand[1], best_cand[2]
            break

        fields[fid] = val
        meta[fid] = used
        state["fields"], state["model_used"] = fields, meta
        return Data(data=state)
