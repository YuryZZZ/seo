#!/usr/bin/env python3
"""Stdlib-only CLI & library to audit optimal_routing_policy.json across all 10 flows."""
from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

APP_DIR = Path(__file__).resolve().parent
DEFAULT_POLICY_PATH = APP_DIR / "config" / "optimal_routing_policy.json"
DEFAULT_FLOWS_DIR = APP_DIR / "flows"
MANIFEST_FILENAME = "00_master_flow_manifest.json"
GCP_PROJECT = "leadenrich-a2b9d"
_GCLOUD_ATTRIBUTION = "agent-skills/1.0 (skill:gcloud; plugin:google-cloud-developer)"
_LLM_CUSTOM_NODE_TYPES = frozenset({"SEOQuestionMinerNode", "DeepFAQAuthorNode"})


def _load_policy(policy_path: Path) -> dict[str, Any]:
    """Load optimal_routing_policy.json cleanly, returning an empty structure if missing/invalid."""
    empty: dict[str, Any] = {
        "version": None,
        "updated_at": "",
        "defaults": {},
        "columns": {},
        "policy_status": "missing",
    }
    if not policy_path.is_file():
        return empty
    try:
        raw_text = policy_path.read_text(encoding="utf-8")
    except OSError:
        return {**empty, "policy_status": "unreadable"}
    if not raw_text.strip():
        return {**empty, "policy_status": "empty"}
    try:
        raw = json.loads(raw_text)
    except ValueError:
        return {**empty, "policy_status": "invalid_json"}
    if not isinstance(raw, dict):
        return {**empty, "policy_status": "invalid_format"}

    cols_raw = raw.get("columns")
    columns: dict[str, dict[str, Any]] = {}
    if isinstance(cols_raw, dict):
        for fid, entry in cols_raw.items():
            if isinstance(entry, dict):
                columns[str(fid)] = entry
    status = "ok" if columns else "empty"
    return {
        "version": raw.get("version"),
        "updated_at": str(raw.get("updated_at") or ""),
        "defaults": raw.get("defaults") if isinstance(raw.get("defaults"), dict) else {},
        "columns": columns,
        "policy_status": status,
    }


def _node_calls_llm(node: dict[str, Any]) -> bool:
    """Return True if a non-ColumnLLMNode executes LLM calls."""
    nd = node.get("data") if isinstance(node.get("data"), dict) else {}
    ntype = str(nd.get("type") or "")
    if ntype in _LLM_CUSTOM_NODE_TYPES:
        return True
    tmpl = (nd.get("node") or {}).get("template") if isinstance(nd.get("node"), dict) else {}
    if isinstance(tmpl, dict):
        code_val = (tmpl.get("code") or {}).get("value") if isinstance(tmpl.get("code"), dict) else ""
        if isinstance(code_val, str) and (
            "call_approved_llm" in code_val or "_call_faq_llm" in code_val
        ):
            return True
    return False


def _load_flows(flows_dir: Path) -> list[dict[str, Any]]:
    """Discover flows in flows_dir and classify active vs LLM field IDs per flow."""
    if not flows_dir.is_dir():
        return []

    flow_files = sorted(
        p for p in flows_dir.iterdir()
        if p.is_file() and p.suffix == ".json" and p.name != MANIFEST_FILENAME
    )
    flows: list[dict[str, Any]] = []
    for fpath in flow_files:
        try:
            raw = json.loads(fpath.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict):
            continue

        meta = raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {}
        flow_key = str(meta.get("flow_id") or fpath.stem)
        nodes = (raw.get("data") or {}).get("nodes") if isinstance(raw.get("data"), dict) else []
        if not isinstance(nodes, list):
            nodes = []

        node_det_by_fid: dict[str, bool] = {}
        has_custom_llm_node = False
        ordered_node_fids: list[str] = []
        for node in nodes:
            if not isinstance(node, dict):
                continue
            nd = node.get("data") if isinstance(node.get("data"), dict) else {}
            tmpl = (nd.get("node") or {}).get("template") if isinstance(nd.get("node"), dict) else {}
            if not isinstance(tmpl, dict):
                continue
            fid_obj = tmpl.get("field_id")
            fid = str(fid_obj.get("value") or "").strip() if isinstance(fid_obj, dict) else ""
            if fid:
                det_obj = tmpl.get("is_deterministic")
                is_det = bool(det_obj.get("value")) if isinstance(det_obj, dict) else False
                node_det_by_fid[fid] = is_det
                ordered_node_fids.append(fid)
            elif _node_calls_llm(node):
                has_custom_llm_node = True

        raw_active = meta.get("active_field_ids")
        if isinstance(raw_active, list) and raw_active:
            active_fids = [str(f) for f in raw_active]
        else:
            active_fids = ordered_node_fids

        llm_fids: list[str] = []
        for fid in active_fids:
            if fid in node_det_by_fid:
                if not node_det_by_fid[fid]:
                    llm_fids.append(fid)
            elif has_custom_llm_node and len(active_fids) == 1:
                llm_fids.append(fid)

        flows.append(
            {
                "flow_key": flow_key,
                "active_field_ids": active_fids,
                "llm_field_ids": llm_fids,
            }
        )
    return flows


