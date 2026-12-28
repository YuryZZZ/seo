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

_TOKEN_CACHE: dict[str, Any] = {"token": "", "expires_at": 0.0}
_TOKEN_LOCK = threading.Lock()


def _identity_token(explicit_token: str | None = None) -> str:
    tok = (explicit_token or os.environ.get("WATERFALL_AUTH_TOKEN") or "").strip()
    if tok:
        return tok
    now = time.monotonic()
    with _TOKEN_LOCK:
        if _TOKEN_CACHE["token"] and now < _TOKEN_CACHE["expires_at"]:
            return str(_TOKEN_CACHE["token"])
        meta_url = (
            "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity"
            "?audience=" + urllib.parse.quote(os.environ.get("SEO_WATERFALL_V2_URL", ""), safe="")
        )
        if os.environ.get("K_SERVICE") or os.environ.get("CLOUD_RUN_JOB"):
            try:
                req = urllib.request.Request(meta_url, headers={"Metadata-Flavor": "Google"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    fetched = resp.read().decode("utf-8").strip()
                    if fetched:
                        _TOKEN_CACHE["token"] = fetched
                        _TOKEN_CACHE["expires_at"] = now + 1200.0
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
        _TOKEN_CACHE["token"] = fetched
        _TOKEN_CACHE["expires_at"] = now + 1200.0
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
    tok = _identity_token()
    plan = _http_json("GET", f"{base}/v2/jobs/wave-plan?{q}", token=tok, timeout_s=60)
    waves = plan.get("waves") or []
    checkpoint_uri = f"gs://{gcs_bucket}/v3-jobs/{job_id}-checkpoint.json"
    t0 = time.monotonic()
    last_resp: dict[str, Any] = {}

    for idx, w in enumerate(waves):
        tok = _identity_token()
        is_last = idx == len(waves) - 1
        body: dict[str, Any] = {
            **intake,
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
        w_t0 = time.monotonic()
        for attempt in range(2):
            try:
                tok = _identity_token()
                last_resp = _http_json("POST", f"{base}/v2/jobs/run-wave", body, token=tok, timeout_s=600)
                break
            except Exception as exc:
                if attempt == 0 and ("timed out" in str(exc).lower() or isinstance(exc, TimeoutError)):
                    print(f"[{job_id}] transient timeout on {w['wave_id']}, retrying via checkpoint...", flush=True)
                    time.sleep(2.0)
                    continue
                raise
        dt = time.monotonic() - w_t0
        print(
            f"[{job_id}] wave {idx + 1}/{len(waves)} ({w['wave_id']}: {w['field_ids']}) -> "
            f"{last_resp.get('stage_status')} cols={last_resp.get('completed_columns')} ({dt:.1f}s)",
            flush=True,
        )
        if last_resp.get("stage_status") == "HARD_FAIL":
            break

    tok = _identity_token()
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


def main(argv: list[str] | None = None) -> int:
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
    p.add_argument("--defer-media", action="store_true", default=True)
    p.add_argument("--media-only", action="store_true", default=False)
    p.add_argument("--dry-run", action="store_true", default=False)
    p.add_argument("--max-llm-cols-per-wave", type=int, default=4)
    args = p.parse_args(argv)

    if not args.base_url or not args.gcs_bucket:
        p.error("--base-url (or SEO_WATERFALL_V2_URL) and --gcs-bucket (or GCS_ASSETS_BUCKET) are required.")

    res = run_wave_job(
        args.base_url,
        {
            "content_type": args.content_type,
            "keyword": args.keyword,
            "location": args.location,
            "topic": args.topic or args.keyword,
            "desired_outcome": args.desired_outcome,
            "site_description": args.site_description,
        },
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
