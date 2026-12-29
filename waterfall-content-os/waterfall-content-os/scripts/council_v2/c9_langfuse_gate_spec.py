#!/usr/bin/env python3
"""
C9 Langfuse Self-Check & Promotion Gate Component Specification.

Exports `C9_COMPONENT_CODE` and `build_c9_component_code() -> str` containing
the embedded Python source for `WaterfallV2CouncilLangfuseGateNode`.

Key capabilities:
  - RFC 7617 Base64 Basic Auth header construction for Langfuse REST API
  - Multi-env Langfuse host & credential resolution
  - Valid `/api/public/ingestion` batch envelope (`trace-create`, `span-create`,
    S1/S2 `generation-create`, and all 5 contract `score-create` events) with
    partial batch error inspection
  - Automatic prompt upsert (`POST /api/public/v2/prompts`) on promotion and
    failure dataset recording (`POST /api/public/dataset-items`) on non-promotion
  - Quorum-gated live promotion (`dry_run=False`) vs deterministic simulation
    compatibility (`dry_run=True`)
  - Secondary `Message` output (`build_summary_message`) for Langflow terminal
    chat rendering with safe fallback stub when `Message` is absent in tests

Zero external dependencies (Python 3.12 stdlib + Langflow component imports).
Zero hardcoded URLs, secrets, or model literals.
"""

from __future__ import annotations