def _hydrate_langfuse_creds_from_secret_manager(
    host: str = "",
    pk: str = "",
    sk: str = "",
    *,
    timeout_s: int = 10,
) -> tuple[str, str, str]:
    """Fetch missing Langfuse creds in-memory from GCP Secret Manager without touching disk or printing."""
    resolved = {
        "SEO_LANGFUSE_HOST": host.strip().rstrip("/"),
        "SEO_LANGFUSE_PUBLIC_KEY": pk.strip(),
        "SEO_LANGFUSE_SECRET_KEY": sk.strip(),
    }
    missing = [k for k, v in resolved.items() if not v]
    if not missing:
        return (
            resolved["SEO_LANGFUSE_HOST"],
            resolved["SEO_LANGFUSE_PUBLIC_KEY"],
            resolved["SEO_LANGFUSE_SECRET_KEY"],
        )

    bin_cmd = shutil.which("gcloud.cmd") or shutil.which("gcloud") or "gcloud"
    env = {
        **os.environ,
        "CLOUDSDK_METRICS_REQUEST_ATTRIBUTION": _GCLOUD_ATTRIBUTION,
    }
    for secret_name in missing:
        try:
            val = subprocess.check_output(
                [
                    bin_cmd,
                    "secrets",
                    "versions",
                    "access",
                    "latest",
                    f"--secret={secret_name}",
                    f"--project={GCP_PROJECT}",
                    "--quiet",
                ],
                text=True,
                stderr=subprocess.DEVNULL,
                env=env,
                timeout=timeout_s,
            ).strip()
        except (OSError, subprocess.SubprocessError):
            return "", "", ""
        if not val:
            return "", "", ""
        resolved[secret_name] = val.rstrip("/") if secret_name == "SEO_LANGFUSE_HOST" else val

    return (
        resolved["SEO_LANGFUSE_HOST"],
        resolved["SEO_LANGFUSE_PUBLIC_KEY"],
        resolved["SEO_LANGFUSE_SECRET_KEY"],
    )


def _langfuse_credentials(*, allow_secret_manager: bool = True, timeout_s: int = 10) -> tuple[str, str, str]:
    """Read Langfuse credentials from SEO_LANGFUSE_* or LANGFUSE_* env vars, with optional Secret Manager fallback."""
    host = (os.getenv("SEO_LANGFUSE_HOST") or os.getenv("LANGFUSE_HOST") or "").strip().rstrip("/")
    pk = (os.getenv("SEO_LANGFUSE_PUBLIC_KEY") or os.getenv("LANGFUSE_PUBLIC_KEY") or "").strip()
    sk = (os.getenv("SEO_LANGFUSE_SECRET_KEY") or os.getenv("LANGFUSE_SECRET_KEY") or "").strip()
    if (host and pk and sk) or not allow_secret_manager:
        return host, pk, sk
    return _hydrate_langfuse_creds_from_secret_manager(host, pk, sk, timeout_s=timeout_s)


