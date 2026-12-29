#!/usr/bin/env python3
"""Stateless Cloud-Run-timeout-safe wave orchestrator (Cloud Run Job / CLI driver).

Drives `GET /v2/jobs/wave-plan` -> `POST /v2/jobs/run-wave` (<=180s per wave) with
GCS `checkpoint_uri` persistence, followed by `POST /v2/assemble-deliverable`, avoiding
any in-process Cloud Run HTTP background threads or single-request 900s timeouts.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from typing import Any

_TOKEN_CACHE: dict[str, dict[str, Any]] = {}
_TOKEN_LOCK = threading.Lock()


def _normalize_audience(base_url: str | None) -> str:
    """Derive Cloud Run ID-token audience (scheme://host, no trailing slash or path) from base_url."""
    raw = str(base_url or "").strip().rstrip("/")
    if not raw:
        return ""
    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}".rstrip("/")
    return raw


def _identity_token(explicit_token: str | None = None, *, base_url: str | None = None) -> str:
    tok = (explicit_token or os.environ.get("WATERFALL_AUTH_TOKEN") or "").strip()
    if tok:
        return tok
    audience = _normalize_audience(base_url if base_url is not None else os.environ.get("SEO_WATERFALL_V2_URL", ""))
    now = time.monotonic()
    with _TOKEN_LOCK:
        cached = _TOKEN_CACHE.get(audience)
        if isinstance(cached, dict) and cached.get("token") and now < float(cached.get("expires_at", 0.0)):
            return str(cached["token"])
        meta_url = (
            "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity"
            "?audience=" + urllib.parse.quote(audience, safe="")
        )
        if os.environ.get("K_SERVICE") or os.environ.get("CLOUD_RUN_JOB"):
            try:
                req = urllib.request.Request(meta_url, headers={"Metadata-Flavor": "Google"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    fetched = resp.read().decode("utf-8").strip()
                    if fetched:
                        _TOKEN_CACHE[audience] = {"token": fetched, "expires_at": now + 1200.0}
                        return fetched
            except Exception:
                pass
        gcloud_bin = shutil.which("gcloud") or "gcloud"
        proc = subprocess.run(
            [gcloud_bin, "auth", "print-identity-token", "--quiet"],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        fetched = proc.stdout.strip()
        _TOKEN_CACHE[audience] = {"token": fetched, "expires_at": now + 1200.0}
        return fetched


def _http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    *,
    token: str = "",
    timeout_s: int = 300,
) -> dict[str, Any]:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_wave_job(
    base_url: str,
    intake: dict[str, Any],
    *,
    job_id: str,
    gcs_bucket: str,
    defer_media: bool = True,
    media_only: bool = False,
    dry_run: bool = False,
    max_llm_cols_per_wave: int = 4,
    upload_gcs: bool = True,
    gcs_prefix: str | None = None,
    use_council_deliberation: bool = False,
) -> dict[str, Any]:
    base = base_url.rstrip("/")
    archetype = str(intake.get("content_type") or "main_service_page")
    q = urllib.parse.urlencode(
        {
            "archetype_id": archetype,
            "max_llm_cols_per_wave": max_llm_cols_per_wave,
            "defer_media": "true" if defer_media else "false",
            "media_only": "true" if media_only else "false",
        }
    )
    tok = _identity_token(base_url=base)
    plan = _http_json("GET", f"{base}/v2/jobs/wave-plan?{q}", token=tok, timeout_s=60)
    waves = plan.get("waves") or []
    checkpoint_uri = f"gs://{gcs_bucket}/v3-jobs/{job_id}-checkpoint.json"
    t0 = time.monotonic()
    last_resp: dict[str, Any] = {}
    carried_ctx: dict[str, Any] | None = None
    seen_fields: dict[str, Any] = {}
    seen_meta: dict[str, Any] = {}

    for idx, w in enumerate(waves):
        tok = _identity_token(base_url=base)
        is_last = idx == len(waves) - 1
        body: dict[str, Any] = {
            **intake,
            "job_id": job_id,
            "stage_level": int(w["stage_level"]),
            "field_ids": list(w["field_ids"]),
            "checkpoint_uri": checkpoint_uri,
            "defer_media": defer_media,
            "media_only": media_only,
            "dry_run": dry_run,
            "use_batching": False,
            "use_council_deliberation": use_council_deliberation,
            "max_workers": 8,
            "max_repair_attempts": 1,
            "skip_completed": True,
            "final_wave": is_last,
        }
        if isinstance(carried_ctx, dict):
            body["row_context"] = carried_ctx
        w_t0 = time.monotonic()
        # Respect GCS 1-write/sec/object burst limit during rapid dry-run waves.
        if idx > 0 and dry_run:
            time.sleep(1.05)
        for attempt in range(4):
            try:
                tok = _identity_token(base_url=base)
                last_resp = _http_json("POST", f"{base}/v2/jobs/run-wave", body, token=tok, timeout_s=600)
                break
            except Exception as exc:
                msg = str(exc).lower()
                transient = (
                    "timed out" in msg
                    or isinstance(exc, TimeoutError)
                    or "503" in msg
                    or "429" in msg
                    or "502" in msg
                    or "504" in msg
                )
                if attempt < 3 and transient:
                    import random
                    backoff = 1.2 * (2 ** attempt) + random.uniform(0.05, 0.4)
                    print(
                        f"[{job_id}] transient error on {w['wave_id']} ({type(exc).__name__}: {exc}); "
                        f"retrying in {backoff:.1f}s...",
                        flush=True,
                    )
                    time.sleep(backoff)
                    continue
                raise
        # Enforce strict monotonic field union across waves; fail loudly if any field was dropped.
        resp_ctx = last_resp.get("row_context")
        if isinstance(resp_ctx, dict):
            resp_fields = dict(resp_ctx.get("fields") or {})
            dropped = sorted(set(seen_fields.keys()) - set(resp_fields.keys()))
            if dropped:
                raise RuntimeError(
                    f"[{job_id}] wave {idx + 1}/{len(waves)} ({w['wave_id']}) dropped prior fields: {dropped}"
                )
            seen_fields.update(resp_fields)
            seen_meta.update(resp_ctx.get("field_metadata") or {})
            resp_ctx["fields"] = dict(seen_fields)
            resp_ctx["field_metadata"] = dict(seen_meta)
            carried_ctx = resp_ctx
            last_resp["row_context"] = resp_ctx
            last_resp["completed_columns"] = len(seen_fields)
        dt = time.monotonic() - w_t0
        print(
            f"[{job_id}] wave {idx + 1}/{len(waves)} ({w['wave_id']}: {w['field_ids']}) -> "
            f"{last_resp.get('stage_status')} cols={last_resp.get('completed_columns')} ({dt:.1f}s)",
            flush=True,
        )
        if last_resp.get("stage_status") == "HARD_FAIL":
            break

    tok = _identity_token(base_url=base)
    row_ctx = last_resp.get("row_context") or {}
    asm = _http_json(
        "POST",
        f"{base}/v2/assemble-deliverable",
        {
            "state": row_ctx,
            "defer_media": defer_media,
            "upload_gcs": upload_gcs,
            "gcs_bucket": gcs_bucket,
            "gcs_prefix": gcs_prefix or f"v4-8-9-waves/{archetype}/{job_id}",
        },
        token=tok,
        timeout_s=120,
    )
    total_s = round(time.monotonic() - t0, 2)
    return {
        "job_id": job_id,
        "archetype_id": archetype,
        "wave_count": len(waves),
        "total_elapsed_s": total_s,
        "checkpoint_uri": checkpoint_uri,
        "completed_columns": last_resp.get("completed_columns"),
        "stage_status": last_resp.get("stage_status"),
        "masterpiece_score": last_resp.get("masterpiece_score") or row_ctx.get("masterpiece_score"),
        "summary": asm.get("summary"),
        "gcs_upload": asm.get("gcs_upload"),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Step Waterfall v4.8 waves via GCS checkpoints.")
    p.add_argument("--base-url", default=os.environ.get("SEO_WATERFALL_V2_URL", ""))
    p.add_argument("--gcs-bucket", default=os.environ.get("GCS_ASSETS_BUCKET", ""))
    p.add_argument("--job-id", required=True)
    p.add_argument("--content-type", default="main_service_page")
    p.add_argument("--keyword", required=True)
    p.add_argument("--location", default="Global")
    p.add_argument("--topic", default="")
    p.add_argument("--desired-outcome", default="")
    p.add_argument("--site-description", default="")
    p.add_argument("--site-url", default=os.environ.get("SITE_URL", ""))
    p.add_argument("--research-brief-path", default=os.environ.get("RESEARCH_BRIEF_PATH", ""))
    p.add_argument("--research-brief-sha256", default=os.environ.get("RESEARCH_BRIEF_SHA256", ""))
    p.add_argument("--first-party-evidence-json", default=os.environ.get("FIRST_PARTY_EVIDENCE_JSON", ""))
    p.add_argument("--first-party-evidence-file", default=os.environ.get("FIRST_PARTY_EVIDENCE_FILE", ""))
    p.add_argument(
        "--allow-pre-publish-no-gsc",
        action="store_true",
        default=str(os.environ.get("ALLOW_PRE_PUBLISH_NO_GSC", "")).strip().lower() in ("1", "true", "yes"),
        help="Allow honest PRE_PUBLISH_NO_GSC_HISTORY posture for brand-new/unconnected GSC properties.",
    )
    p.add_argument(
        "--defer-media",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Defer Stage L5 media generation (pass --no-defer-media to disable).",
    )
    p.add_argument("--media-only", action="store_true", default=False)
    p.add_argument("--dry-run", action="store_true", default=False)
    p.add_argument("--max-llm-cols-per-wave", type=int, default=4)
    return p


def main(argv: list[str] | None = None) -> int:
    p = build_parser()
    args = p.parse_args(argv)

    if not args.base_url or not args.gcs_bucket:
        p.error("--base-url (or SEO_WATERFALL_V2_URL) and --gcs-bucket (or GCS_ASSETS_BUCKET) are required.")

    initial_inputs: dict[str, Any] = {}
    if str(args.site_url or "").strip():
        initial_inputs["site_url"] = str(args.site_url).strip()
    if str(args.research_brief_path or "").strip():
        initial_inputs["research_brief_path"] = str(args.research_brief_path).strip()
    if str(args.research_brief_sha256 or "").strip():
        initial_inputs["research_brief_sha256"] = str(args.research_brief_sha256).strip()
    if args.allow_pre_publish_no_gsc:
        initial_inputs["allow_pre_publish_no_gsc"] = True
        initial_inputs["gsc_telemetry_status"] = "PRE_PUBLISH_NO_GSC_HISTORY"
    if str(args.first_party_evidence_file or "").strip():
        with open(str(args.first_party_evidence_file).strip(), encoding="utf-8-sig") as fh:
            initial_inputs["first_party_evidence"] = json.load(fh)
    elif str(args.first_party_evidence_json or "").strip():
        initial_inputs["first_party_evidence"] = json.loads(str(args.first_party_evidence_json).strip())

    intake_payload: dict[str, Any] = {
        "content_type": args.content_type,
        "keyword": args.keyword,
        "location": args.location,
        "topic": args.topic or args.keyword,
        "desired_outcome": args.desired_outcome,
        "site_description": args.site_description,
    }
    if initial_inputs:
        intake_payload["initial_inputs"] = initial_inputs

    res = run_wave_job(
        args.base_url,
        intake_payload,
        job_id=args.job_id,
        gcs_bucket=args.gcs_bucket,
        defer_media=False if args.media_only else args.defer_media,
        media_only=args.media_only,
        dry_run=args.dry_run,
        max_llm_cols_per_wave=args.max_llm_cols_per_wave,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("stage_status") != "HARD_FAIL" else 1


if __name__ == "__main__":
    sys.exit(main())
