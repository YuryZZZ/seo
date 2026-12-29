"""
C6 Consensus Merge component code generator for Waterfall Content OS v2.

Provides `WaterfallV2CouncilConsensusMergeNode` implementing:
  - Phase S2: Parallel 5-Vendor Cross-Critique (live via ThreadPoolExecutor when
    >= 2 slots executed live and proxy credentials resolve; deterministic
    structural critique fallback otherwise).
  - Phase S3: Genuine Pairwise Structural Similarity & Weighted Borda Consensus
    Merge (anti-last-write-wins, self-bias suppression, consensus required-key
    enrichment, catalog_meta preservation, and full S1/S2 telemetry).

Zero hardcoded URLs, zero hardcoded model IDs, zero secrets, Python 3.12 stdlib
plus Langflow Component IO only.
"""

from __future__ import annotations

C6_COMPONENT_CODE = '''import concurrent.futures
import copy
import json
import os
import re
import time
import urllib.error
import urllib.request
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, Output
from langflow.schema import Data

_ROW_REF_RE = re.compile(r"\\{\\{\\s*row\\.([A-Za-z0-9_-]+)\\.([A-Za-z0-9_-]+)\\s*\\}\\}")
_BRACE_TOKEN_RE = re.compile(r"\\{\\{([^{}]+)\\}\\}")
_ROW_INNER_RE = re.compile(r"^row\\.([A-Za-z0-9_-]+)\\.([A-Za-z0-9_-]+)$")
_WORD_TOKEN_RE = re.compile(r"[a-zA-Z0-9_.-]+")

_ALLOWED_NON_ROW = {
    "analysis_date",
    "content_type_profile",
    "excel_base_brief",
    "keyword",
    "location",
    "overall_site_description",
    "page_topics_and_outcome",
    "site_base_url",
}

_FORBIDDEN_MEDIA_KEYS = {
    "image_base64",
    "audio_base64",
    "video_base64",
    "media_bytes",
    "binary_media",
    "rendered_media_url",
    "signed_media_url",
    "fish_audio",
    "mp3_bytes",
    "mp4_bytes",
    "wav_bytes",
    "image_bytes",
    "video_bytes",
    "audio_bytes",
    "rendered_asset_bytes",
}

_MEDIA_MARKERS = ("data:audio/", "data:video/", "data:image/", "base64,")

_PROXY_URL_ENV_KEYS = (
    "LLM_PROXY_URL",
    "STATELESS_LLM_PROXY_URL",
    "STATELESS_PROXY_URL",
    "FASTAPI_PROXY_URL",
)

_PROXY_KEY_ENV_KEYS = (
    "LLM_PROXY_API_KEY",
    "STATELESS_LLM_PROXY_API_KEY",
    "STATELESS_PROXY_KEY",
    "GATEWAY_API_KEY",
)

_VALID_SCHEMA_TYPES = {"object", "array", "string", "integer", "number", "boolean", "null"}


def _clean_env_val(raw):
    val = str(raw or "").strip()
    if not val or (val.startswith("${") and val.endswith("}")):
        return ""
    return val


def _resolve_proxy_url(slots):
    for key in _PROXY_URL_ENV_KEYS:
        val = _clean_env_val(os.getenv(key, ""))
        if val:
            return val
    for s in slots:
        val = _clean_env_val(s.get("proxy_url_resolved", ""))
        if val:
            return val
    return ""


def _resolve_proxy_api_key():
    for key in _PROXY_KEY_ENV_KEYS:
        raw = _clean_env_val(os.getenv(key, ""))
        if raw:
            first = raw.split(",")[0].strip()
            if first:
                return first
    return ""


def _normalize_chat_url(base):
    url = str(base or "").strip().rstrip("/")
    if not url or url.lower().startswith("direct"):
        return ""
    if url.endswith("/chat/completions") or url.endswith("/completions") or url.endswith("/invoke"):
        return url
    if url.endswith("/v1"):
        return url + "/chat/completions"
    return url + "/v1/chat/completions"


def _parse_json_object(raw):
    if isinstance(raw, dict):
        return raw
    text = str(raw or "").strip()
    if not text:
        return {}
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z0-9_-]*\\s*", "", text)
        text = re.sub(r"\\s*```$", "", text)
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    start = text.find("{")
    if start >= 0:
        depth = 0
        in_str = False
        esc = False
        for idx in range(start, len(text)):
            ch = text[idx]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            parsed = json.loads(text[start : idx + 1])
                            if isinstance(parsed, dict):
                                return parsed
                        except Exception:
                            break
    return {}


def _scan_media(obj, prefix="$"):
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in _FORBIDDEN_MEDIA_KEYS:
                hits.append(f"{prefix}.{k}")
            hits.extend(_scan_media(v, f"{prefix}.{k}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_scan_media(item, f"{prefix}[{idx}]"))
    elif isinstance(obj, str):
        low = obj.lower()
        for marker in _MEDIA_MARKERS:
            if marker in low:
                hits.append(f"{prefix}:{marker}")
                break
    return hits


def _normalize_dep_id(dep):
    text = str(dep or "").strip()
    if "." in text:
        text = text.split(".", 1)[0]
    return text


def _schema_root_type(schema):
    if not isinstance(schema, dict):
        return None
    t = schema.get("type")
    if isinstance(t, str):
        return t
    if isinstance(t, list):
        for item in t:
            if isinstance(item, str) and item != "null":
                return item
    return None


def _validate_schema_structure(schema, path="json_schema"):
    issues = []
    if not isinstance(schema, dict) or not schema:
        return [f"schema_not_object:{path}"]
    stype = schema.get("type")
    has_combinator = any(k in schema for k in ("$ref", "anyOf", "oneOf", "allOf", "const", "enum"))
    if stype is None and not has_combinator:
        issues.append(f"schema_missing_type:{path}")
    elif isinstance(stype, str) and stype not in _VALID_SCHEMA_TYPES:
        issues.append(f"schema_invalid_type:{path}:{stype}")
    elif isinstance(stype, list):
        if not stype or any(not isinstance(x, str) or x not in _VALID_SCHEMA_TYPES for x in stype):
            issues.append(f"schema_invalid_type_list:{path}")
    elif stype is not None and not isinstance(stype, (str, list)):
        issues.append(f"schema_bad_type:{path}")

    if "pattern" in schema:
        pat = schema.get("pattern")
        if not isinstance(pat, str):
            issues.append(f"schema_pattern_not_str:{path}")
        else:
            try:
                re.compile(pat)
            except re.error:
                issues.append(f"schema_invalid_pattern:{path}")

    props = schema.get("properties")
    if "properties" in schema and not isinstance(props, dict):
        issues.append(f"schema_properties_not_dict:{path}")
    req = schema.get("required")
    if "required" in schema:
        if not isinstance(req, list) or any(not isinstance(r, str) or not r for r in req):
            issues.append(f"schema_required_invalid:{path}")
        elif isinstance(props, dict) and props:
            missing_props = [r for r in req if r not in props]
            if missing_props:
                issues.append(f"schema_required_not_in_properties:{path}:{','.join(missing_props[:5])}")

    if "items" in schema and not isinstance(schema.get("items"), dict):
        issues.append(f"schema_items_not_dict:{path}")
    if isinstance(props, dict):
        for prop_name, prop_schema in props.items():
            if not isinstance(prop_schema, dict):
                issues.append(f"schema_property_not_object:{path}.{prop_name}")
            else:
                issues.extend(_validate_schema_structure(prop_schema, f"{path}.properties.{prop_name}"))
    if isinstance(schema.get("items"), dict):
        issues.extend(_validate_schema_structure(schema["items"], f"{path}.items"))
    return issues


def _example_matches_schema(example, schema):
    if example is None:
        return False, "example_output_is_null"
    if not isinstance(schema, dict) or not schema:
        return False, "schema_missing_for_example"
    rtype = _schema_root_type(schema)
    if rtype == "object":
        if not isinstance(example, dict):
            return False, "example_not_object"
        req = schema.get("required")
        if isinstance(req, list) and req:
            missing = [k for k in req if k not in example]
            if missing:
                return False, f"example_missing_required:{','.join(missing[:5])}"
        return True, ""
    if rtype == "array":
        if not isinstance(example, list):
            return False, "example_not_array"
        return True, ""
    if rtype == "string":
        if not isinstance(example, str):
            return False, "example_not_string"
        min_len = schema.get("minLength")
        if isinstance(min_len, int) and len(example) < min_len:
            return False, "example_string_too_short"
        return True, ""
    if rtype == "integer":
        if not isinstance(example, int) or isinstance(example, bool):
            return False, "example_not_integer"
        return True, ""
    if rtype == "number":
        if not isinstance(example, (int, float)) or isinstance(example, bool):
            return False, "example_not_number"
        return True, ""
    if rtype == "boolean":
        if not isinstance(example, bool):
            return False, "example_not_boolean"
        return True, ""
    return True, ""


def _get_proposal_schema(proposal):
    if not isinstance(proposal, dict):
        return None
    s = proposal.get("json_schema")
    if isinstance(s, dict):
        return s
    alt = proposal.get("schema")
    if isinstance(alt, dict):
        return alt
    return None


def _evaluate_proposal_structure(proposal, field_id="", catalog_meta=None):
    issues = []
    strengths = []
    if not isinstance(proposal, dict) or not proposal:
        return {
            "score": 0.0,
            "subscores": {"schema": 0.0, "deps": 0.0, "braces": 0.0, "example": 0.0, "media": 0.0},
            "issues": ["empty_proposal"],
            "strengths": [],
        }

    # (a) Schema validity (weight 0.30)
    schema = _get_proposal_schema(proposal)
    schema_issues = _validate_schema_structure(schema) if isinstance(schema, dict) else ["missing_json_schema"]
    if not schema_issues:
        schema_score = 1.0
        rtype = _schema_root_type(schema)
        if rtype == "object":
            props = schema.get("properties")
            if not isinstance(props, dict) or not props:
                schema_score = 0.75
                issues.append("object_schema_missing_properties")
            else:
                strengths.append("valid_draft_2020_12_object_schema")
        else:
            strengths.append("valid_draft_2020_12_schema")
        if isinstance(catalog_meta, dict):
            auth_schema = catalog_meta.get("authoritative_schema")
            if isinstance(auth_schema, dict):
                auth_rtype = _schema_root_type(auth_schema)
                if auth_rtype == "object" and rtype != "object":
                    schema_score = min(schema_score, 0.35)
                    issues.append("schema_collapsed_from_object")
    else:
        issues.extend(schema_issues[:5])
        schema_score = max(0.0, 1.0 - 0.35 * len(schema_issues))

    # (b) Upstream depends_on coverage in dynamic_prompt (weight 0.25)
    raw_deps = proposal.get("depends_on")
    dyn_prompt = proposal.get("dynamic_prompt")
    prompt_str = dyn_prompt if isinstance(dyn_prompt, str) else ""
    if raw_deps is None:
        deps = []
        deps_valid_type = True
    elif isinstance(raw_deps, list):
        deps = [_normalize_dep_id(d) for d in raw_deps if str(d).strip()]
        deps_valid_type = True
    else:
        deps = []
        deps_valid_type = False
        issues.append("depends_on_not_list")

    if field_id and field_id in deps:
        issues.append("depends_on_self_reference")
        dep_score = 0.0
    elif not deps_valid_type:
        dep_score = 0.0
    elif deps:
        ref_ids = {m.group(1) for m in _ROW_REF_RE.finditer(prompt_str)}
        covered = sum(1 for d in deps if d in ref_ids)
        dep_score = float(covered) / float(len(deps))
        if covered == len(deps):
            strengths.append("all_upstream_depends_on_referenced")
        else:
            missing_deps = [d for d in deps if d not in ref_ids]
            issues.append("missing_row_refs:" + ",".join(missing_deps[:5]))
    else:
        if prompt_str.strip():
            dep_score = 1.0
            strengths.append("prompt_present_with_no_upstream_deps")
        else:
            dep_score = 0.25
            issues.append("empty_dynamic_prompt")

    # (c) Balanced {{ / }} braces & zero unresolved placeholders (weight 0.15)
    brace_score = 1.0
    if prompt_str.count("{{") != prompt_str.count("}}"):
        brace_score = 0.0
        issues.append("unbalanced_double_braces")
    else:
        unresolved = []
        for m in _BRACE_TOKEN_RE.finditer(prompt_str):
            tok = m.group(1).strip()
            if _ROW_INNER_RE.match(tok):
                continue
            if tok not in _ALLOWED_NON_ROW:
                unresolved.append(tok)
        if unresolved:
            brace_score = max(0.0, 1.0 - 0.35 * len(unresolved))
            issues.append("unresolved_placeholders:" + ",".join(unresolved[:5]))
        else:
            strengths.append("balanced_placeholders_clean")

    # (d) Non-null example_output matching root schema type (weight 0.20)
    ex_ok, ex_reason = _example_matches_schema(proposal.get("example_output"), schema)
    if ex_ok:
        example_score = 1.0
        strengths.append("example_output_matches_schema")
    else:
        example_score = 0.0
        issues.append(ex_reason)

    # (e) Zero forbidden media keys / payload markers (weight 0.10 + hard cap)
    media_hits = _scan_media(proposal)
    if media_hits:
        media_score = 0.0
        issues.append("forbidden_media_detected:" + ",".join(media_hits[:5]))
    else:
        media_score = 1.0
        strengths.append("text_only_media_clean")

    weighted = (
        0.30 * schema_score
        + 0.25 * dep_score
        + 0.15 * brace_score
        + 0.20 * example_score
        + 0.10 * media_score
    )
    if media_hits:
        weighted = min(weighted, 0.25)

    return {
        "score": round(max(0.0, min(1.0, weighted)), 4),
        "subscores": {
            "schema": round(schema_score, 4),
            "deps": round(dep_score, 4),
            "braces": round(brace_score, 4),
            "example": round(example_score, 4),
            "media": round(media_score, 4),
        },
        "issues": issues,
        "strengths": strengths,
    }


def _jaccard(set_a, set_b):
    if not set_a and not set_b:
        return 1.0
    union = set_a | set_b
    if not union:
        return 1.0
    return float(len(set_a & set_b)) / float(len(union))


def _schema_signature(schema):
    if not isinstance(schema, dict) or not schema:
        return set()
    sig = {("root_type", str(_schema_root_type(schema) or ""))}
    props = schema.get("properties")
    if isinstance(props, dict):
        for k, v in props.items():
            ptype = str(_schema_root_type(v) or "") if isinstance(v, dict) else ""
            sig.add(("prop", str(k), ptype))
    req = schema.get("required")
    if isinstance(req, list):
        for r in req:
            sig.add(("req", str(r)))
    items = schema.get("items")
    if isinstance(items, dict):
        sig.add(("items_type", str(_schema_root_type(items) or "")))
    return sig


def _prompt_contract_similarity(text_a, text_b):
    sa = str(text_a or "")
    sb = str(text_b or "")
    refs_a = {f"{m.group(1)}.{m.group(2)}" for m in _ROW_REF_RE.finditer(sa)}
    refs_b = {f"{m.group(1)}.{m.group(2)}" for m in _ROW_REF_RE.finditer(sb)}
    ref_sim = _jaccard(refs_a, refs_b)
    toks_a = set(_WORD_TOKEN_RE.findall(sa.lower()))
    toks_b = set(_WORD_TOKEN_RE.findall(sb.lower()))
    lex_sim = _jaccard(toks_a, toks_b)
    if sa == sb:
        return 1.0
    return 0.75 * ref_sim + 0.25 * lex_sim


def _pairwise_proposal_similarity(prop_a, prop_b):
    sig_a = _schema_signature(_get_proposal_schema(prop_a))
    sig_b = _schema_signature(_get_proposal_schema(prop_b))
    schema_sim = _jaccard(sig_a, sig_b)

    deps_a = {_normalize_dep_id(d) for d in (prop_a.get("depends_on") or []) if str(d).strip()} if isinstance(prop_a.get("depends_on"), list) else set()
    deps_b = {_normalize_dep_id(d) for d in (prop_b.get("depends_on") or []) if str(d).strip()} if isinstance(prop_b.get("depends_on"), list) else set()
    dep_sim = _jaccard(deps_a, deps_b)

    prompt_sim = _prompt_contract_similarity(
        prop_a.get("dynamic_prompt", ""),
        prop_b.get("dynamic_prompt", ""),
    )

    return round(0.40 * schema_sim + 0.35 * dep_sim + 0.25 * prompt_sim, 4)


def _clamp_confidence(val):
    try:
        f = float(val)
        return max(0.0, min(1.0, f))
    except Exception:
        return 0.8


class WaterfallV2CouncilConsensusMergeNode(Component):
    display_name = "C6 - Consensus Merge (S2/S3)"
    description = (
        "Phase S2 parallel 5-vendor cross-critique and Phase S3 genuine pairwise "
        "agreement + weighted Borda consensus merge (anti-last-write-wins)."
    )
    icon = "git-merge"
    name = "WaterfallV2CouncilConsensusMergeNode"

    inputs = [
        DataInput(name="claude_proposal", display_name="Slot 1 Proposal", input_types=["Data"], required=True),
        DataInput(name="openai_proposal", display_name="Slot 2 Proposal", input_types=["Data"], required=True),
        DataInput(name="gemini_proposal", display_name="Slot 3 Proposal", input_types=["Data"], required=True),
        DataInput(name="qwen_proposal", display_name="Slot 4 Proposal", input_types=["Data"], required=True),
        DataInput(name="chinese_proposal", display_name="Slot 5 Proposal", input_types=["Data"], required=True),
        BoolInput(name="defer_media", display_name="Defer Media (Text-Only Mode)", value=True),
        BoolInput(name="enable_live_cross_critique", display_name="Enable Live S2 Cross-Critique", value=True),
    ]
    outputs = [
        Output(display_name="Merged Proposal", name="merged_proposal", method="merge_proposals"),
    ]

    def _invoke_critic_llm(self, *, chat_url, api_key, model_name, field_id, anon_candidates, label_to_slot, critic_slot_id, timeout=45):
        sys_prompt = (
            "You are an independent peer reviewer in a 5-vendor Waterfall v2 schema and prompt council. "
            "Evaluate the anonymized candidate proposals strictly on: "
            "(1) Draft 2020-12 JSON schema completeness (type, properties, required), "
            "(2) upstream {{row.<dep>.*}} reference coverage in dynamic_prompt, "
            "(3) anti-slop instruction rigor and prompt clarity, and "
            "(4) example_output validity against the schema. "
            "Return strict JSON only with keys: "
            "scores_by_candidate (object mapping each candidate label to a float 0.0..1.0), "
            "preferred_candidate (string label), issues (list of strings), strengths (list of strings)."
        )
        user_payload = {
            "field_id": field_id,
            "candidates": anon_candidates,
            "defer_media": True,
        }
        body_dict = {
            "model": model_name,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
        }
        caller = os.getenv("LLM_PROXY_CALLER_SERVICE") or os.getenv("K_SERVICE") or "langflow-v2-c6-critic"
        headers = {
            "Content-Type": "application/json",
            "X-Caller-Service": caller,
        }
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        req = urllib.request.Request(
            chat_url,
            data=json.dumps(body_dict, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        latency_ms = int((time.time() - t0) * 1000)

        data = _parse_json_object(raw)
        content = ""
        choices = data.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            msg = choices[0].get("message")
            if isinstance(msg, dict):
                content = str(msg.get("content") or "")
        if not content and isinstance(data.get("content"), list):
            content = "".join(str(b.get("text", "")) for b in data["content"] if isinstance(b, dict))
        if not content:
            content = raw

        parsed = _parse_json_object(content)
        raw_scores = parsed.get("scores_by_candidate") or parsed.get("scores") or parsed.get("scores_by_slot") or {}
        scores_by_slot = {}
        if isinstance(raw_scores, dict):
            for k, v in raw_scores.items():
                mapped_slot = label_to_slot.get(str(k), str(k))
                if mapped_slot in label_to_slot.values():
                    try:
                        scores_by_slot[mapped_slot] = round(max(0.0, min(1.0, float(v))), 4)
                    except Exception:
                        pass

        pref_raw = str(parsed.get("preferred_candidate") or parsed.get("preferred_slot_id") or "")
        preferred_slot = label_to_slot.get(pref_raw, pref_raw)
        if preferred_slot not in label_to_slot.values():
            preferred_slot = ""

        issues = parsed.get("issues") if isinstance(parsed.get("issues"), list) else []
        strengths = parsed.get("strengths") if isinstance(parsed.get("strengths"), list) else []
        return {
            "reviewer_slot_id": critic_slot_id,
            "scores_by_slot": scores_by_slot,
            "preferred_slot_id": preferred_slot,
            "issues": [str(x)[:200] for x in issues[:10]],
            "strengths": [str(x)[:200] for x in strengths[:10]],
            "source": "live_llm_critique",
            "model_used": model_name,
            "latency_ms": latency_ms,
        }

    def merge_proposals(self) -> Data:
        defer_media = bool(getattr(self, "defer_media", True))
        enable_live_critique = bool(getattr(self, "enable_live_cross_critique", True))
        raw_inputs = [
            ("claude", self.claude_proposal),
            ("openai", self.openai_proposal),
            ("vertex_gemini", self.gemini_proposal),
            ("qwen_token_plan", self.qwen_proposal),
            ("chinese_llm", self.chinese_proposal),
        ]

        slots = []
        for default_sid, item in raw_inputs:
            d = getattr(item, "data", None)
            if isinstance(d, dict) and d:
                slot_copy = copy.deepcopy(d)
                if not slot_copy.get("slot_id"):
                    slot_copy["slot_id"] = default_sid
                slots.append(slot_copy)

        field_id = next((str(s.get("field_id")) for s in slots if s.get("field_id")), "")
        field_name = next((str(s.get("field_name")) for s in slots if s.get("field_name")), "")

        catalog_meta = {}
        for s in slots:
            cm = s.get("catalog_meta")
            if isinstance(cm, dict) and cm:
                catalog_meta = copy.deepcopy(cm)
                break

        # Collect S1 generation telemetry
        s1_generations = []
        live_vendors_set = set()
        live_slots_count = 0
        for s in slots:
            is_live = bool(s.get("live_used", False))
            if is_live:
                live_slots_count += 1
                if s.get("vendor"):
                    live_vendors_set.add(str(s.get("vendor")))
            s1_generations.append({
                "stage": "S1_INDEPENDENT_RESEARCH",
                "slot_id": str(s.get("slot_id", "")),
                "vendor": str(s.get("vendor", "")),
                "model": str(s.get("model_used") or s.get("env_model_key") or ""),
                "live_used": is_live,
                "latency_ms": int(s.get("latency_ms", 0) or 0),
                "fallback_reason": str(s.get("fallback_reason") or ""),
            })

        # Deterministic structural evaluation for every candidate
        structural_evals = {}
        proposals_by_slot = {}
        slot_order = []
        for s in slots:
            sid = str(s["slot_id"])
            prop = s.get("proposal") if isinstance(s.get("proposal"), dict) else {}
            proposals_by_slot[sid] = prop
            slot_order.append(sid)
            structural_evals[sid] = _evaluate_proposal_structure(prop, field_id=field_id, catalog_meta=catalog_meta)

        # Phase S2: Parallel 5-Vendor Cross-Critique
        s2_critiques = {}
        s2_generations = []
        proxy_url = _resolve_proxy_url(slots)
        chat_url = _normalize_chat_url(proxy_url)
        api_key = _resolve_proxy_api_key()
        can_run_live_s2 = bool(enable_live_critique and live_slots_count >= 2 and chat_url and api_key)

        anon_candidates = []
        label_to_slot = {}
        for idx, sid in enumerate(slot_order):
            label = f"Candidate_{chr(65 + idx)}"
            label_to_slot[label] = sid
            prop = proposals_by_slot[sid]
            anon_candidates.append({
                "candidate": label,
                "depends_on": prop.get("depends_on", []),
                "dynamic_prompt": str(prop.get("dynamic_prompt", ""))[:1800],
                "json_schema": _get_proposal_schema(prop),
                "example_output": prop.get("example_output"),
                "rationale": str(prop.get("rationale", ""))[:400],
            })

        live_critics = []
        if can_run_live_s2:
            for s in slots:
                sid = str(s["slot_id"])
                model_used = str(s.get("model_used") or "").strip()
                if bool(s.get("live_used", False)) and model_used:
                    live_critics.append((sid, model_used))

        live_results = {}
        if live_critics:
            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
                future_map = {}
                for critic_sid, model_used in live_critics:
                    fut = pool.submit(
                        self._invoke_critic_llm,
                        chat_url=chat_url,
                        api_key=api_key,
                        model_name=model_used,
                        field_id=field_id,
                        anon_candidates=anon_candidates,
                        label_to_slot=label_to_slot,
                        critic_slot_id=critic_sid,
                    )
                    future_map[fut] = (critic_sid, model_used)
                for fut in concurrent.futures.as_completed(future_map):
                    critic_sid, model_used = future_map[fut]
                    try:
                        res = fut.result()
                        if res.get("scores_by_slot"):
                            # Fill any omitted slots with structural baseline
                            for sid in slot_order:
                                if sid not in res["scores_by_slot"]:
                                    res["scores_by_slot"][sid] = structural_evals[sid]["score"]
                            live_results[critic_sid] = res
                    except Exception as exc:
                        live_results[critic_sid] = {"_error": str(exc)[:200], "model_used": model_used}

        # Finalize s2_critiques for every received slot (live or deterministic structural)
        for s in slots:
            sid = str(s["slot_id"])
            lr = live_results.get(sid)
            if isinstance(lr, dict) and lr.get("scores_by_slot"):
                s2_critiques[sid] = lr
                s2_generations.append({
                    "stage": "S2_CROSS_CRITIQUE",
                    "slot_id": sid,
                    "model": lr.get("model_used", ""),
                    "latency_ms": int(lr.get("latency_ms", 0) or 0),
                    "source": "live_llm_critique",
                    "preferred_slot_id": lr.get("preferred_slot_id", ""),
                })
            else:
                det_scores = {cand_sid: structural_evals[cand_sid]["score"] for cand_sid in slot_order}
                # Deterministic preference excludes self-bias if another candidate has strictly higher score
                best_pref = max(slot_order, key=lambda c: (det_scores[c], -slot_order.index(c))) if slot_order else ""
                err_note = lr.get("_error") if isinstance(lr, dict) else None
                issues = list(structural_evals[sid]["issues"])
                if err_note:
                    issues.append(f"live_critique_fallback:{err_note}")
                s2_critiques[sid] = {
                    "reviewer_slot_id": sid,
                    "scores_by_slot": det_scores,
                    "preferred_slot_id": best_pref,
                    "issues": issues,
                    "strengths": list(structural_evals[sid]["strengths"]),
                    "source": "deterministic_fallback" if err_note else "deterministic_structural",
                    "model_used": str(s.get("model_used") or ""),
                    "latency_ms": 0,
                }
                s2_generations.append({
                    "stage": "S2_CROSS_CRITIQUE",
                    "slot_id": sid,
                    "model": str(s.get("model_used") or ""),
                    "latency_ms": 0,
                    "source": s2_critiques[sid]["source"],
                    "preferred_slot_id": best_pref,
                })

        # Phase S3: Genuine Pairwise Agreement & Weighted Borda Consensus Merge
        n_slots = len(slot_order)
        pair_sims = {}
        for i in range(n_slots):
            for j in range(i + 1, n_slots):
                si = slot_order[i]
                sj = slot_order[j]
                sim = _pairwise_proposal_similarity(proposals_by_slot[si], proposals_by_slot[sj])
                pair_sims[(si, sj)] = sim
                pair_sims[(sj, si)] = sim

        if n_slots >= 2:
            all_pair_vals = [pair_sims[(slot_order[i], slot_order[j])] for i in range(n_slots) for j in range(i + 1, n_slots)]
            mean_pairwise_sim = sum(all_pair_vals) / float(len(all_pair_vals))
        elif n_slots == 1:
            mean_pairwise_sim = 1.0
        else:
            mean_pairwise_sim = 0.0

        # Compute peer-only S2 scores & Borda rankings (excluding self-scoring to prevent self-bias)
        peer_scores_map = {}
        borda_scores_map = {sid: 0.0 for sid in slot_order}
        borda_counts_map = {sid: 0 for sid in slot_order}

        for critic_sid, critique in s2_critiques.items():
            smap = critique.get("scores_by_slot") or {}
            # Rank all candidates by this critic's scores (higher is better)
            ranked = sorted(slot_order, key=lambda c: (-float(smap.get(c, 0.0)), slot_order.index(c)))
            denom = float(max(1, n_slots - 1))
            # Handle ties with average Borda points
            idx_pos = 0
            while idx_pos < n_slots:
                val = float(smap.get(ranked[idx_pos], 0.0))
                end_pos = idx_pos
                while end_pos + 1 < n_slots and abs(float(smap.get(ranked[end_pos + 1], 0.0)) - val) < 1e-9:
                    end_pos += 1
                avg_rank = (idx_pos + end_pos) / 2.0
                pts = max(0.0, min(1.0, (denom - avg_rank) / denom)) if n_slots > 1 else 1.0
                for k in range(idx_pos, end_pos + 1):
                    cand_sid = ranked[k]
                    if cand_sid != critic_sid or n_slots == 1:
                        borda_scores_map[cand_sid] += pts
                        borda_counts_map[cand_sid] += 1
                idx_pos = end_pos + 1

        for sid in slot_order:
            other_scores = []
            for critic_sid, critique in s2_critiques.items():
                if critic_sid == sid and n_slots > 1:
                    continue
                smap = critique.get("scores_by_slot") or {}
                if sid in smap:
                    other_scores.append(float(smap[sid]))
            if other_scores:
                peer_scores_map[sid] = sum(other_scores) / float(len(other_scores))
            else:
                peer_scores_map[sid] = structural_evals[sid]["score"]

        mean_peer_score = (
            sum(peer_scores_map.values()) / float(len(peer_scores_map))
            if peer_scores_map
            else 0.0
        )

        # Genuine empirical agreement_score (0.0..1.0); naturally 1.0 when all 5 agree & are valid
        raw_agreement = 0.55 * mean_pairwise_sim + 0.45 * mean_peer_score
        if n_slots < 5:
            raw_agreement = raw_agreement * (float(n_slots) / 5.0)
        agreement_score = round(max(0.0, min(1.0, raw_agreement)), 4)

        # Composite score per slot & deterministic anti-last-write-wins anchor selection
        slot_scores = {}
        best_sid = ""
        best_key = None
        for idx, s in enumerate(slots):
            sid = str(s["slot_id"])
            prop = proposals_by_slot[sid]
            struct_sc = structural_evals[sid]["score"]
            peer_sc = peer_scores_map.get(sid, struct_sc)
            borda_sc = (
                borda_scores_map[sid] / float(borda_counts_map[sid])
                if borda_counts_map.get(sid, 0) > 0
                else struct_sc
            )
            if n_slots >= 2:
                align_vals = [pair_sims[(sid, other)] for other in slot_order if other != sid]
                align_sc = sum(align_vals) / float(len(align_vals))
            else:
                align_sc = 1.0
            conf_sc = _clamp_confidence(prop.get("confidence", 0.8))

            total_sc = round(
                0.40 * struct_sc
                + 0.25 * peer_sc
                + 0.15 * borda_sc
                + 0.15 * align_sc
                + 0.05 * conf_sc,
                6,
            )
            slot_scores[sid] = {
                "total_score": total_sc,
                "structural_score": round(struct_sc, 4),
                "peer_critique_score": round(peer_sc, 4),
                "borda_score": round(borda_sc, 4),
                "consensus_alignment": round(align_sc, 4),
                "vendor_confidence": round(conf_sc, 4),
                "issues": structural_evals[sid]["issues"],
            }
            # Higher total_sc wins; deterministic tie-break prefers earlier slot index (NOT last-write-wins)
            rank_key = (total_sc, -idx)
            if best_key is None or rank_key > best_key:
                best_key = rank_key
                best_sid = sid

        anchor = copy.deepcopy(proposals_by_slot.get(best_sid, {})) if best_sid else {}
        anchor_schema = copy.deepcopy(_get_proposal_schema(anchor) or {"type": "string"})

        # Enrich anchor: union consensus required keys supported by >= 3/5 slots that exist in properties
        if isinstance(anchor_schema, dict) and _schema_root_type(anchor_schema) == "object":
            anchor_props = anchor_schema.get("properties")
            if isinstance(anchor_props, dict) and anchor_props:
                req_votes = {}
                for sid in slot_order:
                    sc = _get_proposal_schema(proposals_by_slot[sid])
                    if isinstance(sc, dict) and isinstance(sc.get("required"), list):
                        for rk in set(str(x) for x in sc["required"] if str(x).strip()):
                            req_votes[rk] = req_votes.get(rk, 0) + 1
                existing_req = list(anchor_schema.get("required") or []) if isinstance(anchor_schema.get("required"), list) else []
                existing_set = set(existing_req)
                threshold = 3 if n_slots >= 5 else max(1, (n_slots + 1) // 2)
                for rk in sorted(req_votes.keys()):
                    if req_votes[rk] >= threshold and rk in anchor_props and rk not in existing_set:
                        existing_req.append(rk)
                        existing_set.add(rk)
                if existing_req:
                    anchor_schema["required"] = existing_req

        vendors = sorted({str(s.get("vendor", "")) for s in slots if s.get("vendor")})
        coverage = round(float(len(vendors)) / 5.0, 4)

        merged = {
            "field_id": field_id,
            "field_name": field_name,
            "example_output": copy.deepcopy(anchor.get("example_output")),
            "dynamic_prompt": str(anchor.get("dynamic_prompt") or ""),
            "depends_on": list(anchor.get("depends_on") or []) if isinstance(anchor.get("depends_on"), list) else [],
            "json_schema": anchor_schema,
            "rationale": str(anchor.get("rationale") or f"weighted_borda_consensus:{best_sid}"),
            "winning_slot_id": best_sid,
            "slot_scores": slot_scores,
            "s2_critiques": s2_critiques,
            "agreement_score": agreement_score,
            "pairwise_similarity": round(mean_pairwise_sim, 4),
            "vendor_coverage": coverage,
            "vendor_slots_received": n_slots,
            "vendors": vendors,
            "live_slots_count": live_slots_count,
            "live_vendors": sorted(live_vendors_set),
            "s1_generations": s1_generations,
            "s2_generations": s2_generations,
            "catalog_meta": catalog_meta,
            "defer_media": defer_media,
            "text_only": defer_media,
        }
        self.status = f"consensus_merged:{field_id}:winner={best_sid}:agreement={agreement_score}"
        return Data(data=merged)
'''


def build_c6_component_code() -> str:
    """Return the complete embedded Python source for C6_Consensus_Merge."""
    return C6_COMPONENT_CODE
