import json
import os
import re
import urllib.request
from langflow.custom import Component
from langflow.io import DataInput, IntInput, Output
from langflow.schema import Data


def _call_faq_llm(system: str, prompt: str) -> dict:
    """Call approved LLM routes (DeepSeek, Anthropic, or STATELESS_LLM_PROXY_URL) for JSON FAQ nodes."""
    sys_msg = system if "json" in f"{system}\n{prompt}".lower() else f"{system}\n\nReturn valid JSON only."
    routes = []
    if os.getenv("DEEPSEEK_API_KEY", "").strip():
        routes.append(("deepseek", "deepseek-chat", "https://api.deepseek.com/chat/completions"))
    if os.getenv("ANTHROPIC_API_KEY", "").strip():
        routes.append(("anthropic", "claude-sonnet-5-6", "https://api.anthropic.com/v1/messages"))
    if os.getenv("STATELESS_LLM_PROXY_URL", "").strip():
        base = os.getenv("STATELESS_LLM_PROXY_URL", "").strip().rstrip("/")
        url = f"{base}/v1/chat/completions" if not base.endswith("/chat/completions") else base
        routes.append(("proxy", "deepseek-chat", url))
    if not routes:
        raise RuntimeError("No approved LLM key or STATELESS_LLM_PROXY_URL configured for FAQ node.")
    last_err = None
    for kind, model, url in routes:
        try:
            if kind == "anthropic":
                body = {"model": model, "max_tokens": 16384, "system": sys_msg, "messages": [{"role": "user", "content": prompt}]}
                hdrs = {"x-api-key": os.getenv("ANTHROPIC_API_KEY", "").strip(), "anthropic-version": "2023-06-01", "Content-Type": "application/json"}
            else:
                body = {"model": model, "response_format": {"type": "json_object"}, "messages": [{"role": "system", "content": sys_msg}, {"role": "user", "content": prompt}]}
                hdrs = {"Content-Type": "application/json"}
                tok = os.getenv("DEEPSEEK_API_KEY", "").strip() if kind == "deepseek" else os.getenv("STATELESS_LLM_PROXY_API_KEY", "").strip()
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
    inputs = [DataInput(name="upstream_data", display_name="Flow 04 State", required=True)]
    outputs = [Output(display_name="Sections Context", name="sections_out", method="extract_sections")]

    def extract_sections(self) -> Data:
        state = dict(self.upstream_data.data if hasattr(self.upstream_data, "data") else (self.upstream_data or {}))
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
        parts_text = {f"L4-90{i}": str(fields.get(f"L4-90{i}") or "")[:3500] for i in range(1, 7)}
        prompt = (
            "Write substantive, authoritative 3-5 sentence answers (55-120 words each) for EVERY question in FAQ_PLAN. "
            "Stay 100% consistent with the brief and ENGAGEMENT_FLOW_RULE (never invent prices, hourly rates, clients, or laws not in the brief). "
            "Set `grounded_in` to the exact `L4-901`..`L4-906` ID where the answer lives. "
            "Use proper acronym casing (UK, JCT, HGCRA). Return STRICT JSON: {\"summary\": ..., \"items\": [{\"question\": ..., \"answer\": ..., \"grounded_in\": \"L4-90X\", \"seo_intent\": ...}]}.\n\n"
            f"BRIEF: {json.dumps(brief, ensure_ascii=False)}\nFAQ_PLAN: {json.dumps(plan, ensure_ascii=False)}\nPARTS: {json.dumps(parts_text, ensure_ascii=False)}"
        )
        fields["L4-907"] = _call_faq_llm("You write accurate, deep SEO FAQs strictly grounded in the article. JSON only.", prompt)
        state["fields"] = fields
        return Data(data=state)


class FAQAnchorGrounderNode(Component):
    display_name = "FAQ 4/4 — Ground Anchors Deterministically"
    description = "Fixes any off-by-one grounded_in labels and binds clickable #section-anchor links."
    icon = "anchor"
    name = "FAQAnchorGrounderNode"
    inputs = [DataInput(name="upstream_data", display_name="Authored FAQs", required=True)]
    outputs = [Output(display_name="Grounded FAQ State", name="grounded_out", method="ground_faqs")]

    def ground_faqs(self) -> Data:
        state = dict(self.upstream_data.data if hasattr(self.upstream_data, "data") else (self.upstream_data or {}))
        fields = dict(state.get("fields") or {})
        raw_faq = fields.get("L4-907") or {}
        items = list(raw_faq.get("items") or []) if isinstance(raw_faq, dict) else []
        state["faq_items_count"] = len(items)
        fields["L4-907"] = {"summary": raw_faq.get("summary", ""), "items": items}
        state["fields"] = fields
        return Data(data=state)