def _check_langfuse_prompts(
    field_ids: list[str],
    *,
    timeout_s: int = 10,
    allow_secret_manager: bool = True,
) -> dict[str, Any]:
    """Read-only GET check against Langfuse production prompts without exposing secrets."""
    host, pk, sk = _langfuse_credentials(
        allow_secret_manager=allow_secret_manager,
        timeout_s=timeout_s,
    )
    if not (host and pk and sk):
        return {
            "status": "skipped_no_credentials",
            "checked_count": 0,
            "synced_count": 0,
            "missing_count": 0,
            "error_count": 0,
            "fields": {},
        }

    auth_token = base64.b64encode(f"{pk}:{sk}".encode("utf-8")).decode("ascii")
    headers = {"Authorization": f"Basic {auth_token}", "Accept": "application/json"}

    fields_report: dict[str, dict[str, Any]] = {}
    synced_count = 0
    missing_count = 0
    error_count = 0

    for fid in sorted(field_ids):
        prompt_name = f"seo-{fid}"
        encoded_name = urllib.parse.quote(prompt_name, safe="")
        url = f"{host}/api/public/v2/prompts/{encoded_name}?label=production"
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                status_code = int(getattr(resp, "status", 200))
                raw = resp.read().decode("utf-8", errors="replace")
                payload = json.loads(raw) if raw.strip() else {}
                version = payload.get("version") if isinstance(payload, dict) else None
                prompt_val = payload.get("prompt") if isinstance(payload, dict) else None
                has_prompt = bool(prompt_val and str(prompt_val).strip())
                if 200 <= status_code < 300 and has_prompt:
                    synced_count += 1
                    fields_report[fid] = {
                        "http_status": status_code,
                        "version": version,
                        "synced": True,
                    }
                else:
                    missing_count += 1
                    fields_report[fid] = {
                        "http_status": status_code,
                        "version": version,
                        "synced": False,
                    }
        except urllib.error.HTTPError as exc:
            code = int(exc.code)
            if code == 404:
                missing_count += 1
            else:
                error_count += 1
            fields_report[fid] = {
                "http_status": code,
                "version": None,
                "synced": False,
            }
        except Exception as exc:
            error_count += 1
            fields_report[fid] = {
                "http_status": None,
                "version": None,
                "synced": False,
                "error": type(exc).__name__,
            }

    if error_count == 0 and missing_count == 0:
        status = "ok"
    elif synced_count == 0 and error_count > 0:
        status = "error"
    else:
        status = "partial"

    return {
        "status": status,
        "checked_count": len(fields_report),
        "synced_count": synced_count,
        "missing_count": missing_count,
        "error_count": error_count,
        "fields": fields_report,
    }


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def build_scorecard(
    policy_path: str | Path | None = None,
    flows_dir: str | Path | None = None,
    *,
    check_langfuse: bool = False,
    min_score: float | None = None,
    timeout_s: int = 10,
    allow_secret_manager: bool = True,
) -> dict[str, Any]:
    """Audit routing policy coverage, model/variant splits, score stats, and optional Langfuse sync."""
    resolved_policy = Path(policy_path) if policy_path is not None else DEFAULT_POLICY_PATH
    resolved_flows = Path(flows_dir) if flows_dir is not None else DEFAULT_FLOWS_DIR

    policy = _load_policy(resolved_policy)
    flows = _load_flows(resolved_flows)

    raw_columns: dict[str, dict[str, Any]] = policy["columns"]
    promoted_columns: dict[str, dict[str, Any]] = {}
    disqualified_count = 0
    for fid, entry in sorted(raw_columns.items()):
        if bool(entry.get("disqualified")):
            disqualified_count += 1
        else:
            promoted_columns[fid] = entry

    all_active_fids: list[str] = []
    all_llm_fids: list[str] = []
    for flow in flows:
        all_active_fids.extend(flow["active_field_ids"])
        all_llm_fids.extend(flow["llm_field_ids"])

    total_columns = len(all_active_fids)
    total_llm_columns = len(all_llm_fids)
    promoted_count = len(promoted_columns)

    active_set = set(all_active_fids)
    llm_set = set(all_llm_fids)
    promoted_active_count = sum(1 for fid in promoted_columns if fid in active_set) if active_set else promoted_count
    promoted_llm_count = sum(1 for fid in promoted_columns if fid in llm_set) if llm_set else promoted_count

    coverage_pct = round((promoted_active_count / total_columns) * 100.0, 2) if total_columns > 0 else 0.0
    llm_coverage_pct = round((promoted_llm_count / total_llm_columns) * 100.0, 2) if total_llm_columns > 0 else 0.0
    unpromoted_count = max(0, total_columns - promoted_active_count)
    unpromoted_llm_count = max(0, total_llm_columns - promoted_llm_count)

    model_split: dict[str, int] = {}
    variant_split: dict[str, int] = {}
    scored_entries: list[tuple[str, float]] = []

    for fid in sorted(promoted_columns):
        entry = promoted_columns[fid]
        model_id = str(entry.get("model_id") or "unknown")
        variant = str(entry.get("prompt_variant") or "unknown")
        model_split[model_id] = model_split.get(model_id, 0) + 1
        variant_split[variant] = variant_split.get(variant, 0) + 1
        if "score" in entry and entry.get("score") is not None:
            scored_entries.append((fid, _safe_float(entry.get("score"), 0.0)))

    model_split = dict(sorted(model_split.items(), key=lambda kv: (-kv[1], kv[0])))
    variant_split = dict(sorted(variant_split.items(), key=lambda kv: (-kv[1], kv[0])))

    if scored_entries:
        scores_only = [s for _, s in scored_entries]
        min_fid, min_val = min(scored_entries, key=lambda item: (item[1], item[0]))
        max_fid, max_val = max(scored_entries, key=lambda item: (item[1], item[0]))
        score_stats: dict[str, Any] = {
            "mean": round(sum(scores_only) / len(scores_only), 4),
            "min": round(min_val, 4),
            "max": round(max_val, 4),
            "min_field": min_fid,
            "max_field": max_fid,
        }
    else:
        score_stats = {
            "mean": 0.0,
            "min": 0.0,
            "max": 0.0,
            "min_field": None,
            "max_field": None,
        }

    per_flow: list[dict[str, Any]] = []
    for flow in flows:
        active_fids = flow["active_field_ids"]
        llm_fids = flow["llm_field_ids"]
        flow_promoted_fids = [fid for fid in active_fids if fid in promoted_columns]
        unpromoted_fields = [fid for fid in llm_fids if fid not in promoted_columns]
        flow_scores = [
            _safe_float(promoted_columns[fid].get("score"), 0.0)
            for fid in flow_promoted_fids
            if promoted_columns[fid].get("score") is not None
        ]
        mean_score = round(sum(flow_scores) / len(flow_scores), 4) if flow_scores else None
        per_flow.append(
            {
                "flow_key": flow["flow_key"],
                "total_llm_columns": len(llm_fids),
                "total_columns": len(active_fids),
                "promoted": len(flow_promoted_fids),
                "unpromoted_fields": unpromoted_fields,
                "mean_score": mean_score,
            }
        )

    below_min_score: list[dict[str, Any]] = []
    if min_score is not None:
        threshold = float(min_score)
        for fid in sorted(promoted_columns):
            entry = promoted_columns[fid]
            score_val = _safe_float(entry.get("score"), 0.0)
            if score_val < threshold:
                below_min_score.append(
                    {
                        "field_id": fid,
                        "score": round(score_val, 4),
                        "model_id": str(entry.get("model_id") or ""),
                        "prompt_variant": str(entry.get("prompt_variant") or ""),
                    }
                )

    gate_passed = len(below_min_score) == 0

    langfuse_sync: dict[str, Any] | None = None
    if check_langfuse:
        langfuse_sync = _check_langfuse_prompts(
            sorted(promoted_columns),
            timeout_s=timeout_s,
            allow_secret_manager=allow_secret_manager,
        )

    return {
        "policy_path": str(resolved_policy),
        "flows_dir": str(resolved_flows),
        "policy_status": policy["policy_status"],
        "policy_version": policy["version"],
        "updated_at": policy["updated_at"],
        "total_columns": total_columns,
        "total_llm_columns": total_llm_columns,
        "promoted_count": promoted_count,
        "coverage_pct": coverage_pct,
        "llm_coverage_pct": llm_coverage_pct,
        "unpromoted_count": unpromoted_count,
        "unpromoted_llm_count": unpromoted_llm_count,
        "disqualified_count": disqualified_count,
        "model_split": model_split,
        "variant_split": variant_split,
        "score_stats": score_stats,
        "per_flow": per_flow,
        "min_score": min_score,
        "below_min_score": below_min_score,
        "gate_passed": gate_passed,
        "langfuse_sync": langfuse_sync,
    }


