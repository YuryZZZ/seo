#!/usr/bin/env python3
"""Upsert all 10 domain-grouped Langflow 1.14.1 flows to live langflow-v2 (Cloud Run)."""
from __future__ import annotations

import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

FLOWS_DIR = Path(__file__).resolve().parent / "flows"
DEFAULT_LANGFLOW_URL = "https://langflow-v2-lbrrkcqwvq-uc.a.run.app"
GCP_PROJECT = "leadenrich-a2b9d"
GCP_REGION = "us-central1"
GCP_SERVICE = "langflow-v2"


def _gcloud_bin() -> str:
    return "gcloud.cmd" if os.name == "nt" else "gcloud"


def _oidc_token() -> str:
    try:
        return subprocess.check_output(
            [_gcloud_bin(), "auth", "print-identity-token", "--quiet"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return ""


def _read_langflow_superuser_creds() -> tuple[str, str]:
    user = os.getenv("LANGFLOW_V2_SUPERUSER", "").strip()
    pw = os.getenv("LANGFLOW_V2_SUPERUSER_PASSWORD", "").strip()
    if user and pw:
        return user, pw
    raw = subprocess.check_output(
        [
            _gcloud_bin(), "run", "services", "describe", GCP_SERVICE,
            f"--project={GCP_PROJECT}", f"--region={GCP_REGION}",
            "--format=json(spec.template.spec.containers[0].env)", "--quiet",
        ],
        text=True,
        stderr=subprocess.DEVNULL,
    )
    envs = json.loads(raw)["spec"]["template"]["spec"]["containers"][0].get("env") or []
    env_map = {str(e.get("name")): str(e.get("value") or "") for e in envs if isinstance(e, dict) and "value" in e}
    return env_map.get("LANGFLOW_SUPERUSER", "").strip(), env_map.get("LANGFLOW_SUPERUSER_PASSWORD", "").strip()


def _login_langflow_jwt(base_url: str, oidc_tok: str) -> str:
    user, pw = _read_langflow_superuser_creds()
    if not (user and pw):
        return ""
    hdrs = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
    if oidc_tok:
        hdrs["Authorization"] = f"Bearer {oidc_tok}"
    body = urllib.parse.urlencode({"username": user, "password": pw}).encode("utf-8")
    req = urllib.request.Request(f"{base_url}/api/v1/login", data=body, headers=hdrs, method="POST")
    with urllib.request.urlopen(req, timeout=240) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return str(payload.get("access_token") or "").strip()


def _headers(base_url: str) -> dict[str, str]:
    hdrs = {"Content-Type": "application/json", "Accept": "application/json"}
    oidc_tok = _oidc_token() if ".run.app" in base_url else ""
    api_key = os.getenv("LANGFLOW_V2_API_KEY", "").strip()
    if api_key:
        if oidc_tok:
            hdrs["X-Serverless-Authorization"] = f"Bearer {oidc_tok}"
        hdrs["x-api-key"] = api_key
        return hdrs
    lf_jwt = _login_langflow_jwt(base_url, oidc_tok)
    if lf_jwt:
        # Cloud Run strips X-Serverless-Authorization for IAM and forwards Authorization to Langflow
        if oidc_tok:
            hdrs["X-Serverless-Authorization"] = f"Bearer {oidc_tok}"
        hdrs["Authorization"] = f"Bearer {lf_jwt}"
        hdrs["Cookie"] = f"access_token_lf={lf_jwt}"
    elif oidc_tok:
        hdrs["Authorization"] = f"Bearer {oidc_tok}"
    return hdrs


def _req(url: str, method: str, hdrs: dict[str, str], payload: dict[str, Any] | None = None, timeout_s: int = 120) -> Any:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw.strip() else {}


def deploy_all_flows(base_url: str | None = None) -> list[dict[str, Any]]:
    target = (base_url or os.getenv("LANGFLOW_V2_URL") or DEFAULT_LANGFLOW_URL).strip().rstrip("/")
    hdrs = _headers(target)
    existing_raw = _req(f"{target}/api/v1/flows/?limit=200", "GET", hdrs)
    existing_list = existing_raw if isinstance(existing_raw, list) else existing_raw.get("flows", [])
    existing_by_name = {str(f.get("name")): str(f.get("id")) for f in existing_list if isinstance(f, dict) and f.get("name")}

    results: list[dict[str, Any]] = []
    for fpath in sorted(FLOWS_DIR.glob("[0-9][0-9]_*.json")):
        if fpath.name.startswith("00_"):
            continue
        flow_obj = json.loads(fpath.read_text(encoding="utf-8"))
        name = str(flow_obj["name"])
        if name in existing_by_name:
            fid = existing_by_name[name]
            resp = _req(f"{target}/api/v1/flows/{fid}", "PATCH", hdrs, flow_obj)
            action = "updated"
        else:
            resp = _req(f"{target}/api/v1/flows/", "POST", hdrs, flow_obj)
            fid = str(resp.get("id") or "")
            action = "created"
        results.append(
            {
                "flow_name": name,
                "flow_id": fid,
                "action": action,
                "node_count": len(flow_obj["data"]["nodes"]),
                "edge_count": len(flow_obj["data"]["edges"]),
            }
        )
    return results


def main() -> int:
    try:
        res = deploy_all_flows()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        print(json.dumps({"status": "error", "http_status": exc.code, "body": body}, indent=2))
        return 2
    except Exception as exc:
        print(json.dumps({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, indent=2))
        return 1
    print(json.dumps({"status": "ok", "deployed_flows": res}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
