import base64
import json
import os
import re
import urllib.request
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, MultilineInput, Output, StrInput
from langflow.schema import Data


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

    def _call_llm(self, system_txt: str, prompt_txt: str, expect_json: bool) -> tuple[object, str]:
        candidates = [self._assert_approved(self.model_name), self._assert_approved(self.fallback_model)]
        for extra in ("claude-sonnet-5-6", "deepseek-reasoner"):
            if extra not in candidates:
                candidates.append(extra)
        last_err = None
        cur_prompt = prompt_txt
        for m in candidates:
            sys_msg = system_txt
            if expect_json and "json" not in f"{system_txt}\n{cur_prompt}".lower():
                sys_msg = f"{system_txt}\n\nReturn valid JSON only."
            if m.startswith("claude") and os.getenv("ANTHROPIC_API_KEY"):
                url = "https://api.anthropic.com/v1/messages"
                body = {"model": m, "max_tokens": 32768, "system": sys_msg, "messages": [{"role": "user", "content": cur_prompt}]}
                hdrs = {"x-api-key": os.getenv("ANTHROPIC_API_KEY", ""), "anthropic-version": "2023-06-01", "Content-Type": "application/json"}
            elif m.startswith("deepseek") and os.getenv("DEEPSEEK_API_KEY"):
                url = "https://api.deepseek.com/chat/completions"
                body = {"model": m, "messages": [{"role": "system", "content": sys_msg}, {"role": "user", "content": cur_prompt}]}
                if expect_json and m != "deepseek-reasoner":
                    body["response_format"] = {"type": "json_object"}
                hdrs = {"Authorization": f"Bearer {os.getenv('DEEPSEEK_API_KEY', '')}", "Content-Type": "application/json"}
            elif os.getenv("STATELESS_LLM_PROXY_URL"):
                base = os.getenv("STATELESS_LLM_PROXY_URL", "").rstrip("/")
                url = f"{base}/v1/chat/completions" if not base.endswith("/chat/completions") else base
                body = {"model": m, "messages": [{"role": "system", "content": sys_msg}, {"role": "user", "content": cur_prompt}]}
                if expect_json:
                    body["response_format"] = {"type": "json_object"}
                hdrs = {"Content-Type": "application/json"}
                if os.getenv("STATELESS_LLM_PROXY_API_KEY"):
                    hdrs["Authorization"] = f"Bearer {os.getenv('STATELESS_LLM_PROXY_API_KEY', '')}"
            else:
                continue
            try:
                req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=hdrs, method="POST")
                with urllib.request.urlopen(req, timeout=240) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                txt = (
                    "".join(str(b.get("text") or "") for b in payload.get("content", []) if isinstance(b, dict))
                    if m.startswith("claude")
                    else str(payload["choices"][0]["message"]["content"] or "")
                )
                return (self._extract_json(txt) if expect_json else txt.strip()), m
            except Exception as exc:
                last_err = exc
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

        ctx_snippet = json.dumps({"brief": brief, "available_fields": {k: (v[:700] if isinstance(v, str) else str(v)[:700]) for k, v in fields.items()}}, ensure_ascii=False)
        meta_rule = (
            "\nSTRICT SINGLE-LINE OUTPUT: Return ONLY one plain-text line with zero markdown, quotes, or commentary."
            if fid in ("L4-301", "L4-302")
            else ""
        )
        prompt_full = (
            f"{self.dynamic_prompt}\n"
            f"ENGAGEMENT RULE: {brief.get('engagement_flow_rule', '')}\n"
            "SCOPE FIDELITY: Reference ONLY the contract forms, statutes, services, and facts stated in the brief."
            f"{meta_rule}\n\n"
            f"STRICT BRIEF & UPSTREAM CONTEXT:\n{ctx_snippet}"
        )
        expect_json = str(self.output_type or "json").lower() == "json"
        val, used = self._call_llm(str(self.system_instruction or "Follow instructions precisely."), prompt_full, expect_json)
        if fid in ("L4-301", "L4-302") and isinstance(val, str):
            val = next((ln.strip().strip('"\'*#` ') for ln in val.splitlines() if ln.strip()), val.strip())
            if re.match(r"^(?:title|meta\s+description|seo\s+title)\s*:\s*", val, re.I):
                val = re.sub(r"^(?:title|meta\s+description|seo\s+title)\s*:\s*", "", val, flags=re.I).strip().strip('"\'')
        fields[fid] = val
        meta[fid] = used
        state["fields"], state["model_used"] = fields, meta
        return Data(data=state)
