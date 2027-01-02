"""Per-column optimal LLM routing policy & optional Langfuse prompt registry sync."""
from __future__ import annotations

import base64
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from langflow_seo_app.shared.llm_client import assert_model_approved

DEFAULT_MODEL_ID = "deepseek-chat"
DEFAULT_FALLBACK_MODEL = "deepseek-reasoner"
DEFAULT_POLICY_PATH = Path(__file__).resolve().parents[1] / "config" / "optimal_routing_policy.json"
DEFAULT_PROMPT_CACHE_TTL_S = 300

_PROMPT_CACHE: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
_PROMPT_CACHE_LOCK = threading.Lock()


def clear_prompt_cache(name: str | None = None) -> None:
    """Clear cached Langfuse production prompts (all entries, or just those matching `name`)."""
    with _PROMPT_CACHE_LOCK:
        if name is None:
            _PROMPT_CACHE.clear()
        else:
            for key in [k for k in _PROMPT_CACHE if k[1] == name]:
                _PROMPT_CACHE.pop(key, None)


def _default_fallback(model_id: str) -> str:
    return DEFAULT_MODEL_ID if model_id == DEFAULT_FALLBACK_MODEL else DEFAULT_FALLBACK_MODEL


def _default_column_entry() -> dict[str, Any]:
    return {
        "model_id": DEFAULT_MODEL_ID,
        "fallback_model": DEFAULT_FALLBACK_MODEL,
        "prompt_variant": "baseline",
        "system_overlay": "",
        "prompt_overlay": "",
        "score": 0.0,
        "judge_model": "",
    }


def _validate_entry_models(entry: dict[str, Any]) -> dict[str, Any]:
    out = {**_default_column_entry(), **entry}
    out["model_id"] = assert_model_approved(str(out.get("model_id") or DEFAULT_MODEL_ID))
    fb = str(out.get("fallback_model") or _default_fallback(out["model_id"])).strip()
    out["fallback_model"] = assert_model_approved(fb)
    jm = str(out.get("judge_model") or "").strip()
    out["judge_model"] = assert_model_approved(jm) if jm else ""
    out["prompt_variant"] = str(out.get("prompt_variant") or "baseline")
    out["system_overlay"] = str(out.get("system_overlay") or "")
    out["prompt_overlay"] = str(out.get("prompt_overlay") or "")
    out["score"] = round(float(out.get("score") or 0.0), 4)
    return out


def _empty_policy() -> dict[str, Any]:
    return {
        "version": 1,
        "updated_at": "",
        "defaults": _default_column_entry(),
        "columns": {},
    }


def load_routing_policy(path: Path | None = None) -> dict[str, Any]:
    """Load the routing policy JSON from disk, falling back cleanly if missing or unreadable."""
    target = Path(path) if path is not None else DEFAULT_POLICY_PATH
    if not target.is_file():
        return _empty_policy()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _empty_policy()
    if not isinstance(raw, dict):
        return _empty_policy()
    policy = _empty_policy()
    policy["version"] = int(raw.get("version") or 1)
    policy["updated_at"] = str(raw.get("updated_at") or "")
    if isinstance(raw.get("defaults"), dict):
        policy["defaults"] = _validate_entry_models(raw["defaults"])
    cols = raw.get("columns") if isinstance(raw.get("columns"), dict) else {}
    policy["columns"] = {str(fid): _validate_entry_models(col) for fid, col in cols.items() if isinstance(col, dict)}
    return policy


def get_column_policy(field_id: str, path: Path | None = None) -> dict[str, Any]:
    """Return validated routing policy and prompt overlays for a column (safe defaults if absent)."""
    policy = load_routing_policy(path)
    defaults = _validate_entry_models(policy.get("defaults") or {})
    col = (policy.get("columns") or {}).get(str(field_id))
    if not isinstance(col, dict):
        return defaults
    return _validate_entry_models({**defaults, **col})