def format_markdown(scorecard: dict[str, Any]) -> str:
    """Render a deterministic, ASCII-safe Markdown scorecard summary."""
    stats = scorecard.get("score_stats") or {}
    lines: list[str] = [
        "# Routing Policy Scorecard",
        "",
        f"- **Policy Status:** `{scorecard.get('policy_status')}` (version `{scorecard.get('policy_version')}`, updated `{scorecard.get('updated_at') or 'n/a'}`)",
        f"- **Coverage (All Columns):** `{scorecard.get('promoted_count')}/{scorecard.get('total_columns')}` (`{scorecard.get('coverage_pct')}%`), unpromoted `{scorecard.get('unpromoted_count')}`",
        f"- **Coverage (LLM Columns):** `{scorecard.get('promoted_count')}/{scorecard.get('total_llm_columns')}` (`{scorecard.get('llm_coverage_pct')}%`), unpromoted LLM `{scorecard.get('unpromoted_llm_count')}`",
        f"- **Disqualified Count:** `{scorecard.get('disqualified_count')}`",
        (
            f"- **Score Stats:** mean `{stats.get('mean')}`, "
            f"min `{stats.get('min')}` (`{stats.get('min_field') or 'n/a'}`), "
            f"max `{stats.get('max')}` (`{stats.get('max_field') or 'n/a'}`)"
        ),
        f"- **Gate Passed:** `{scorecard.get('gate_passed')}`"
        + (f" (min_score >= {scorecard.get('min_score')})" if scorecard.get("min_score") is not None else ""),
        "",
        "## Model Split",
        "",
        "| Model | Count |",
        "| --- | ---: |",
    ]
    model_split = scorecard.get("model_split") or {}
    if model_split:
        for model_id, count in model_split.items():
            lines.append(f"| `{model_id}` | {count} |")
    else:
        lines.append("| (none) | 0 |")

    lines.extend(
        [
            "",
            "## Variant Split",
            "",
            "| Prompt Variant | Count |",
            "| --- | ---: |",
        ]
    )
    variant_split = scorecard.get("variant_split") or {}
    if variant_split:
        for variant, count in variant_split.items():
            lines.append(f"| `{variant}` | {count} |")
    else:
        lines.append("| (none) | 0 |")

    lines.extend(
        [
            "",
            "## Per-Flow Breakdown",
            "",
            "| Flow | LLM Cols | Total Cols | Promoted | Mean Score | Unpromoted LLM Fields |",
            "| --- | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for row in scorecard.get("per_flow") or []:
        mean_str = f"{row['mean_score']:.4f}" if row.get("mean_score") is not None else "-"
        unpromoted_str = ", ".join(row.get("unpromoted_fields") or []) or "-"
        lines.append(
            f"| `{row['flow_key']}` | {row['total_llm_columns']} | {row['total_columns']} | "
            f"{row['promoted']} | {mean_str} | {unpromoted_str} |"
        )

    below = scorecard.get("below_min_score") or []
    if below:
        lines.extend(
            [
                "",
                "## Below Min-Score Gate",
                "",
                "| Field ID | Score | Model | Variant |",
                "| --- | ---: | --- | --- |",
            ]
        )
        for item in below:
            lines.append(
                f"| `{item['field_id']}` | {item['score']:.4f} | `{item['model_id']}` | `{item['prompt_variant']}` |"
            )

    lf = scorecard.get("langfuse_sync")
    if isinstance(lf, dict):
        lines.extend(
            [
                "",
                "## Langfuse Prompt Sync",
                "",
                (
                    f"- **Status:** `{lf.get('status')}` | "
                    f"synced `{lf.get('synced_count', 0)}`, "
                    f"missing `{lf.get('missing_count', 0)}`, "
                    f"error `{lf.get('error_count', 0)}`"
                ),
            ]
        )
        lf_fields = lf.get("fields") or {}
        if lf_fields:
            lines.extend(
                [
                    "",
                    "| Field ID | HTTP Status | Version | Synced |",
                    "| --- | ---: | ---: | --- |",
                ]
            )
            for fid, info in sorted(lf_fields.items()):
                http_s = info.get("http_status") if info.get("http_status") is not None else "-"
                ver_s = info.get("version") if info.get("version") is not None else "-"
                lines.append(f"| `{fid}` | {http_s} | {ver_s} | {info.get('synced')} |")

    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit optimal_routing_policy.json coverage across flows with optional Langfuse & min-score checks."
    )
    parser.add_argument("--policy", default=str(DEFAULT_POLICY_PATH), help="Path to optimal_routing_policy.json")
    parser.add_argument("--flows-dir", default=str(DEFAULT_FLOWS_DIR), help="Path to flows directory")
    parser.add_argument("--check-langfuse", action="store_true", help="Verify read-only Langfuse prompt sync")
    parser.add_argument(
        "--no-secret-manager",
        action="store_true",
        help="Skip GCP Secret Manager fallback when Langfuse env vars are missing",
    )
    parser.add_argument("--min-score", type=float, default=None, help="Fail (exit 1) if any promoted score < min_score")
    parser.add_argument("--json", action="store_true", help="Output deterministic JSON instead of Markdown")
    args = parser.parse_args(argv)

    scorecard = build_scorecard(
        policy_path=args.policy,
        flows_dir=args.flows_dir,
        check_langfuse=args.check_langfuse,
        min_score=args.min_score,
        allow_secret_manager=not args.no_secret_manager,
    )
    if args.json:
        sys.stdout.write(json.dumps(scorecard, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(format_markdown(scorecard))
    return 0 if scorecard.get("gate_passed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