C9_COMPONENT_CODE = '''import base64
import copy
import datetime
import json
import os
import urllib.error
import urllib.request
import uuid
from langflow.custom import Component
from langflow.io import (
    BoolInput,
    DataInput,
    FloatInput,
    IntInput,
    Output,
    SecretStrInput,
    StrInput,
)
import langflow.schema as _lf_schema
from langflow.schema import Data


def _make_summary_message(text):
    msg_cls = getattr(_lf_schema, "Message", None)
    if msg_cls is not None:
        return msg_cls(text=str(text or ""))
    return Data(data={"text": str(text or "")})


_FORBIDDEN_MEDIA_KEYS = frozenset({
    "image_base64",
    "audio_base64",
    "video_base64",
    "media_bytes",
    "binary_media",
    "rendered_media_url",
    "signed_media_url",
    "mp3_bytes",
    "mp4_bytes",
    "wav_bytes",
    "image_bytes",
    "video_bytes",
    "audio_bytes",
    "rendered_asset_bytes",
})

_IMPROVEMENTS_DATASET_NAME = "waterfall_v2_5model_council_improvements"


def _utc_now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def _resolve_env_value(raw):
    text = str(raw or "").strip()
    if text.startswith("${") and text.endswith("}"):
        return os.environ.get(text[2:-1], "").strip()
    return text


def _resolve_langfuse_host(raw_host):
    candidates = [
        _resolve_env_value(raw_host),
        os.environ.get("LANGFUSE_HOST", "").strip(),
        os.environ.get("LANGFUSE_BASE_URL", "").strip(),
        os.environ.get("LANGFUSE_URL", "").strip(),
    ]
    for candidate in candidates:
        if candidate:
            return candidate.rstrip("/")
    return ""


def _resolve_langfuse_credentials(raw_pub, raw_sec):
    pub_key = _resolve_env_value(raw_pub) or os.environ.get("LANGFUSE_PUBLIC_KEY", "").strip()
    sec_key = _resolve_env_value(raw_sec) or os.environ.get("LANGFUSE_SECRET_KEY", "").strip()
    return pub_key, sec_key


def _build_basic_auth_header(pub_key, sec_key):
    token = base64.b64encode((str(pub_key) + ":" + str(sec_key)).encode("utf-8")).decode("ascii")
    return "Basic " + token


def _extract_level(package, field_id):
    for key in ("waterfall_level", "level"):
        val = package.get(key)
        if val is not None and str(val).strip() != "":
            try:
                return int(val)
            except (TypeError, ValueError):
                pass
    text = str(field_id or "").strip().upper()
    if text.startswith("L") and len(text) >= 2 and text[1].isdigit():
        return int(text[1])
    return 0


def _contains_forbidden_media(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k) in _FORBIDDEN_MEDIA_KEYS:
                return True
            if _contains_forbidden_media(v):
                return True
    elif isinstance(obj, list):
        for item in obj:
            if _contains_forbidden_media(item):
                return True
    elif isinstance(obj, str):
        lowered = obj.lower()
        if "data:audio/" in lowered or "data:video/" in lowered or "data:image/" in lowered:
            return True
    return False


def _http_post_json(url, auth_header, payload, timeout=30):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": auth_header,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            raw_body = resp.read().decode("utf-8", errors="replace")
            parsed = {}
            if raw_body.strip():
                try:
                    parsed = json.loads(raw_body)
                except Exception:
                    parsed = {"raw": raw_body[:300]}
            return {"ok": 200 <= int(status) < 300, "status": int(status), "data": parsed, "error": ""}
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            err_body = str(exc.reason or "")
        return {
            "ok": False,
            "status": int(getattr(exc, "code", 0) or 0),
            "data": {},
            "error": ("HTTP " + str(exc.code) + ": " + err_body).strip()[:240],
        }
    except Exception as exc:
        return {"ok": False, "status": 0, "data": {}, "error": str(exc)[:240]}


def _build_generation_events(trace_id, parent_span_id, ts, raw, package):
    events = []
    s1_gens = package.get("s1_generations") or raw.get("s1_generations") or []
    if isinstance(s1_gens, list):
        for idx, gen in enumerate(s1_gens):
            if not isinstance(gen, dict):
                continue
            slot_id = str(gen.get("slot_id") or ("slot_" + str(idx + 1)))
            model_name = str(gen.get("model") or gen.get("model_used") or "dry_run_deterministic")
            body = {
                "id": str(uuid.uuid4()),
                "traceId": trace_id,
                "parentObservationId": parent_span_id,
                "name": "council5.S1." + slot_id,
                "model": model_name,
                "input": gen.get("input") or {"slot_id": slot_id, "stage": "S1_INDEPENDENT_RESEARCH"},
                "output": gen.get("output") or {
                    "live_used": bool(gen.get("live_used", False)),
                    "vendor": gen.get("vendor") or "",
                },
                "startTime": str(gen.get("startTime") or ts),
                "endTime": str(gen.get("endTime") or ts),
                "metadata": {
                    "stage_id": "S1_INDEPENDENT_RESEARCH",
                    "slot_id": slot_id,
                    "vendor": str(gen.get("vendor") or ""),
                    "live_used": bool(gen.get("live_used", False)),
                    "latency_ms": gen.get("latency_ms"),
                },
            }
            events.append({
                "id": str(uuid.uuid4()),
                "type": "generation-create",
                "timestamp": ts,
                "body": body,
            })

    s2_gens = package.get("s2_generations") or raw.get("s2_generations") or []
    emitted_s2 = 0
    if isinstance(s2_gens, list):
        for idx, gen in enumerate(s2_gens):
            if not isinstance(gen, dict):
                continue
            critic_id = str(gen.get("critic_slot_id") or gen.get("slot_id") or ("critic_" + str(idx + 1)))
            model_name = str(gen.get("model") or gen.get("model_used") or "dry_run_deterministic")
            body = {
                "id": str(uuid.uuid4()),
                "traceId": trace_id,
                "parentObservationId": parent_span_id,
                "name": "council5.S2." + critic_id,
                "model": model_name,
                "input": gen.get("input") or {"critic_slot_id": critic_id, "stage": "S2_CROSS_CRITIQUE"},
                "output": gen.get("output") or gen.get("critique") or {},
                "startTime": str(gen.get("startTime") or ts),
                "endTime": str(gen.get("endTime") or ts),
                "metadata": {
                    "stage_id": "S2_CROSS_CRITIQUE",
                    "critic_slot_id": critic_id,
                    "live_used": bool(gen.get("live_used", False)),
                    "latency_ms": gen.get("latency_ms"),
                },
            }
            events.append({
                "id": str(uuid.uuid4()),
                "type": "generation-create",
                "timestamp": ts,
                "body": body,
            })
            emitted_s2 += 1

    if emitted_s2 == 0:
        s2_critiques = package.get("s2_critiques") or raw.get("s2_critiques")
        if isinstance(s2_critiques, dict):
            for critic_id, critique in s2_critiques.items():
                body = {
                    "id": str(uuid.uuid4()),
                    "traceId": trace_id,
                    "parentObservationId": parent_span_id,
                    "name": "council5.S2." + str(critic_id),
                    "model": str(
                        critique.get("model") or critique.get("model_used") or "deterministic_critic"
                    ) if isinstance(critique, dict) else "deterministic_critic",
                    "input": {"critic_slot_id": str(critic_id), "stage": "S2_CROSS_CRITIQUE"},
                    "output": critique if isinstance(critique, (dict, list, str, int, float, bool)) else str(critique),
                    "startTime": ts,
                    "endTime": ts,
                    "metadata": {"stage_id": "S2_CROSS_CRITIQUE", "critic_slot_id": str(critic_id)},
                }
                events.append({
                    "id": str(uuid.uuid4()),
                    "type": "generation-create",
                    "timestamp": ts,
                    "body": body,
                })
        elif isinstance(s2_critiques, list):
            for idx, critique in enumerate(s2_critiques):
                critic_id = (
                    str(critique.get("critic_slot_id") or critique.get("slot_id") or ("critic_" + str(idx + 1)))
                    if isinstance(critique, dict)
                    else ("critic_" + str(idx + 1))
                )
                body = {
                    "id": str(uuid.uuid4()),
                    "traceId": trace_id,
                    "parentObservationId": parent_span_id,
                    "name": "council5.S2." + critic_id,
                    "model": str(
                        critique.get("model") or critique.get("model_used") or "deterministic_critic"
                    ) if isinstance(critique, dict) else "deterministic_critic",
                    "input": {"critic_slot_id": critic_id, "stage": "S2_CROSS_CRITIQUE"},
                    "output": critique if isinstance(critique, (dict, list, str, int, float, bool)) else str(critique),
                    "startTime": ts,
                    "endTime": ts,
                    "metadata": {"stage_id": "S2_CROSS_CRITIQUE", "critic_slot_id": critic_id},
                }
                events.append({
                    "id": str(uuid.uuid4()),
                    "type": "generation-create",
                    "timestamp": ts,
                    "body": body,
                })
    return events


class WaterfallV2CouncilLangfuseGateNode(Component):
    display_name = "C9 - Langfuse Self-Check & Promote (S6)"
    description = (
        "Computes weighted self-check score, enforces live vendor quorum gate, "
        "ingests RFC 7617 batch traces/generations/scores to Langfuse, upserts "
        "promoted production prompts or logs failure dataset items, and renders "
        "a terminal summary Message (never fails)."
    )
    icon = "activity"
    name = "WaterfallV2CouncilLangfuseGateNode"

    inputs = [
        DataInput(name="repaired_package", display_name="Repaired Package", input_types=["Data"], required=True),
        StrInput(name="langfuse_host", display_name="Langfuse Host", value="${LANGFUSE_HOST}"),
        StrInput(
            name="langfuse_public_key",
            display_name="Langfuse Public Key",
            value="${LANGFUSE_PUBLIC_KEY}",
            required=False,
        ),
        SecretStrInput(
            name="langfuse_secret_key",
            display_name="Langfuse Secret Key",
            value="${LANGFUSE_SECRET_KEY}",
            required=False,
        ),
        BoolInput(name="dry_run", display_name="Dry Run", value=True),
        FloatInput(name="production_label_threshold", display_name="Promotion Threshold", value=0.9),
        IntInput(name="min_live_vendor_quorum", display_name="Min Live Vendor Quorum", value=3, advanced=True),
        BoolInput(name="defer_media", display_name="Defer Media (Text-Only Mode)", value=True),
    ]
    outputs = [
        Output(
            display_name="Self-Check & Promotion Record",
            name="selfcheck_and_promotion_record",
            method="selfcheck_and_promote",
        ),
    ]

    def _compute_and_log(self):
        raw = getattr(self.repaired_package, "data", None) or {}
        if not isinstance(raw, dict):
            raw = {}
        package = raw.get("agreement_package")
        if not isinstance(package, dict):
            package = {}
        remaining = list(raw.get("remaining_errors") or [])
        field_id = str(package.get("field_id") or raw.get("field_id") or "unknown_field")
        field_name = str(package.get("field_name") or raw.get("field_name") or field_id).strip()
        level = _extract_level(package, field_id)
        defer_media = bool(getattr(self, "defer_media", True))

        # Core structural checks
        schema_obj = package.get("json_schema")
        schema_valid = isinstance(schema_obj, dict) and bool(schema_obj.get("type"))
        if "schema_valid" in raw and not bool(raw.get("valid_after_repair", False)):
            schema_valid = schema_valid and bool(raw.get("schema_valid"))

        deps = package.get("depends_on")
        dag_valid = isinstance(deps, list)
        if "dag_valid" in raw and not bool(raw.get("valid_after_repair", False)):
            dag_valid = dag_valid and bool(raw.get("dag_valid"))

        dynamic_prompt = str(package.get("dynamic_prompt") or "")
        deps_list = deps if isinstance(deps, list) else []
        prompt_valid = (
            bool(dynamic_prompt.strip())
            and dynamic_prompt.count("{{") == dynamic_prompt.count("}}")
            and all(("{{row." + str(dep) + ".") in dynamic_prompt for dep in deps_list)
        )
        media_clean = (not _contains_forbidden_media(package)) if defer_media else True

        # Consensus & quorum telemetry
        raw_agreement = package.get("agreement_score")
        if raw_agreement is None:
            raw_agreement = raw.get("agreement_score", 0.0)
        try:
            agreement = max(0.0, min(1.0, float(raw_agreement or 0.0)))
        except (TypeError, ValueError):
            agreement = 0.0

        raw_slots_recv = package.get("vendor_slots_received")
        if raw_slots_recv is None:
            raw_slots_recv = raw.get("vendor_slots_received", 0)
        try:
            vendor_slots_received = max(0, int(raw_slots_recv or 0))
        except (TypeError, ValueError):
            vendor_slots_received = 0

        raw_coverage = package.get("vendor_coverage")
        if raw_coverage is None:
            raw_coverage = raw.get("vendor_coverage")
        if raw_coverage is None:
            vendor_coverage = min(1.0, float(vendor_slots_received) / 5.0) if vendor_slots_received else 0.0
        else:
            try:
                vendor_coverage = max(0.0, min(1.0, float(raw_coverage)))
            except (TypeError, ValueError):
                vendor_coverage = 0.0

        raw_live_count = package.get("live_slots_count")
        if raw_live_count is None:
            raw_live_count = raw.get("live_slots_count")
        if raw_live_count is None:
            s1_gens = package.get("s1_generations") or raw.get("s1_generations") or []
            if isinstance(s1_gens, list):
                raw_live_count = sum(1 for g in s1_gens if isinstance(g, dict) and bool(g.get("live_used", False)))
            else:
                raw_live_count = 0
        try:
            live_slots_count = max(0, int(raw_live_count or 0))
        except (TypeError, ValueError):
            live_slots_count = 0

        # Weighted self-check score
        weighted_base = (
            (0.35 if schema_valid else 0.0)
            + (0.25 if dag_valid else 0.0)
            + (0.15 if (prompt_valid and media_clean) else 0.0)
            + (0.25 * agreement)
        )
        selfcheck_score = max(0.0, min(1.0, round(weighted_base - (0.15 * len(remaining)), 4)))

        threshold = float(getattr(self, "production_label_threshold", 0.9))
        min_quorum = max(1, int(getattr(self, "min_live_vendor_quorum", 3)))
        is_dry_run = bool(getattr(self, "dry_run", True))
        live_quorum_met = bool(live_slots_count >= min_quorum)

        quorum_guard_triggered = False
        if is_dry_run:
            promotion_mode = "dry_run_simulation"
            promoted = bool(
                len(remaining) == 0
                and schema_valid
                and dag_valid
                and selfcheck_score >= threshold
            )
            promotion_label = "production_candidate" if promoted else "needs_review"
        else:
            promotion_mode = "live_quorum_gated"
            if not live_quorum_met:
                promoted = False
                promotion_label = "degraded_quorum_not_met"
                quorum_guard_triggered = True
            else:
                promoted = bool(
                    len(remaining) == 0
                    and schema_valid
                    and dag_valid
                    and prompt_valid
                    and media_clean
                    and selfcheck_score >= threshold
                    and agreement >= 0.8
                )
                promotion_label = "production_candidate" if promoted else "needs_review"

        trace_name = "council5.L" + str(level) + "." + field_id
        prompt_name = "waterfall_v2." + field_id + "." + field_name
        trace_id = str(uuid.uuid4())
        span_id = str(uuid.uuid4())
        ts = _utc_now_iso()
        repair_attempts = int(raw.get("repair_attempts") or 0)

        contract_scores = {
            "council_agreement_score": round(agreement, 4),
            "schema_validity_score": 1.0 if schema_valid else 0.0,
            "dag_validity_score": 1.0 if dag_valid else 0.0,
            "selfcheck_score": round(selfcheck_score, 4),
            "vendor_coverage_score": round(vendor_coverage, 4),
        }

        batch_events = [
            {
                "id": str(uuid.uuid4()),
                "type": "trace-create",
                "timestamp": ts,
                "body": {
                    "id": trace_id,
                    "timestamp": ts,
                    "name": trace_name,
                    "input": {
                        "field_id": field_id,
                        "field_name": field_name,
                        "level": level,
                        "prompt_name": prompt_name,
                    },
                    "output": {
                        "promoted": promoted,
                        "promotion_label": promotion_label,
                        "promotion_mode": promotion_mode,
                        "selfcheck_score": round(selfcheck_score, 4),
                        "agreement_score": round(agreement, 4),
                        "live_slots_count": live_slots_count,
                        "remaining_errors": remaining,
                    },
                    "metadata": {
                        "field_id": field_id,
                        "level": level,
                        "defer_media": defer_media,
                        "text_only": defer_media,
                        "live_slots_count": live_slots_count,
                        "min_live_vendor_quorum": min_quorum,
                        "live_quorum_met": live_quorum_met,
                        "repair_attempts": repair_attempts,
                    },
                    "tags": ["council5", "L" + str(level), promotion_label],
                },
            },
            {
                "id": str(uuid.uuid4()),
                "type": "span-create",
                "timestamp": ts,
                "body": {
                    "id": span_id,
                    "traceId": trace_id,
                    "name": "council5.6stage_execution_summary",
                    "startTime": ts,
                    "endTime": ts,
                    "input": {"field_id": field_id, "depends_on": deps_list},
                    "output": {
                        "promoted": promoted,
                        "promotion_label": promotion_label,
                        "selfcheck_score": round(selfcheck_score, 4),
                        "vendor_slots_received": vendor_slots_received,
                        "live_slots_count": live_slots_count,
                        "repair_attempts": repair_attempts,
                    },
                    "metadata": {
                        "stages": [
                            "S1_INDEPENDENT_RESEARCH",
                            "S2_CROSS_CRITIQUE",
                            "S3_CONSENSUS_MERGE",
                            "S4_SCHEMA_AND_DAG_AUDIT",
                            "S5_SELF_HEALING_REPAIR",
                            "S6_LANGFUSE_SELF_CHECK_PROMOTE",
                        ],
                        "winning_slot_id": str(package.get("winning_slot_id") or ""),
                        "repaired": bool(raw.get("repaired", False)),
                    },
                },
            },
        ]
        batch_events.extend(_build_generation_events(trace_id, span_id, ts, raw, package))
        for score_name, score_val in contract_scores.items():
            batch_events.append({
                "id": str(uuid.uuid4()),
                "type": "score-create",
                "timestamp": ts,
                "body": {
                    "id": str(uuid.uuid4()),
                    "traceId": trace_id,
                    "name": score_name,
                    "value": float(score_val),
                    "comment": "promotion_label=" + promotion_label + "; mode=" + promotion_mode,
                },
            })

        langfuse_logged = False
        langfuse_error = ""
        langfuse_ingestion_errors = []
        langfuse_prompt_upserted = False
        langfuse_dataset_item_recorded = False

        host = _resolve_langfuse_host(getattr(self, "langfuse_host", ""))
        pub_key, sec_key = _resolve_langfuse_credentials(
            getattr(self, "langfuse_public_key", ""),
            getattr(self, "langfuse_secret_key", ""),
        )

        if not is_dry_run and host and pub_key and sec_key:
            auth_header = _build_basic_auth_header(pub_key, sec_key)
            ingest_resp = _http_post_json(
                host + "/api/public/ingestion",
                auth_header,
                {"batch": batch_events},
                timeout=30,
            )
            if ingest_resp.get("ok"):
                resp_data = ingest_resp.get("data") or {}
                errs = resp_data.get("errors") if isinstance(resp_data, dict) else []
                if errs:
                    langfuse_ingestion_errors = list(errs)
                    langfuse_logged = False
                    langfuse_error = ("ingestion_partial_errors: " + json.dumps(errs))[:240]
                else:
                    langfuse_logged = True
            else:
                langfuse_error = str(ingest_resp.get("error") or "ingestion_failed")[:240]

            if promoted:
                prompt_payload = {
                    "name": prompt_name,
                    "type": "text",
                    "prompt": dynamic_prompt,
                    "config": {
                        "field_id": field_id,
                        "field_name": field_name,
                        "json_schema": schema_obj if isinstance(schema_obj, dict) else {},
                        "depends_on": deps_list,
                        "selfcheck_score": round(selfcheck_score, 4),
                        "agreement_score": round(agreement, 4),
                        "vendor_coverage_score": round(vendor_coverage, 4),
                    },
                    "labels": ["production"],
                }
                prompt_resp = _http_post_json(
                    host + "/api/public/v2/prompts",
                    auth_header,
                    prompt_payload,
                    timeout=30,
                )
                if prompt_resp.get("ok"):
                    langfuse_prompt_upserted = True
                elif not langfuse_error:
                    langfuse_error = ("prompt_upsert_failed: " + str(prompt_resp.get("error") or ""))[:240]
            else:
                _http_post_json(
                    host + "/api/public/v2/datasets",
                    auth_header,
                    {
                        "name": _IMPROVEMENTS_DATASET_NAME,
                        "description": "Non-promoted 5-model council outputs for self-improvement.",
                    },
                    timeout=20,
                )
                dataset_payload = {
                    "datasetName": _IMPROVEMENTS_DATASET_NAME,
                    "input": {
                        "field_id": field_id,
                        "field_name": field_name,
                        "level": level,
                        "depends_on": deps_list,
                    },
                    "expectedOutput": {
                        "promoted": True,
                        "min_selfcheck_score": threshold,
                        "min_live_vendor_quorum": min_quorum,
                        "remaining_errors": [],
                    },
                    "metadata": {
                        "promotion_label": promotion_label,
                        "promotion_mode": promotion_mode,
                        "selfcheck_score": round(selfcheck_score, 4),
                        "agreement_score": round(agreement, 4),
                        "live_slots_count": live_slots_count,
                        "remaining_errors": remaining,
                    },
                    "sourceTraceId": trace_id,
                }
                ds_resp = _http_post_json(
                    host + "/api/public/dataset-items",
                    auth_header,
                    dataset_payload,
                    timeout=30,
                )
                if ds_resp.get("ok"):
                    langfuse_dataset_item_recorded = True
                elif not langfuse_error:
                    langfuse_error = ("dataset_item_failed: " + str(ds_resp.get("error") or ""))[:240]

        never_fail_guard_triggered = bool(
            quorum_guard_triggered
            or langfuse_error != ""
            or len(remaining) > 0
        )

        safe_id = field_id.replace("-", "_")
        clean_pkg = {
            k: copy.deepcopy(v)
            for k, v in package.items()
            if k not in ("catalog_meta", "s1_generations", "s2_generations")
        }
        record = {
            "field_id": field_id,
            "field_name": field_name,
            "level": level,
            "selfcheck_score": round(selfcheck_score, 4),
            "promoted": promoted,
            "promotion_label": promotion_label,
            "promotion_mode": promotion_mode,
            "live_slots_count": live_slots_count,
            "min_live_vendor_quorum": min_quorum,
            "live_quorum_met": live_quorum_met,
            "trace_id": trace_id,
            "trace_name": trace_name,
            "prompt_name": prompt_name,
            "scores": {
                "schema_valid": 1.0 if schema_valid else 0.0,
                "dag_valid": 1.0 if dag_valid else 0.0,
                "prompt_valid": 1.0 if prompt_valid else 0.0,
                "media_clean": 1.0 if media_clean else 0.0,
                "agreement": round(agreement, 4),
                "selfcheck": round(selfcheck_score, 4),
                "council_agreement_score": contract_scores["council_agreement_score"],
                "schema_validity_score": contract_scores["schema_validity_score"],
                "dag_validity_score": contract_scores["dag_validity_score"],
                "selfcheck_score": contract_scores["selfcheck_score"],
                "vendor_coverage_score": contract_scores["vendor_coverage_score"],
            },
            "remaining_errors": remaining,
            "langfuse_dry_run": is_dry_run,
            "langfuse_logged": bool(langfuse_logged),
            "langfuse_error": langfuse_error,
            "langfuse_ingestion_errors": langfuse_ingestion_errors,
            "langfuse_prompt_upserted": bool(langfuse_prompt_upserted),
            "langfuse_dataset_item_recorded": bool(langfuse_dataset_item_recorded),
            "langfuse_batch_event_count": len(batch_events),
            "never_fail_guard_triggered": never_fail_guard_triggered,
            "defer_media": defer_media,
            "text_only": defer_media,
            "agreement_package": clean_pkg,
        }
        summary_lines = [
            "Council 5-Model Self-Check Summary",
            "field_id: " + str(record.get("field_id")),
            "level: L" + str(record.get("level")),
            "promoted: " + str(record.get("promoted")),
            "promotion_label: " + str(record.get("promotion_label")),
            "promotion_mode: " + str(record.get("promotion_mode")),
            "selfcheck_score: " + str(record.get("selfcheck_score")),
            "agreement_score: " + str((record.get("scores") or {}).get("council_agreement_score")),
            "vendor_coverage_score: " + str((record.get("scores") or {}).get("vendor_coverage_score")),
            "live_slots_count: " + str(record.get("live_slots_count")) + "/" + str(record.get("min_live_vendor_quorum")),
            "langfuse_logged: " + str(record.get("langfuse_logged")),
            "trace_name: " + str(record.get("trace_name")),
        ]
        if record.get("langfuse_error"):
            summary_lines.append("langfuse_error: " + str(record.get("langfuse_error")))
        if record.get("remaining_errors"):
            summary_lines.append("remaining_errors: " + ", ".join(str(e) for e in record.get("remaining_errors") or []))
        record["text"] = "\\n".join(summary_lines)
        self._last_promotion_record = record
        self.status = "promoted:" + safe_id if promoted else (promotion_label + ":" + safe_id)
        return record

    def selfcheck_and_promote(self) -> Data:
        record = self._compute_and_log()
        return Data(data=record)

    def build_summary_message(self):
        record = getattr(self, "_last_promotion_record", None)
        if not isinstance(record, dict):
            record = self._compute_and_log()
        return _make_summary_message(record.get("text", ""))
'''


def build_c9_component_code() -> str:
    """Return the embedded Python source for WaterfallV2CouncilLangfuseGateNode."""
    return C9_COMPONENT_CODE
