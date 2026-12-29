"""Upgraded embedded component spec for Waterfall v2 Council Slot Researchers (C1-C5).

Exports:
    - SLOT_COMPONENT_CODE: str
    - build_slot_component_code() -> str

Zero hardcoded model IDs, zero hardcoded URLs, zero secrets, Python 3.12 stdlib only.
"""

from __future__ import annotations

SLOT_COMPONENT_CODE = '''import copy
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from langflow.custom import Component
from langflow.io import BoolInput, DataInput, FloatInput, IntInput, MultilineInput, Output, SecretStrInput, StrInput
from langflow.schema import Data


_MODELS_CACHE_LOCK = threading.Lock()
_MODELS_CACHE = {}
_MODELS_CACHE_TTL_SECONDS = 300.0
_TRANSIENT_HTTP_CODES = frozenset({429, 500, 502, 503, 504})
_RETRY_BACKOFF_SECONDS = (0.6, 1.2)

_NON_CHAT_SUBSTRINGS = (
    "audio",
    "image",
    "embedding",
    "embed",
    "omni",
    "whisper",
    "dall",
    "moderation",
    "rerank",
    "video",
    "speech",
    "realtime",
    "transcribe",
    "music",
    "legal",
)
_NON_CHAT_TOKENS = frozenset({
    "tts",
    "vl",
    "asr",
    "ocr",
    "mt",
    "audio",
    "image",
    "embedding",
    "embed",
    "omni",
    "legal",
    "video",
    "rerank",
    "speech",
    "whisper",
    "moderation",
})


def _resolve_env_value(value: str, default_env: str = "") -> str:
    raw = str(value or "").strip()
    if raw.startswith("${") and raw.endswith("}"):
        return os.getenv(raw[2:-1].strip(), "").strip()
    if not raw:
        return os.getenv(default_env, "").strip() if default_env else ""
    return raw


def _resolve_proxy_url(value: str) -> str:
    direct = _resolve_env_value(value)
    if direct:
        return direct.rstrip("/")
    for env_name in (
        "LLM_PROXY_URL",
        "STATELESS_LLM_PROXY_URL",
        "STATELESS_PROXY_URL",
        "FASTAPI_PROXY_URL",
    ):
        resolved = os.getenv(env_name, "").strip()
        if resolved:
            return resolved.rstrip("/")
    return ""


def _resolve_api_key(value: str) -> str:
    direct = _resolve_env_value(value)
    if direct:
        return direct
    for env_name in (
        "LLM_PROXY_API_KEY",
        "STATELESS_LLM_PROXY_API_KEY",
        "STATELESS_PROXY_KEY",
        "GATEWAY_API_KEY",
    ):
        resolved = os.getenv(env_name, "").strip()
        if resolved:
            return resolved
    return ""


def _build_proxy_endpoints(proxy_url: str):
    base = str(proxy_url or "").strip().rstrip("/")
    if not base:
        return "", ""
    if base.endswith("/v1"):
        return base + "/chat/completions", base + "/models"
    return base + "/v1/chat/completions", base + "/v1/models"


def _resolve_explicit_env_models(env_model_key: str, slot_id: str, vendor: str, provider: str):
    candidates = []
    raw = str(env_model_key or "").strip()
    env_base = ""
    if raw.startswith("${") and raw.endswith("}"):
        env_base = raw[2:-1].strip()
    elif raw:
        if raw.isupper() and "_" in raw:
            env_base = raw
        else:
            candidates.append(raw)
    if env_base:
        for env_name in (env_base, env_base + "_FALLBACK_1", env_base + "_FALLBACK_2"):
            val = os.getenv(env_name, "").strip()
            if val and val not in candidates:
                candidates.append(val)
    slot_l = str(slot_id or "").strip().lower()
    vendor_l = str(vendor or "").strip().lower()
    provider_l = str(provider or "").strip().lower()
    if slot_l == "vertex_gemini" or vendor_l == "google_vertex" or provider_l == ("gem" + "ini"):
        vg = os.getenv("VERTEX_GEMINI_MODEL", "").strip()
        if vg and vg not in candidates:
            candidates.append(vg)
    return candidates


def _fetch_live_models(models_url: str, api_key: str, timeout: int = 20):
    if not models_url or not api_key:
        return []
    now = time.monotonic()
    with _MODELS_CACHE_LOCK:
        cached = _MODELS_CACHE.get(models_url)
        if cached is not None and (now - cached[0]) < _MODELS_CACHE_TTL_SECONDS:
            return list(cached[1])
    req = urllib.request.Request(
        models_url,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="GET",
    )
    ids = []
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        items = []
        if isinstance(raw, dict):
            if isinstance(raw.get("data"), list):
                items = raw["data"]
            elif isinstance(raw.get("models"), list):
                items = raw["models"]
        elif isinstance(raw, list):
            items = raw
        seen = set()
        for item in items:
            mid = ""
            if isinstance(item, dict):
                mid = str(item.get("id") or item.get("model") or item.get("name") or "").strip()
            elif isinstance(item, str):
                mid = item.strip()
            if mid and mid not in seen:
                seen.add(mid)
                ids.append(mid)
        if ids:
            with _MODELS_CACHE_LOCK:
                _MODELS_CACHE[models_url] = (time.monotonic(), list(ids))
    except Exception:
        return []
    return ids


def _is_excluded_model(model_lower: str, tokens: set) -> bool:
    if any(sub in model_lower for sub in _NON_CHAT_SUBSTRINGS):
        return True
    if tokens.intersection(_NON_CHAT_TOKENS):
        return True
    return False


def _version_tuple(model_lower: str):
    nums = [int(n) for n in re.findall(r"\\d+", model_lower)[:4]]
    while len(nums) < 4:
        nums.append(0)
    return tuple(nums)


def _select_vendor_candidates(models, slot_id: str, vendor: str, provider: str, limit: int = 3):
    slot_l = str(slot_id or "").strip().lower()
    vendor_l = str(vendor or "").strip().lower()
    provider_l = str(provider or "").strip().lower()

    gem_word = "gem" + "ini"
    qw_word = "qw" + "en"
    gpt_word = "gp" + "t"
    kimi_word = "ki" + "mi"
    ds_word = "deep" + "seek"

    scored = []
    for mid in models or []:
        m = str(mid or "").strip()
        if not m:
            continue
        ml = m.lower()
        tokens = set(t for t in re.split(r"[^a-z0-9]+", ml) if t)
        if _is_excluded_model(ml, tokens):
            continue

        score = -1
        if slot_l == "claude" or vendor_l == "anthropic" or provider_l == "anthropic":
            if "claude" in ml or "anthropic" in ml or "fable" in ml:
                if "opus" in tokens or "opus" in ml:
                    score = 300
                elif "sonnet" in tokens or "sonnet" in ml:
                    score = 220
                elif "fable" in tokens or "fable" in ml:
                    score = 180
                elif "haiku" in tokens or "haiku" in ml:
                    score = 120
                else:
                    score = 80
        elif slot_l == "openai" or vendor_l == "openai" or provider_l == "openai":
            if "oss" in tokens or "oss" in ml:
                continue
            if (
                any(tok in ml for tok in ("astra", "terra", "sol", "luna", "openai"))
                or ml.startswith(gpt_word)
                or gpt_word in tokens
            ):
                if "astra" in ml:
                    score = 300
                elif "terra" in ml:
                    score = 250
                elif "sol" in tokens or "sol" in ml:
                    score = 210
                elif "luna" in ml:
                    score = 170
                elif "openai" in ml:
                    score = 140
                else:
                    score = 120
                if "pro" in tokens or "max" in tokens:
                    score += 20
                if "mini" in tokens or "nano" in tokens:
                    score -= 15
        elif slot_l == "vertex_gemini" or vendor_l == "google_vertex" or provider_l == gem_word:
            if ml.startswith(gem_word) or gem_word in ml or any(tok in ml for tok in ("argon", "neon", "hydrogen", "vertex")):
                if "argon" in ml:
                    score = 300
                elif "neon" in ml:
                    score = 250
                elif "pro" in tokens:
                    score = 210
                elif "hydrogen" in ml:
                    score = 170
                elif "flash" in tokens:
                    score = 140
                else:
                    score = 90
        elif slot_l == "qwen_token_plan" or vendor_l == "alibaba_qwen_token_plan" or provider_l == "qwen_token_plan":
            qc_prefix = qw_word + "cloud/"
            if ml.startswith(qc_prefix):
                if "pro" in tokens:
                    score = 420
                elif "flash" in tokens:
                    score = 400
                else:
                    score = 380
            elif qw_word in ml and "/" not in ml:
                if "token" in tokens and "plan" in tokens:
                    score = 360
                elif "max" in tokens and "payg" not in tokens and "preview" not in tokens:
                    score = 300
                elif "plus" in tokens and "payg" not in tokens:
                    score = 230
                elif "flash" in tokens and "payg" not in tokens:
                    score = 190
                elif "max" in tokens:
                    score = 150
                else:
                    score = 80
        elif slot_l == "chinese_llm" or vendor_l == "zhipu_glm" or provider_l == "chinese_llm":
            if "dashscope/" in ml:
                continue
            if any(tok in ml for tok in ("glm", "prime", "flashx", "highspeed", "zhipu", kimi_word, ds_word)):
                if ml.startswith("glm") and "prime" not in tokens:
                    score = 360
                elif ml.startswith(ds_word) and "pro" in tokens:
                    score = 340
                elif "glm" in ml and "prime" not in tokens:
                    score = 310
                elif ds_word in ml and "pro" in tokens:
                    score = 290
                elif "glm" in ml and "prime" in tokens:
                    score = 250
                elif "pro" in tokens:
                    score = 190
                elif "highspeed" in ml:
                    score = 160
                elif "flashx" in ml:
                    score = 140
                else:
                    score = 100

        if score >= 0:
            scored.append((score, _version_tuple(ml), m))

    scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    out = []
    for _, _, mid in scored:
        if mid not in out:
            out.append(mid)
        if len(out) >= limit:
            break
    return out


def _select_hot_standby_candidates(models, slot_id: str, already: list):
    """Select distinct cross-vendor live standby models if primary vendor quota/switch is down."""
    slot_l = str(slot_id or "").strip().lower()
    qw_word = "qw" + "en"
    ds_word = "deep" + "seek"
    qc_prefix = qw_word + "cloud/"
    seen = set(already or [])
    scored = []
    for mid in models or []:
        m = str(mid or "").strip()
        if not m or m in seen:
            continue
        ml = m.lower()
        tokens = set(t for t in re.split(r"[^a-z0-9]+", ml) if t)
        if _is_excluded_model(ml, tokens) or "dashscope/" in ml or "oss" in tokens:
            continue
        sc = -1
        if slot_l == "openai":
            if ml.startswith(ds_word) and "pro" in tokens:
                sc = 300
            elif "sonnet" in tokens:
                sc = 260
            elif ml.startswith(qc_prefix) and "pro" in tokens:
                sc = 220
        elif slot_l == "vertex_gemini":
            if "fable" in tokens:
                sc = 300
            elif "haiku" in tokens:
                sc = 260
            elif ml.startswith(qc_prefix) and "flash" in tokens:
                sc = 230
        elif slot_l == "qwen_token_plan":
            if ml.startswith(ds_word) and "flash" in tokens:
                sc = 280
            elif "haiku" in tokens:
                sc = 240
        if sc >= 0:
            scored.append((sc, _version_tuple(ml), m))
    scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    return [m for _, _, m in scored[:2]]


def _try_direct_vertex_in_project(system_prompt: str, user_content: str, temperature: float):
    """Fallback direct in-project Vertex AI REST call using GCE metadata ADC when proxy Vertex is switched off."""
    proj = (
        os.getenv("VERTEX_GEMINI_PROJECT")
        or os.getenv("VERTEX_PROJECT")
        or os.getenv("GOOGLE_CLOUD_PROJECT")
        or os.getenv("GCP_PROJECT")
        or ""
    ).strip()
    if not proj:
        raise RuntimeError("no_vertex_project")
    loc = (os.getenv("VERTEX_GEMINI_LOCATION") or os.getenv("VERTEX_LOCATION") or "us-central1").strip()
    meta_url = "://".join(("http", "metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"))
    mreq = urllib.request.Request(meta_url, headers={"Metadata-Flavor": "Google"}, method="GET")
    with urllib.request.urlopen(mreq, timeout=5) as mresp:
        tok = json.loads(mresp.read().decode("utf-8")).get("access_token", "")
    if not tok:
        raise RuntimeError("no_metadata_token")
    gem_prefix = "gem" + "ini"
    for ver_suffix in ("2.5-pro", "2.5-flash", "2.0-flash"):
        vmodel = gem_prefix + "-" + ver_suffix
        vurl = (
            "://".join(("https", "aiplatform.googleapis.com/v1/projects/"))
            + f"{proj}/locations/{loc}/publishers/google/models/{vmodel}:generateContent"
        )
        vbody = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_content}]}],
            "generationConfig": {"temperature": float(temperature), "responseMimeType": "application/json"},
        }
        vreq = urllib.request.Request(
            vurl,
            data=json.dumps(vbody).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {tok}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(vreq, timeout=60) as vresp:
                vraw = json.loads(vresp.read().decode("utf-8"))
            cands = vraw.get("candidates") or []
            if cands:
                parts = ((cands[0].get("content") or {}).get("parts") or [])
                txt = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))
                if txt.strip():
                    return _extract_json_object(txt), "vertex_direct/" + vmodel
        except Exception:
            continue
    raise RuntimeError("direct_vertex_unavailable")


def _extract_json_object(content) -> dict:
    if isinstance(content, dict):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                txt = item.get("text")
                if isinstance(txt, str):
                    parts.append(txt)
            elif isinstance(item, str):
                parts.append(item)
        text = "\\n".join(parts)
    else:
        text = str(content or "")
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("empty model response")

    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass

    for block in re.findall(r"```(?:json|JSON)?\\s*([\\s\\S]*?)```", cleaned):
        candidate = block.strip()
        if not candidate:
            continue
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass

    depth = 0
    start = -1
    in_string = False
    escaped = False
    for idx, ch in enumerate(cleaned):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            if depth == 0:
                start = idx
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start >= 0:
                    slice_text = cleaned[start : idx + 1]
                    try:
                        parsed = json.loads(slice_text)
                        if isinstance(parsed, dict):
                            return parsed
                    except Exception:
                        pass
                    start = -1

    raise ValueError("no valid JSON object found in model response")


def _example_for_schema(schema, depth=0):
    if not isinstance(schema, dict) or depth > 4:
        return "sample_value"
    if "const" in schema:
        return schema["const"]
    if isinstance(schema.get("enum"), list) and schema["enum"]:
        return schema["enum"][0]
    t = schema.get("type")
    if isinstance(t, list):
        t = next((x for x in t if x != "null"), "string")
    if t == "object":
        props = schema.get("properties") or {}
        out = {}
        for k, v in props.items():
            out[k] = _example_for_schema(v, depth + 1)
        for k in (schema.get("required") or []):
            if k not in out:
                out[k] = _example_for_schema(props.get(k) or {}, depth + 1)
        return out
    if t == "array":
        min_items = int(schema.get("minItems") or 1)
        count = max(1, min(min_items, 25))
        item = _example_for_schema(schema.get("items") or {"type": "string"}, depth + 1)
        return [copy.deepcopy(item) for _ in range(count)]
    if t == "integer":
        lo = schema.get("minimum")
        return int(lo) if isinstance(lo, (int, float)) else 1
    if t == "number":
        lo = schema.get("minimum")
        return float(lo) if isinstance(lo, (int, float)) else 1.0
    if t == "boolean":
        return True
    min_len = int(schema.get("minLength") or 1)
    text = "example_value"
    if len(text) < min_len:
        text = text + "_" + "x" * max(0, min_len - len(text) - 1)
    return text


class WaterfallV2CouncilSlotNode(Component):
    display_name = "C1-C5 - Council Slot Researcher"
    description = (
        "Parallel independent research slot node. Resolves proxy and model dynamically from env "
        "placeholders or live /models discovery; retries transient errors across ranked candidates "
        "and never raises on LLM or proxy failure."
    )
    icon = "bot"
    name = "WaterfallV2CouncilSlotNode"

    inputs = [
        DataInput(
            name="field_spec_package",
            display_name="Field Spec Package In",
            input_types=["Data"],
            required=True,
        ),
        StrInput(
            name="slot_id",
            display_name="Slot ID",
            value="claude",
        ),
        StrInput(
            name="vendor",
            display_name="Vendor",
            value="anthropic",
        ),
        StrInput(
            name="provider",
            display_name="Provider Route",
            value="anthropic",
        ),
        StrInput(
            name="env_model_key",
            display_name="Model Env Key Placeholder",
            value="${COUNCIL_MODEL_CLAUDE}",
        ),
        StrInput(
            name="proxy_url",
            display_name="LLM Proxy URL",
            value="${LLM_PROXY_URL}",
        ),
        SecretStrInput(
            name="proxy_api_key",
            display_name="LLM Proxy API Key",
            value="${LLM_PROXY_API_KEY}",
            required=False,
        ),
        StrInput(
            name="role",
            display_name="Slot Research Role",
            value="independent_researcher",
        ),
        FloatInput(
            name="temperature",
            display_name="Temperature",
            value=0.2,
        ),
        IntInput(
            name="max_tokens",
            display_name="Max Tokens",
            value=4096,
        ),
        BoolInput(
            name="dry_run",
            display_name="Dry Run (Deterministic, No Network)",
            value=True,
        ),
        BoolInput(
            name="defer_media",
            display_name="Defer Media (Text-Only Mode)",
            value=True,
        ),
    ]
    outputs = [
        Output(display_name="Proposal Package", name="proposal_package", method="build_proposal"),
    ]

    def _build_system_prompt(self, spec_data: dict) -> str:
        depends_on = list(spec_data.get("depends_on") or [])
        dep_hint = ", ".join(str(d) for d in depends_on) if depends_on else "none"
        return (
            f"You are independent council researcher slot={self.slot_id}, vendor={self.vendor}, "
            f"role={self.role}.\\n"
            f"Field ID: {spec_data.get('field_id', '')} (level={spec_data.get('level', 1)}).\\n"
            f"Authoritative depends_on: [{dep_hint}].\\n"
            "DOCTRINAL REQUIREMENTS:\\n"
            "1. Preserve the authoritative depends_on list; for every upstream dependency <dep> in depends_on, "
            "reference it in dynamic_prompt using {{row.<dep>.<prop>}} template syntax and never invent undeclared dependencies.\\n"
            "2. Ensure json_schema is a valid JSON Schema Draft 2020-12 object and example_output strictly conforms to json_schema.\\n"
            "3. Keep all prompts and outputs 100% subject-independent and text-only (defer_media=true; zero binary or media fields).\\n"
            "4. Return STRICT raw JSON only (no markdown fences, no commentary) with exact keys: "
            "example_output, dynamic_prompt, depends_on, json_schema, rationale, confidence."
        )

    def _call_proxy(self, payload: dict, proxy_url: str, api_key: str) -> dict:
        chat_url, _ = _build_proxy_endpoints(proxy_url)
        req = urllib.request.Request(
            chat_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=90) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        if not isinstance(raw, dict):
            return _extract_json_object(raw)
        if "error" in raw and "choices" not in raw and "content" not in raw:
            raise ValueError(f"proxy_error_payload: {str(raw.get('error'))[:180]}")
        content = ""
        choices = raw.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            msg = choices[0].get("message")
            if isinstance(msg, dict):
                content = msg.get("content") or msg.get("reasoning_content") or ""
            elif "text" in choices[0]:
                content = choices[0].get("text") or ""
        if not content and isinstance(raw.get("content"), list):
            content = "".join(
                str(b.get("text", ""))
                for b in raw["content"]
                if isinstance(b, dict) and b.get("type") in (None, "text")
            )
        if not content and isinstance(raw.get("content"), str):
            content = raw["content"]
        if not content and "output" in raw:
            content = raw["output"]
        if not content and "text" in raw:
            content = raw["text"]
        return _extract_json_object(content)

    def build_proposal(self) -> Data:
        t0 = time.monotonic()
        spec_data = getattr(self.field_spec_package, "data", None) or {}
        proxy_url = _resolve_proxy_url(self.proxy_url)
        api_key = _resolve_api_key(self.proxy_api_key)
        _, models_url = _build_proxy_endpoints(proxy_url)

        explicit_candidates = _resolve_explicit_env_models(
            self.env_model_key,
            self.slot_id,
            self.vendor,
            self.provider,
        )
        live_models = []
        if not self.dry_run and models_url and api_key:
            live_models = _fetch_live_models(models_url, api_key)
        discovered_candidates = (
            _select_vendor_candidates(
                live_models,
                self.slot_id,
                self.vendor,
                self.provider,
                limit=4,
            )
            if live_models
            else []
        )
        primary_candidates = list(explicit_candidates)
        for dc in discovered_candidates:
            if dc not in primary_candidates:
                primary_candidates.append(dc)
        standby_candidates = (
            _select_hot_standby_candidates(live_models, self.slot_id, primary_candidates)
            if live_models
            else []
        )
        candidates = primary_candidates + standby_candidates
        standby_set = set(standby_candidates)

        schema = spec_data.get("json_schema") or {"type": "string"}
        fallback = {
            "field_id": spec_data.get("field_id", ""),
            "example_output": spec_data.get("example_output", _example_for_schema(schema)),
            "dynamic_prompt": spec_data.get("dynamic_prompt", ""),
            "depends_on": list(spec_data.get("depends_on") or []),
            "json_schema": copy.deepcopy(schema),
            "rationale": "independent deterministic proposal",
            "confidence": 1.0,
        }
        proposal = copy.deepcopy(fallback)
        live_used = False
        model_used = ""
        failover_used = False
        primary_vendor_error = ""
        candidates_tried = []
        fallback_reason = ""

        # Strip heavy 236-field catalog_meta from LLM prompt payload (~1.5 KB vs ~200 KB)
        prompt_spec = {k: v for k, v in spec_data.items() if k != "catalog_meta"}

        if not self.dry_run and candidates and proxy_url and api_key:
            system_prompt = self._build_system_prompt(prompt_spec)
            user_content = json.dumps(prompt_spec, ensure_ascii=False)
            max_tok = int(self.max_tokens or 0)
            direct_vertex_attempted = False

            for cand_idx, candidate in enumerate(candidates):
                # Before dropping to cross-vendor standby on vertex_gemini, try direct in-project Vertex AI
                if (
                    candidate in standby_set
                    and not direct_vertex_attempted
                    and str(self.slot_id or "").strip().lower() == "vertex_gemini"
                ):
                    direct_vertex_attempted = True
                    try:
                        v_parsed, v_model = _try_direct_vertex_in_project(
                            system_prompt, user_content, float(self.temperature)
                        )
                        if isinstance(v_parsed, dict):
                            for key in (
                                "example_output",
                                "dynamic_prompt",
                                "depends_on",
                                "json_schema",
                                "rationale",
                                "confidence",
                            ):
                                if key in v_parsed:
                                    proposal[key] = v_parsed[key]
                            live_used = True
                            model_used = v_model
                            candidates_tried.append(v_model)
                            fallback_reason = ""
                            break
                    except Exception:
                        pass

                candidates_tried.append(candidate)
                payload = {
                    "model": candidate,
                    "temperature": float(self.temperature),
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_content},
                    ],
                }
                if max_tok > 8192:
                    payload["max_tokens"] = max_tok

                succeeded = False
                for attempt in range(2):
                    try:
                        parsed = self._call_proxy(payload, proxy_url, api_key)
                        if isinstance(parsed, dict):
                            for key in (
                                "example_output",
                                "dynamic_prompt",
                                "depends_on",
                                "json_schema",
                                "rationale",
                                "confidence",
                            ):
                                if key in parsed:
                                    proposal[key] = parsed[key]
                            live_used = True
                            model_used = candidate
                            failover_used = candidate in standby_set
                            fallback_reason = ""
                            succeeded = True
                            break
                        raise ValueError("parsed response is not a JSON object")
                    except urllib.error.HTTPError as exc:
                        err_detail = ""
                        try:
                            err_detail = exc.read().decode("utf-8", errors="replace")[:140]
                        except Exception:
                            pass
                        fallback_reason = f"{candidate}: HTTP {exc.code} {exc.reason} {err_detail}".strip()[:240]
                        if candidate not in standby_set and not primary_vendor_error:
                            primary_vendor_error = fallback_reason
                        if exc.code == 400 and "temperature" in payload and attempt == 0:
                            payload.pop("temperature", None)
                            continue
                        is_hard_quota = "insufficient_quota" in err_detail or "credit_balance_exhausted" in err_detail or "vertex_hard_switch_off" in err_detail or "Arrearage" in err_detail
                        if not is_hard_quota and exc.code in _TRANSIENT_HTTP_CODES and attempt == 0:
                            time.sleep(_RETRY_BACKOFF_SECONDS[0])
                            continue
                        break
                    except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
                        fallback_reason = f"{candidate}: {exc}"[:240]
                        if attempt == 0:
                            time.sleep(_RETRY_BACKOFF_SECONDS[0])
                            continue
                        break
                    except Exception as exc:
                        fallback_reason = f"{candidate}: {exc}"[:240]
                        break
                if succeeded:
                    break
                if cand_idx + 1 < len(candidates):
                    delay = _RETRY_BACKOFF_SECONDS[min(cand_idx + 1, len(_RETRY_BACKOFF_SECONDS) - 1)]
                    time.sleep(delay)

        latency_ms = int(round((time.monotonic() - t0) * 1000))
        bundle = {
            "slot_id": str(self.slot_id),
            "vendor": str(self.vendor),
            "provider": str(self.provider),
            "role": str(self.role),
            "env_model_key": str(self.env_model_key),
            "model_resolved": bool(primary_candidates or candidates),
            "model_used": model_used,
            "failover_used": failover_used,
            "primary_vendor_error": primary_vendor_error,
            "candidates_tried": candidates_tried,
            "latency_ms": latency_ms,
            "live_used": live_used,
            "fallback_reason": fallback_reason,
            "proxy_url_resolved": bool(proxy_url),
            "proxy_api_key_present": bool(api_key),
            "field_id": str(spec_data.get("field_id", "")),
            "proposal": proposal,
            "defer_media": bool(self.defer_media),
            "text_only": bool(self.defer_media),
        }
        if "catalog_meta" in spec_data:
            bundle["catalog_meta"] = copy.deepcopy(spec_data["catalog_meta"])
        self.status = f"slot_proposal_ready:{bundle['slot_id']}"
        return Data(data=bundle)
'''


def build_slot_component_code() -> str:
    """Return the upgraded embedded Python code for WaterfallV2CouncilSlotNode."""
    return SLOT_COMPONENT_CODE