def save_routing_policy(policy_dict: dict[str, Any], path: Path | None = None) -> Path:
    """Validate every model in policy_dict via assert_model_approved() and persist to JSON."""
    if not isinstance(policy_dict, dict):
        raise ValueError("policy_dict must be a dict")
    target = Path(path) if path is not None else DEFAULT_POLICY_PATH
    defaults_raw = policy_dict.get("defaults") if isinstance(policy_dict.get("defaults"), dict) else {}
    if "columns" in policy_dict:
        raw_cols = policy_dict.get("columns") or {}
    else:
        raw_cols = {k: v for k, v in policy_dict.items() if isinstance(v, dict) and k not in ("defaults",)}
    validated_cols = {
        str(fid): _validate_entry_models(col)
        for fid, col in sorted(raw_cols.items())
        if isinstance(col, dict)
    }
    normalized = {
        "version": int(policy_dict.get("version") or 1),
        "updated_at": str(policy_dict.get("updated_at") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())),
        "defaults": _validate_entry_models(defaults_raw),
        "columns": validated_cols,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(normalized, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def promote_winners_to_policy(
    report: dict[str, Any],
    existing_path: Path | None = None,
    only_if_better: bool = False,
) -> dict[str, Any]:
    """Promote passing non-disqualified benchmark winners into optimal_routing_policy.json."""
    target = Path(existing_path) if existing_path is not None else DEFAULT_POLICY_PATH
    policy = load_routing_policy(target)
    columns = dict(policy.get("columns") or {})
    variant_rules = report.get("variant_rules") if isinstance(report.get("variant_rules"), dict) else {}

    winners = report.get("winners") if isinstance(report.get("winners"), dict) else {}
    if not winners and isinstance(report.get("leaderboard"), dict):
        winners = {
            fid: arms[0]
            for fid, arms in report["leaderboard"].items()
            if isinstance(arms, list) and arms and isinstance(arms[0], dict)
        }

    promoted: list[str] = []
    skipped: list[dict[str, Any]] = []
    for fid, w in winners.items():
        if not isinstance(w, dict):
            skipped.append({"field_id": str(fid), "reason": "invalid_winner_entry"})
            continue
        disq = bool(w.get("disqualified"))
        score = float(w.get("overall_score") or 0.0)
        if disq or score <= 0.0:
            skipped.append(
                {
                    "field_id": str(fid),
                    "reason": "disqualified_or_zero_score",
                    "disqualified": disq,
                    "overall_score": score,
                }
            )
            continue
        existing = columns.get(str(fid))
        if only_if_better and isinstance(existing, dict):
            existing_score = round(float(existing.get("score") or 0.0), 4)
            if round(score, 4) < existing_score:
                skipped.append(
                    {
                        "field_id": str(fid),
                        "reason": "score_below_existing_winner",
                        "existing_score": existing_score,
                        "overall_score": round(score, 4),
                    }
                )
                continue
        model_id = assert_model_approved(str(w.get("model_id") or ""))
        fallback_model = assert_model_approved(str(w.get("fallback_model") or _default_fallback(model_id)))
        jm_raw = str(w.get("judge_model") or "").strip()
        judge_model = assert_model_approved(jm_raw) if jm_raw else ""
        variant = str(w.get("prompt_variant") or "baseline")
        prompt_overlay = str(w.get("prompt_overlay") or variant_rules.get(variant) or "")
        system_overlay = str(w.get("system_overlay") or "")
        entry: dict[str, Any] = {
            "model_id": model_id,
            "fallback_model": fallback_model,
            "prompt_variant": variant,
            "system_overlay": system_overlay,
            "prompt_overlay": prompt_overlay,
            "score": round(score, 4),
            "judge_model": judge_model,
        }
        if w.get("latency_s") is not None:
            entry["latency_s"] = float(w["latency_s"])
        columns[str(fid)] = _validate_entry_models(entry)
        if w.get("latency_s") is not None:
            columns[str(fid)]["latency_s"] = float(w["latency_s"])
        promoted.append(str(fid))

    policy["columns"] = columns
    policy["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    saved_path = save_routing_policy(policy, target)
    return {
        "policy_path": str(saved_path),
        "promoted": promoted,
        "skipped": skipped,
        "columns": columns,
    }


def _langfuse_creds() -> tuple[str, str, str]:
    host = (os.getenv("SEO_LANGFUSE_HOST") or os.getenv("LANGFUSE_HOST") or "").strip().rstrip("/")
    pk = (os.getenv("SEO_LANGFUSE_PUBLIC_KEY") or os.getenv("LANGFUSE_PUBLIC_KEY") or "").strip()
    sk = (os.getenv("SEO_LANGFUSE_SECRET_KEY") or os.getenv("LANGFUSE_SECRET_KEY") or "").strip()
    return host, pk, sk


def _langfuse_auth_header(pk: str, sk: str) -> str:
    return "Basic " + base64.b64encode(f"{pk}:{sk}".encode("utf-8")).decode("ascii")


def push_prompt_to_langfuse(
    name: str,
    prompt: str,
    labels: tuple[str, ...] | list[str] = ("production",),
    *,
    config: dict[str, Any] | None = None,
    tags: list[str] | None = None,
    timeout_s: int = 15,
) -> dict[str, Any]:
    """Push a prompt version to Langfuse `/api/public/v2/prompts` without printing secrets."""
    clear_prompt_cache(name)
    host, pk, sk = _langfuse_creds()
    if not (host and pk and sk):
        return {"synced": False, "name": name, "reason": "langfuse_creds_missing", "http_status": None}
    payload: dict[str, Any] = {
        "name": name,
        "prompt": str(prompt),
        "type": "text",
        "labels": list(labels),
    }
    if config:
        payload["config"] = config
    if tags:
        payload["tags"] = tags
    req = urllib.request.Request(
        f"{host}/api/public/v2/prompts",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": _langfuse_auth_header(pk, sk), "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw) if raw.strip() else {}
            return {
                "synced": 200 <= resp.status < 300,
                "name": name,
                "http_status": resp.status,
                "version": data.get("version") if isinstance(data, dict) else None,
                "labels": list(labels),
            }
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            err_body = str(exc.reason or "")
        return {"synced": False, "name": name, "http_status": exc.code, "error": err_body}
    except Exception as exc:
        return {"synced": False, "name": name, "http_status": None, "error": f"{type(exc).__name__}: {exc}"}


def fetch_production_prompt(
    name: str,
    *,
    policy_path: Path | None = None,
    timeout_s: int = 15,
    use_cache: bool = True,
    ttl_s: float = DEFAULT_PROMPT_CACHE_TTL_S,
) -> dict[str, Any]:
    """Fetch production prompt from Langfuse `/api/public/v2/prompts`, falling back safely to local JSON."""
    host, pk, sk = _langfuse_creds()
    http_status: int | None = None
    reason = "langfuse_creds_missing"
    if host and pk and sk:
        cache_key = (host, name)
        if use_cache and ttl_s > 0:
            with _PROMPT_CACHE_LOCK:
                cached = _PROMPT_CACHE.get(cache_key)
                if cached is not None:
                    expires_at, payload = cached
                    if time.monotonic() < expires_at:
                        return {**payload, "labels": list(payload.get("labels") or ["production"])}
                    _PROMPT_CACHE.pop(cache_key, None)

        encoded = urllib.parse.quote(name, safe="")
        url = f"{host}/api/public/v2/prompts/{encoded}?label=production"
        req = urllib.request.Request(
            url,
            headers={"Authorization": _langfuse_auth_header(pk, sk), "Accept": "application/json"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                http_status = resp.status
                data = json.loads(resp.read().decode("utf-8"))
                prompt_val = data.get("prompt") if isinstance(data, dict) else None
                if prompt_val and str(prompt_val).strip():
                    result = {
                        "found": True,
                        "source": "langfuse",
                        "name": name,
                        "prompt": prompt_val,
                        "version": data.get("version"),
                        "labels": data.get("labels", ["production"]),
                        "http_status": http_status,
                    }
                    if use_cache and ttl_s > 0:
                        with _PROMPT_CACHE_LOCK:
                            _PROMPT_CACHE[cache_key] = (
                                time.monotonic() + float(ttl_s),
                                {**result, "labels": list(result.get("labels") or ["production"])},
                            )
                    return result
                reason = "langfuse_empty_prompt"
        except urllib.error.HTTPError as exc:
            http_status = exc.code
            reason = f"http_{exc.code}"
        except Exception as exc:
            reason = f"{type(exc).__name__}: {exc}"

    policy = load_routing_policy(policy_path)
    cols = policy.get("columns") or {}
    candidates = [name]
    for prefix in ("seo-", "seo_"):
        if name.startswith(prefix):
            candidates.append(name[len(prefix):])
    for cand in candidates:
        col = cols.get(cand)
        if isinstance(col, dict):
            return {
                "found": True,
                "source": "local_json",
                "name": name,
                "field_id": cand,
                "prompt": col.get("prompt_overlay") or col.get("system_overlay") or "",
                "system_overlay": col.get("system_overlay", ""),
                "prompt_variant": col.get("prompt_variant", "baseline"),
                "model_id": col.get("model_id", DEFAULT_MODEL_ID),
                "http_status": http_status,
                "fallback_reason": reason,
            }
    return {
        "found": False,
        "source": "local_json",
        "name": name,
        "prompt": "",
        "http_status": http_status,
        "fallback_reason": reason,
    }


def resolve_live_column_policy(
    field_id: str,
    *,
    use_langfuse: bool = True,
    policy_path: Path | None = None,
    ttl_s: float = DEFAULT_PROMPT_CACHE_TTL_S,
) -> dict[str, Any]:
    """Resolve column policy with optional cached Langfuse production prompt overlay override."""
    base = dict(get_column_policy(field_id, path=policy_path))
    if not use_langfuse:
        base["prompt_source"] = "local_json"
        base["fallback_reason"] = "langfuse_disabled"
        return base

    host, pk, sk = _langfuse_creds()
    if not (host and pk and sk):
        base["prompt_source"] = "local_json"
        base["fallback_reason"] = "langfuse_creds_missing"
        return base

    try:
        lf_res = fetch_production_prompt(
            f"seo-{field_id}",
            policy_path=policy_path,
            use_cache=True,
            ttl_s=ttl_s,
        )
    except Exception as exc:
        base["prompt_source"] = "local_json"
        base["fallback_reason"] = f"{type(exc).__name__}: {exc}"
        return base

    if isinstance(lf_res, dict) and lf_res.get("source") == "langfuse" and str(lf_res.get("prompt") or "").strip():
        base["prompt_overlay"] = str(lf_res["prompt"])
        base["prompt_source"] = "langfuse"
        base["langfuse_prompt_version"] = lf_res.get("version")
        return base

    base["prompt_source"] = "local_json"
    base["fallback_reason"] = str((lf_res or {}).get("fallback_reason") or "langfuse_unavailable")
    return base
