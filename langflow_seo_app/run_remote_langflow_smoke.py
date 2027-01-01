#!/usr/bin/env python3
"""Remote execution smoke test directly inside live langflow-v2 Cloud Run (/api/v1/run/{flow_id})."""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.deploy_to_langflow_v2 import DEFAULT_LANGFLOW_URL, _headers, _req

OUT_PATH = Path(__file__).resolve().parent / "output" / "remote_langflow_smoke.json"


def _extract_state(obj: Any) -> dict[str, Any]:
    """Recursively locate the final Data payload dict from a Langflow 1.14.1 /api/v1/run response."""
    best: dict[str, Any] = {}

    def _walk(x: Any) -> None:
        nonlocal best
        if isinstance(x, dict):
            if ("fields" in x and isinstance(x["fields"], dict)) or ("json_ld" in x and isinstance(x["json_ld"], dict)):
                f_len = len(x.get("fields") or {})
                b_len = len(best.get("fields") or {})
                if not best or f_len >= b_len:
                    best = x
            for v in x.values():
                _walk(v)
        elif isinstance(x, list):
            for it in x:
                _walk(it)
        elif isinstance(x, str) and x.startswith("{") and ("\"fields\"" in x or "\"json_ld\"" in x):
            try:
                _walk(json.loads(x))
            except Exception:
                pass

    _walk(obj)
    return best


def _find_flow_id(target: str, hdrs: dict[str, str], name_prefix: str) -> str:
    raw = _req(f"{target}/api/v1/flows/?limit=200", "GET", hdrs, timeout_s=180)
    flows = raw if isinstance(raw, list) else raw.get("flows", [])
    for f in flows:
        if isinstance(f, dict) and str(f.get("name") or "").startswith(name_prefix):
            return str(f["id"])
    raise RuntimeError(f"Flow starting with {name_prefix!r} not found on {target}")


def _create_ephemeral_api_key(target: str, hdrs: dict[str, str]) -> tuple[str, str]:
    resp = _req(f"{target}/api/v1/api_key/", "POST", hdrs, {"name": f"smoke-{int(time.time())}"}, timeout_s=60)
    return str(resp.get("id") or ""), str(resp.get("api_key") or "")


def _delete_ephemeral_api_key(target: str, hdrs: dict[str, str], key_id: str) -> None:
    if not key_id:
        return
    try:
        _req(f"{target}/api/v1/api_key/{key_id}", "DELETE", hdrs, None, timeout_s=30)
    except Exception:
        pass


def run_smoke(base_url: str | None = None) -> dict[str, Any]:
    target = (base_url or os.getenv("LANGFLOW_V2_URL") or DEFAULT_LANGFLOW_URL).strip().rstrip("/")
    hdrs = _headers(target)
    report: dict[str, Any] = {"target": target, "checks": []}

    # Langflow 1.14.1 /api/v1/run requires x-api-key (even with superuser JWT).
    key_id, api_key = "", ""
    run_hdrs = dict(hdrs)
    if "x-api-key" not in {k.lower() for k in run_hdrs}:
        key_id, api_key = _create_ephemeral_api_key(target, hdrs)
        if api_key:
            run_hdrs["x-api-key"] = api_key

    try:
        # 1) Live LLM execution inside langflow-v2: Flow 01 (Brief_Intake -> L1-905 -> L1-005 -> L1-902)
        f01_id = _find_flow_id(target, hdrs, "01 —")
        t0 = time.perf_counter()
        payload_01 = {
            "input_value": "smoke",
            "output_type": "any",
            "input_type": "any",
            "output_component": "L1_005",
            "tweaks": {
                "Brief_Intake": {
                    "webpage_kind": "Main Service & Pricing Page",
                    "keyword": "UK construction adjudication and contract advisory",
                    "location": "United Kingdom",
                    "site_base_url": "https://costsandcontracts.co.uk",
                    "brand_name": "Costs & Contracts",
                    "site_description": "Specialist UK construction adjudication and JCT 2016/2024 contract advisory.",
                    "topic": "adjudication support, JCT 2016/2024 contract audits, payment notice packs",
                    "desired_outcome": "Request a free confidential initial enquiry and written fee proposal",
                    "source_text": "JCT 2016/2024 and HGCRA 1996 advisory only. Quote-driven fixed-scope tiers.",
                    "engagement_flow_rule": "Initial confidential enquiry and written fee proposal are free before any paid Tier 1 work begins.",
                    "analysis_date": "2027-01-01",
                    "include_faq_schema": True,
                    "dry_run": False,
                }
            },
        }
        resp_01 = _req(f"{target}/api/v1/run/{f01_id}?stream=false", "POST", run_hdrs, payload_01, timeout_s=240)
        st_01 = _extract_state(resp_01)
        fields_01 = st_01.get("fields") or {}
        models_01 = st_01.get("model_used") or {}
        report["checks"].append(
            {
                "flow": "01_preparation_intake_and_dna",
                "flow_id": f01_id,
                "mode": "live_llm",
                "latency_s": round(time.perf_counter() - t0, 2),
                "http_ok": True,
                "fields_returned": sorted(fields_01.keys()),
                "models_used": models_01,
                "l1_905_present": bool(fields_01.get("L1-905")),
                "l1_005_present": bool(fields_01.get("L1-005")),
                "l1_902_present": bool(fields_01.get("L1-902")),
                "passed": bool(fields_01.get("L1-905") and fields_01.get("L1-005") and fields_01.get("L1-902")),
                "raw_keys": sorted(resp_01.keys()) if not fields_01 else [],
                "raw_outputs_preview": json.dumps(resp_01.get("outputs"))[:500] if not fields_01 else "",
            }
        )

        # 2) Deterministic node graph execution inside langflow-v2: Flow 06 (SchemaGraphNode -> L4-911)
        f06_id = _find_flow_id(target, hdrs, "06 —")
        t1 = time.perf_counter()
        payload_06 = {
            "input_value": "smoke-schema",
            "output_type": "any",
            "input_type": "any",
            "output_component": "L4_911",
            "tweaks": {
                "L4_910_Schema_Graph": {"include_faq_schema": True},
            },
        }
        resp_06 = _req(f"{target}/api/v1/run/{f06_id}?stream=false", "POST", run_hdrs, payload_06, timeout_s=180)
        st_06 = _extract_state(resp_06)
        report["checks"].append(
            {
                "flow": "06_schema_and_commerce",
                "flow_id": f06_id,
                "mode": "remote_graph",
                "latency_s": round(time.perf_counter() - t1, 2),
                "http_ok": True,
                "keys_returned": sorted(st_06.keys()),
                "fields_returned": sorted((st_06.get("fields") or {}).keys()),
                "passed": bool(st_06.get("json_ld") or st_06.get("fields")),
            }
        )
    finally:
        _delete_ephemeral_api_key(target, hdrs, key_id)

    report["all_passed"] = all(c["passed"] for c in report["checks"])
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main() -> int:
    try:
        rep = run_smoke()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:800]
        print(json.dumps({"status": "error", "http_status": exc.code, "body": body}, indent=2))
        return 2
    except Exception as exc:
        print(json.dumps({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, indent=2))
        return 1
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    return 0 if rep.get("all_passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
