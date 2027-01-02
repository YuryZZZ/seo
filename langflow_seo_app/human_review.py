#!/usr/bin/env python3
"""Stdlib-only human-review sign-off & immutable publish-bundle CLI for langflow_seo_app."""
from __future__ import annotations

import argparse
import hashlib
import html as html_lib
import json
import re
import sys
import zipfile
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

APP_DIR = Path(__file__).resolve().parent
REPO_ROOT = APP_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app import verify_release

PACK_FILES: tuple[str, ...] = verify_release.PACK_FILES
MANIFEST_FILENAME = "approval_manifest.json"
APPROVED_STATUS = "APPROVED_FOR_PUBLISH"
AWAITING_STATUS = "AWAITING_HUMAN_REVIEW"

_VOID_HTML_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
_VISUAL_SLOT_COMMENT_RE = re.compile(r"^\s*VISUAL[\s_-]*SLOT\b", re.IGNORECASE)
_VISUAL_PLACEMENT_COMMENT_RE = re.compile(r"^\s*visual-placement\s*:", re.IGNORECASE)
_VISUAL_PLACEMENT_SLOT_ID_RE = re.compile(r"\bslot\s*=\s*([^\s|]+)", re.IGNORECASE)
_PLACEHOLDER_COMMENT_RE = re.compile(r"^\s*(?:placeholder|todo|tbd)\b", re.IGNORECASE)
_HTML_COMMENT_RE = re.compile(r"<!--(.*?)-->", re.DOTALL)
_LIVE_ACTION_RE = re.compile(r"^(?:https?://[^\s/$.?#].\S*|/(?!/)[^\s]*)$", re.IGNORECASE)


def _sha256_file(path: Path) -> str:
    """Compute lowercase SHA-256 hex digest for a file without loading it all at once."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _count_null_values(node: Any) -> int:
    if node is None:
        return 1
    if isinstance(node, dict):
        return sum(_count_null_values(v) for v in node.values())
    if isinstance(node, list):
        return sum(_count_null_values(el) for el in node)
    return 0


def _classify_form_action(action: str | None, endpoint_status: str | None) -> tuple[str, str, bool]:
    """Classify a form's action attribute into ('live' | 'placeholder', reason, is_live)."""
    ep_status = (endpoint_status or "").strip().lower()
    if ep_status == "connect-cms-form-endpoint":
        return "placeholder", "connect_cms_form_endpoint", False
    if action is None:
        return "placeholder", "missing_action", False
    act = action.strip()
    if not act:
        return "placeholder", "empty_action", False
    if act.startswith("#") or act in {".", "./", "?"} or act.lower().startswith("javascript:"):
        return "placeholder", "self_link", False
    if _LIVE_ACTION_RE.match(act):
        return "live", "live_endpoint", True
    return "placeholder", "non_endpoint_action", False


class _ArticleHtmlInspector(HTMLParser):
    """Extract SEO head/h1 metadata, #request-review intake wiring, and data-slot state."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.meta_description: str | None = None
        self.canonical_url: str | None = None
        self.h1_list: list[str] = []

        self.request_review_found = False
        self.request_review_forms: list[dict[str, Any]] = []
        self.all_forms: list[dict[str, Any]] = []

        self.populated_data_slots: list[str] = []
        self.empty_data_slots: list[str] = []

        self._in_title = False
        self._in_h1 = False
        self._current_h1: list[str] = []
        self._skip_depth = 0
        self._tag_stack: list[tuple[str, bool]] = []
        self._request_review_depth = 0
        self._slot_stack: list[dict[str, Any]] = []

    def _attrs_dict(self, attrs: list[tuple[str, str | None]]) -> dict[str, str | None]:
        out: dict[str, str | None] = {}
        for k, v in attrs:
            lk = k.lower()
            if lk not in out:
                out[lk] = v
        return out

    def _handle_open(self, tag: str, attrs: list[tuple[str, str | None]], *, self_closing: bool) -> None:
        t = tag.lower()
        attr_map = self._attrs_dict(attrs)
        if t in ("script", "style"):
            if not self_closing:
                self._skip_depth += 1
            return

        if self._skip_depth > 0:
            if not self_closing and t not in _VOID_HTML_TAGS:
                self._tag_stack.append((t, False))
            return

        el_id = (attr_map.get("id") or "").strip()
        is_rr = el_id == "request-review"
        if is_rr:
            self.request_review_found = True

        in_rr_now = self._request_review_depth > 0 or is_rr

        if t == "title":
            if not self_closing:
                self._in_title = True
        elif t == "meta":
            if (attr_map.get("name") or "").strip().lower() == "description":
                content = attr_map.get("content")
                if content is not None and self.meta_description is None:
                    self.meta_description = content.strip()
        elif t == "link":
            rel_tokens = {(tok or "").lower() for tok in (attr_map.get("rel") or "").split()}
            if "canonical" in rel_tokens:
                href = attr_map.get("href")
                if href is not None and self.canonical_url is None:
                    self.canonical_url = href.strip()
        elif t == "h1":
            if not self_closing:
                self._in_h1 = True
                self._current_h1 = []
        elif t == "form":
            has_action = "action" in attr_map
            action_val = attr_map.get("action") if has_action else None
            if action_val is not None:
                action_val = action_val.strip()
            ep_status = attr_map.get("data-endpoint-status")
            status, reason, is_live = _classify_form_action(action_val, ep_status)
            form_info = {
                "id": el_id or None,
                "method": (attr_map.get("method") or "").strip().lower() or None,
                "action": action_val,
                "data_endpoint_status": ep_status.strip() if isinstance(ep_status, str) else None,
                "status": status,
                "reason": reason,
                "is_live": is_live,
                "inside_request_review": in_rr_now,
            }
            self.all_forms.append(form_info)
            if in_rr_now:
                self.request_review_forms.append(form_info)
        elif t == "img":
            src = (attr_map.get("src") or "").strip()
            if src and self._slot_stack:
                for frame in self._slot_stack:
                    frame["has_img"] = True

        has_data_slot = "data-slot" in attr_map
        slot_id = (attr_map.get("data-slot") or "").strip() if has_data_slot else None
        if has_data_slot and slot_id is not None:
            frame = {"slot_id": slot_id or "(unnamed)", "has_img": False, "tag": t}
            if self_closing or t in _VOID_HTML_TAGS:
                self.empty_data_slots.append(frame["slot_id"])
            else:
                self._slot_stack.append(frame)

        if not self_closing and t not in _VOID_HTML_TAGS:
            self._tag_stack.append((t, is_rr))
            if is_rr:
                self._request_review_depth += 1
            if has_data_slot:
                self._slot_stack[-1]["stack_idx"] = len(self._tag_stack) - 1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._handle_open(tag, attrs, self_closing=False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._handle_open(tag, attrs, self_closing=True)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style"):
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if t == "title":
            self._in_title = False
        elif t == "h1" and self._in_h1:
            self._in_h1 = False
            h1_text = re.sub(r"\s+", " ", "".join(self._current_h1)).strip()
            if h1_text:
                self.h1_list.append(h1_text)
            self._current_h1 = []

        if t in _VOID_HTML_TAGS:
            return

        for idx in range(len(self._tag_stack) - 1, -1, -1):
            if self._tag_stack[idx][0] == t:
                while len(self._tag_stack) > idx:
                    pop_idx = len(self._tag_stack) - 1
                    _, was_rr = self._tag_stack.pop()
                    if was_rr and self._request_review_depth > 0:
                        self._request_review_depth -= 1
                    while self._slot_stack and self._slot_stack[-1].get("stack_idx") == pop_idx:
                        frame = self._slot_stack.pop()
                        if frame["has_img"]:
                            self.populated_data_slots.append(frame["slot_id"])
                        else:
                            self.empty_data_slots.append(frame["slot_id"])
                break

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title_parts.append(data)
        if self._in_h1:
            self._current_h1.append(data)


def _inspect_article_html(html_text: str) -> dict[str, Any]:
    """Parse article.html for SEO metadata, #request-review intake wiring, and visual slots."""
    parser = _ArticleHtmlInspector()
    parser.feed(html_text)
    parser.close()
    while parser._slot_stack:
        frame = parser._slot_stack.pop()
        if frame["has_img"]:
            parser.populated_data_slots.append(frame["slot_id"])
        else:
            parser.empty_data_slots.append(frame["slot_id"])

    title = html_lib.unescape(re.sub(r"\s+", " ", "".join(parser.title_parts))).strip() or None
    h1 = parser.h1_list[0] if parser.h1_list else None

    if not parser.request_review_found:
        intake_wiring: dict[str, Any] = {
            "status": "missing",
            "reason": "missing_request_review_section",
            "is_live": False,
            "request_review_present": False,
            "action": None,
            "data_endpoint_status": None,
        }
    elif not parser.request_review_forms:
        intake_wiring = {
            "status": "missing_form",
            "reason": "no_form_in_request_review",
            "is_live": False,
            "request_review_present": True,
            "action": None,
            "data_endpoint_status": None,
        }
    else:
        primary_form = parser.request_review_forms[0]
        intake_wiring = {
            "status": primary_form["status"],
            "reason": primary_form["reason"],
            "is_live": primary_form["is_live"],
            "request_review_present": True,
            "action": primary_form["action"],
            "data_endpoint_status": primary_form["data_endpoint_status"],
        }

    populated_set = set(parser.populated_data_slots)
    visual_slot_comments: list[str] = []
    unpopulated_placement_comments: list[str] = []
    empty_placeholder_comments: list[str] = []

    for match in _HTML_COMMENT_RE.finditer(html_text):
        raw_body = match.group(1)
        stripped = raw_body.strip()
        if _VISUAL_SLOT_COMMENT_RE.match(raw_body):
            visual_slot_comments.append(stripped)
        elif _VISUAL_PLACEMENT_COMMENT_RE.match(raw_body):
            slot_m = _VISUAL_PLACEMENT_SLOT_ID_RE.search(raw_body)
            slot_id = slot_m.group(1).strip() if slot_m else ""
            if not slot_id or slot_id not in populated_set:
                unpopulated_placement_comments.append(stripped)
        elif stripped == "" or _PLACEHOLDER_COMMENT_RE.match(raw_body):
            empty_placeholder_comments.append(stripped or "(empty)")

    placeholder_slots = (
        visual_slot_comments
        + unpopulated_placement_comments
        + [f"data-slot={sid}" for sid in parser.empty_data_slots]
    )
    placeholder_count = len(placeholder_slots) + len(empty_placeholder_comments)

    return {
        "title": title,
        "meta_description": parser.meta_description,
        "h1": h1,
        "h1_count": len(parser.h1_list),
        "canonical_url": parser.canonical_url,
        "intake_wiring": intake_wiring,
        "visual_slots": {
            "populated_slots": parser.populated_data_slots,
            "empty_data_slots": parser.empty_data_slots,
            "visual_slot_comments": visual_slot_comments,
            "unpopulated_visual_placement_comments": unpopulated_placement_comments,
            "empty_placeholder_comments": empty_placeholder_comments,
            "placeholder_slots": placeholder_slots,
            "placeholder_count": placeholder_count,
            "has_placeholders": placeholder_count > 0,
        },
    }


def _read_json_file(path: Path) -> tuple[bool, Any, str | None]:
    if not path.is_file():
        return False, None, f"missing: {path.name}"
    try:
        return True, json.loads(path.read_text(encoding="utf-8")), None
    except (OSError, ValueError) as exc:
        return True, None, f"invalid JSON ({type(exc).__name__}): {exc}"


def inspect_pack(pack_dir: str | Path, report_json: str | Path | None = None) -> dict[str, Any]:
    """Read-only inspection of a deliverable pack (SHA-256, HTML metadata, intake, visuals, audit, report)."""
    resolved_pack = Path(pack_dir)
    pack_dir_exists = resolved_pack.is_dir()

    pack_sha256: dict[str, str] = {}
    missing_files: list[str] = []
    for fname in PACK_FILES:
        fpath = resolved_pack / fname
        if pack_dir_exists and fpath.is_file():
            pack_sha256[fname] = _sha256_file(fpath)
        else:
            missing_files.append(fname)

    html_meta: dict[str, Any] = {
        "title": None,
        "meta_description": None,
        "h1": None,
        "h1_count": 0,
        "canonical_url": None,
        "intake_wiring": {
            "status": "missing",
            "reason": "article_html_missing",
            "is_live": False,
            "request_review_present": False,
            "action": None,
            "data_endpoint_status": None,
        },
        "visual_slots": {
            "populated_slots": [],
            "empty_data_slots": [],
            "visual_slot_comments": [],
            "unpopulated_visual_placement_comments": [],
            "empty_placeholder_comments": [],
            "placeholder_slots": [],
            "placeholder_count": 0,
            "has_placeholders": False,
        },
    }
    html_path = resolved_pack / "article.html"
    if pack_dir_exists and html_path.is_file():
        html_text = html_path.read_text(encoding="utf-8", errors="replace")
        html_meta = _inspect_article_html(html_text)

    faq_count: int | None = None
    faq_error: str | None = None
    faq_exists, faq_obj, faq_err = _read_json_file(resolved_pack / "faq_10_deep.json")
    if faq_err:
        faq_error = faq_err
    elif faq_exists:
        if isinstance(faq_obj, list):
            faq_count = len(faq_obj)
        else:
            faq_error = f"expected list, got {type(faq_obj).__name__}"

    schema_null_count: int | None = None
    schema_error: str | None = None
    schema_exists, schema_obj, schema_err = _read_json_file(resolved_pack / "schema_graph.json")
    if schema_err:
        schema_error = schema_err
    elif schema_exists:
        schema_null_count = _count_null_values(schema_obj)

    html_audit_summary: dict[str, Any] = {
        "present": False,
        "passed": None,
        "score": None,
        "issues": [],
        "warnings": [],
        "error": None,
    }
    audit_exists, audit_obj, audit_err = _read_json_file(resolved_pack / "html_audit_report.json")
    if audit_err:
        html_audit_summary["present"] = audit_exists
        html_audit_summary["error"] = audit_err
    elif audit_exists:
        html_audit_summary["present"] = True
        if isinstance(audit_obj, dict):
            score_val = audit_obj.get("score_0_100")
            if score_val is None:
                score_val = audit_obj.get("score")
            issues_list = audit_obj.get("issues") if isinstance(audit_obj.get("issues"), list) else []
            warnings_list = audit_obj.get("warnings") if isinstance(audit_obj.get("warnings"), list) else []
            html_audit_summary["passed"] = audit_obj.get("passed")
            html_audit_summary["score"] = score_val
            html_audit_summary["issues"] = issues_list
            html_audit_summary["warnings"] = warnings_list
        else:
            html_audit_summary["error"] = f"expected dict, got {type(audit_obj).__name__}"

    report_summary: dict[str, Any] | None = None
    if report_json is not None:
        resolved_report = Path(report_json)
        rep_exists, rep_obj, rep_err = _read_json_file(resolved_report)
        if rep_err or not isinstance(rep_obj, dict):
            report_summary = {
                "report_json": str(resolved_report),
                "exists": rep_exists,
                "valid": False,
                "error": rep_err or f"expected dict, got {type(rep_obj).__name__}",
                "l6_501": None,
                "l6_502": None,
            }
        else:
            l6_501 = rep_obj.get("l6_501") if isinstance(rep_obj.get("l6_501"), dict) else {}
            l6_502 = rep_obj.get("l6_502") if isinstance(rep_obj.get("l6_502"), dict) else {}
            report_summary = {
                "report_json": str(resolved_report),
                "exists": True,
                "valid": True,
                "error": None,
                "report_sha256": _sha256_file(resolved_report),
                "all_passed": rep_obj.get("all_passed"),
                "columns_filled": rep_obj.get("columns_filled"),
                "l6_501": {
                    "status": l6_501.get("status"),
                    "audit_verdict": l6_501.get("audit_verdict"),
                },
                "l6_502": {
                    "status": l6_502.get("status"),
                    "publish_status": l6_502.get("publish_status"),
                    "gate_findings": l6_502.get("gate_findings"),
                    "human_review": l6_502.get("human_review"),
                },
            }

    manifest_summary: dict[str, Any] | None = None
    manifest_exists, manifest_obj, _ = _read_json_file(resolved_pack / MANIFEST_FILENAME)
    if manifest_exists and isinstance(manifest_obj, dict):
        manifest_summary = {
            "present": True,
            "publish_status": manifest_obj.get("publish_status"),
            "approved_by": manifest_obj.get("approved_by"),
            "approved_at": manifest_obj.get("approved_at"),
        }

    return {
        "pack_dir": str(resolved_pack),
        "pack_dir_exists": pack_dir_exists,
        "expected_files": list(PACK_FILES),
        "present_files": sorted(pack_sha256.keys()),
        "missing_files": missing_files,
        "pack_sha256": pack_sha256,
        "html": {
            "title": html_meta["title"],
            "meta_description": html_meta["meta_description"],
            "h1": html_meta["h1"],
            "h1_count": html_meta["h1_count"],
            "canonical_url": html_meta["canonical_url"],
        },
        "intake_wiring": html_meta["intake_wiring"],
        "visual_slots": html_meta["visual_slots"],
        "faq_count": faq_count,
        "faq_error": faq_error,
        "schema_null_count": schema_null_count,
        "schema_error": schema_error,
        "html_audit": html_audit_summary,
        "report": report_summary,
        "approval_manifest": manifest_summary,
    }


def _build_pack_validation_summary(pack_val: dict[str, Any]) -> dict[str, Any]:
    return {
        "passed": bool(pack_val.get("passed")),
        "missing_files": list(pack_val.get("missing_files") or []),
        "empty_files": list(pack_val.get("empty_files") or []),
        "faq_count": pack_val.get("faq_count"),
        "schema_null_values": pack_val.get("schema_null_values"),
        "html_audit_passed": pack_val.get("html_audit_passed"),
        "xlsx_rows": pack_val.get("xlsx_rows"),
        "xlsx_cols": list(pack_val.get("xlsx_cols") or []),
        "xlsx_active_filled": pack_val.get("xlsx_active_filled"),
        "xlsx_active_total": pack_val.get("xlsx_active_total"),
        "issues": list(pack_val.get("issues") or []),
    }


def _build_e2e_report_summary(e2e_val: dict[str, Any]) -> dict[str, Any]:
    return {
        "passed": bool(e2e_val.get("passed")),
        "all_passed": e2e_val.get("all_passed"),
        "columns_filled": e2e_val.get("columns_filled"),
        "empty_columns": list(e2e_val.get("empty_columns") or [])
        if isinstance(e2e_val.get("empty_columns"), list)
        else e2e_val.get("empty_columns"),
        "l6_501_audit_verdict": e2e_val.get("l6_501_audit_verdict"),
        "html_audit_passed": e2e_val.get("html_audit_passed"),
        "l6_502_publish_status": e2e_val.get("l6_502_publish_status"),
        "l6_502_gate_findings": list(e2e_val.get("l6_502_gate_findings") or [])
        if isinstance(e2e_val.get("l6_502_gate_findings"), list)
        else e2e_val.get("l6_502_gate_findings"),
        "failures": list(e2e_val.get("failures") or []),
    }


def approve_pack(
    pack_dir: str | Path,
    report_json: str | Path,
    approved_by: str,
    *,
    notes: str = "",
    bundle_zip: str | Path | None = None,
) -> dict[str, Any]:
    """Validate pack + report, refuse unless AWAITING_HUMAN_REVIEW & gate clean, then write manifest & optional zip."""
    resolved_pack = Path(pack_dir)
    resolved_report = Path(report_json)
    approved_by_clean = approved_by.strip() if isinstance(approved_by, str) else ""
    notes_clean = notes.strip() if isinstance(notes, str) else ""

    reasons: list[str] = []
    if not approved_by_clean:
        reasons.append("--approved-by must be a non-empty reviewer name")

    pack_val = verify_release.check_pack_validation(resolved_pack)
    e2e_val = verify_release.check_e2e_report(resolved_report)

    if not pack_val.get("passed"):
        for issue in pack_val.get("issues") or ["pack_validation failed"]:
            reasons.append(f"pack_validation: {issue}")

    if not e2e_val.get("passed"):
        for failure in e2e_val.get("failures") or ["e2e_report failed"]:
            reasons.append(f"e2e_report: {failure}")

    pub_status = e2e_val.get("l6_502_publish_status")
    gate_findings = e2e_val.get("l6_502_gate_findings")
    if pub_status != AWAITING_STATUS:
        msg = f"publish_status={pub_status!r} (expected {AWAITING_STATUS!r})"
        if not any(msg in r for r in reasons):
            reasons.append(msg)
    if gate_findings:
        msg = f"gate_findings is non-empty ({len(gate_findings) if isinstance(gate_findings, list) else 1} item(s))"
        if not any("gate_findings" in r for r in reasons):
            reasons.append(msg)

    pack_summary = _build_pack_validation_summary(pack_val)
    e2e_summary = _build_e2e_report_summary(e2e_val)

    if reasons:
        return {
            "approved": False,
            "publish_status": pub_status if isinstance(pub_status, str) and pub_status else "REFUSED",
            "pack_dir": str(resolved_pack),
            "report_json": str(resolved_report),
            "manifest_path": None,
            "bundle_zip": None,
            "bundle_members": [],
            "reasons": reasons,
            "pack_validation_summary": pack_summary,
            "e2e_report_summary": e2e_summary,
        }

    pack_sha256 = {fname: _sha256_file(resolved_pack / fname) for fname in PACK_FILES}
    report_sha256 = _sha256_file(resolved_report)
    approved_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    manifest: dict[str, Any] = {
        "publish_status": APPROVED_STATUS,
        "approved_by": approved_by_clean,
        "approved_at": approved_at,
        "notes": notes_clean,
        "pack_sha256": pack_sha256,
        "report_sha256": report_sha256,
        "pack_validation_summary": pack_summary,
        "e2e_report_summary": e2e_summary,
    }
    manifest_path = resolved_pack / MANIFEST_FILENAME
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    bundle_path_str: str | None = None
    bundle_members: list[str] = []
    if bundle_zip is not None:
        out_zip = Path(bundle_zip)
        out_zip.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fname in PACK_FILES:
                zf.write(resolved_pack / fname, arcname=fname)
                bundle_members.append(fname)
            zf.write(manifest_path, arcname=MANIFEST_FILENAME)
            bundle_members.append(MANIFEST_FILENAME)
            zf.write(resolved_report, arcname="report.json")
            bundle_members.append("report.json")
        bundle_path_str = str(out_zip)

    return {
        "approved": True,
        "publish_status": APPROVED_STATUS,
        "approved_by": approved_by_clean,
        "approved_at": approved_at,
        "notes": notes_clean,
        "pack_dir": str(resolved_pack),
        "report_json": str(resolved_report),
        "manifest_path": str(manifest_path),
        "bundle_zip": bundle_path_str,
        "bundle_members": bundle_members,
        "pack_sha256": pack_sha256,
        "report_sha256": report_sha256,
        "pack_validation_summary": pack_summary,
        "e2e_report_summary": e2e_summary,
        "reasons": [],
    }


def verify_approval(pack_dir: str | Path) -> dict[str, Any]:
    """Verify approval_manifest.json and byte-for-byte SHA-256 integrity of all 7 pack files."""
    resolved_pack = Path(pack_dir)
    manifest_path = resolved_pack / MANIFEST_FILENAME
    missing_files: list[str] = []
    tampered_files: list[str] = []
    failures: list[str] = []
    actual_sha256: dict[str, str] = {}

    if not resolved_pack.is_dir():
        failures.append(f"Pack directory does not exist: {resolved_pack}")
        return {
            "verified": False,
            "pack_dir": str(resolved_pack),
            "manifest_path": str(manifest_path),
            "publish_status": None,
            "approved_by": None,
            "approved_at": None,
            "missing_files": list(PACK_FILES),
            "tampered_files": [],
            "failures": failures,
        }

    if not manifest_path.is_file():
        failures.append(f"Missing {MANIFEST_FILENAME} in {resolved_pack}")
        return {
            "verified": False,
            "pack_dir": str(resolved_pack),
            "manifest_path": str(manifest_path),
            "publish_status": None,
            "approved_by": None,
            "approved_at": None,
            "missing_files": [fname for fname in PACK_FILES if not (resolved_pack / fname).is_file()],
            "tampered_files": [],
            "failures": failures,
        }

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        failures.append(f"Invalid {MANIFEST_FILENAME}: {type(exc).__name__}: {exc}")
        return {
            "verified": False,
            "pack_dir": str(resolved_pack),
            "manifest_path": str(manifest_path),
            "publish_status": None,
            "approved_by": None,
            "approved_at": None,
            "missing_files": [fname for fname in PACK_FILES if not (resolved_pack / fname).is_file()],
            "tampered_files": [],
            "failures": failures,
        }

    if not isinstance(manifest, dict):
        failures.append(f"{MANIFEST_FILENAME} root must be a JSON object, got {type(manifest).__name__}")
        return {
            "verified": False,
            "pack_dir": str(resolved_pack),
            "manifest_path": str(manifest_path),
            "publish_status": None,
            "approved_by": None,
            "approved_at": None,
            "missing_files": [fname for fname in PACK_FILES if not (resolved_pack / fname).is_file()],
            "tampered_files": [],
            "failures": failures,
        }

    pub_status = manifest.get("publish_status")
    if pub_status != APPROVED_STATUS:
        failures.append(f"publish_status={pub_status!r} (expected {APPROVED_STATUS!r})")

    approved_by = manifest.get("approved_by")
    if not isinstance(approved_by, str) or not approved_by.strip():
        failures.append(f"approved_by={approved_by!r} (expected non-empty string)")

    recorded_hashes = manifest.get("pack_sha256")
    if not isinstance(recorded_hashes, dict):
        failures.append("pack_sha256 missing or not a JSON object in approval_manifest.json")
        recorded_hashes = {}

    for fname in PACK_FILES:
        fpath = resolved_pack / fname
        if not fpath.is_file():
            missing_files.append(fname)
            failures.append(f"Missing required pack file: {fname}")
            continue
        actual_hash = _sha256_file(fpath)
        actual_sha256[fname] = actual_hash
        expected_hash = recorded_hashes.get(fname)
        if not isinstance(expected_hash, str) or not expected_hash.strip():
            tampered_files.append(fname)
            failures.append(f"Missing SHA-256 entry in {MANIFEST_FILENAME} for: {fname}")
        elif actual_hash != expected_hash.strip():
            tampered_files.append(fname)
            failures.append(
                f"Tampered or modified file {fname}: expected sha256={expected_hash.strip()}, got {actual_hash}"
            )

    return {
        "verified": len(failures) == 0,
        "pack_dir": str(resolved_pack),
        "manifest_path": str(manifest_path),
        "publish_status": pub_status,
        "approved_by": approved_by,
        "approved_at": manifest.get("approved_at"),
        "missing_files": missing_files,
        "tampered_files": tampered_files,
        "actual_sha256": actual_sha256,
        "failures": failures,
    }


def format_inspect_markdown(report: dict[str, Any]) -> str:
    """Render a crisp, ASCII-safe Markdown checklist for inspect-pack."""
    html_info = report.get("html") or {}
    intake = report.get("intake_wiring") or {}
    visuals = report.get("visual_slots") or {}
    audit = report.get("html_audit") or {}
    rep = report.get("report")
    checksums = report.get("pack_sha256") or {}
    missing = report.get("missing_files") or []

    lines = [
        "# Human Review Pack Inspection",
        "",
        f"- **Pack Dir:** `{report.get('pack_dir')}`",
        f"- **Files Present:** `{len(checksums)}/{len(PACK_FILES)}`"
        + (f" (missing: {', '.join(f'`{m}`' for m in missing)})" if missing else ""),
        f"- **Title (`<title>`):** {html_info.get('title') or '(missing)'}",
        f"- **Meta Description:** {html_info.get('meta_description') or '(missing)'}",
        f"- **H1 (`<h1>`):** {html_info.get('h1') or '(missing)'}",
        f"- **Canonical URL:** `{html_info.get('canonical_url') or '(missing)'}`",
        (
            f"- **Intake Wiring (`#request-review`):** `{intake.get('status')}` "
            f"({intake.get('reason')}, action=`{intake.get('action')}`)"
        ),
        (
            f"- **Visual Slots:** populated=`{len(visuals.get('populated_slots') or [])}`, "
            f"placeholders=`{visuals.get('placeholder_count', 0)}`"
        ),
        f"- **FAQ Count:** `{report.get('faq_count')}`",
        f"- **Schema Null Count:** `{report.get('schema_null_count')}`",
        (
            f"- **HTML Audit:** passed=`{audit.get('passed')}`, score=`{audit.get('score')}`, "
            f"issues=`{len(audit.get('issues') or [])}`, warnings=`{len(audit.get('warnings') or [])}`"
        ),
    ]
    if isinstance(rep, dict):
        l6_501 = rep.get("l6_501") or {}
        l6_502 = rep.get("l6_502") or {}
        lines.extend(
            [
                (
                    f"- **L6-501 Audit:** status=`{l6_501.get('status')}`, "
                    f"audit_verdict=`{l6_501.get('audit_verdict')}`"
                ),
                (
                    f"- **L6-502 Gate:** publish_status=`{l6_502.get('publish_status')}`, "
                    f"gate_findings=`{len(l6_502.get('gate_findings') or [])}`"
                ),
            ]
        )

    lines.extend(["", "## Deliverable SHA-256 Checksums", "", "| File | Status | SHA-256 |", "| --- | --- | --- |"])
    for fname in PACK_FILES:
        digest = checksums.get(fname)
        if digest:
            lines.append(f"| `{fname}` | PRESENT | `{digest}` |")
        else:
            lines.append(f"| `{fname}` | MISSING | `-` |")

    if visuals.get("has_placeholders"):
        lines.extend(["", "## Visual Slot Placeholders", ""])
        for item in visuals.get("placeholder_slots") or []:
            lines.append(f"- `{item}`")
        for item in visuals.get("empty_placeholder_comments") or []:
            lines.append(f"- empty/placeholder comment: `{item}`")

    return "\n".join(lines) + "\n"


def format_approve_markdown(result: dict[str, Any]) -> str:
    """Render Markdown summary for approve."""
    if result.get("approved"):
        lines = [
            "# Human Review Approval Sign-Off",
            "",
            f"- **Status:** `{result.get('publish_status')}`",
            f"- **Approved By:** `{result.get('approved_by')}`",
            f"- **Approved At:** `{result.get('approved_at')}`",
            f"- **Manifest:** `{result.get('manifest_path')}`",
        ]
        if result.get("bundle_zip"):
            lines.append(
                f"- **Bundle Zip:** `{result.get('bundle_zip')}` ({len(result.get('bundle_members') or [])} members)"
            )
        return "\n".join(lines) + "\n"

    lines = [
        "# Human Review Approval REFUSED",
        "",
        f"- **Pack Dir:** `{result.get('pack_dir')}`",
        f"- **Report JSON:** `{result.get('report_json')}`",
        "",
        "## Refusal Reasons",
        "",
    ]
    for reason in result.get("reasons") or []:
        lines.append(f"- {reason}")
    return "\n".join(lines) + "\n"


def format_verify_markdown(result: dict[str, Any]) -> str:
    """Render Markdown summary for verify-approval."""
    verdict = "VERIFIED" if result.get("verified") else "FAILED"
    lines = [
        "# Approval Integrity Verification",
        "",
        f"- **Verdict:** `{verdict}`",
        f"- **Publish Status:** `{result.get('publish_status')}`",
        f"- **Approved By:** `{result.get('approved_by')}`",
        f"- **Approved At:** `{result.get('approved_at')}`",
    ]
    if result.get("failures"):
        lines.extend(["", "## Integrity Failures", ""])
        for msg in result["failures"]:
            lines.append(f"- {msg}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Human-review sign-off & immutable publish-bundle CLI for langflow_seo_app."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_inspect = subparsers.add_parser(
        "inspect-pack",
        help="Read-only inspection of deliverable pack checksums, HTML metadata, intake wiring, visuals, and report.",
    )
    p_inspect.add_argument("--pack-dir", required=True, help="Path to deliverable pack directory")
    p_inspect.add_argument("--report-json", default=None, help="Optional E2E report.json path")
    p_inspect.add_argument("--json", action="store_true", help="Output deterministic JSON instead of Markdown")

    p_approve = subparsers.add_parser(
        "approve",
        help="Validate pack + report, write approval_manifest.json, and optionally build immutable bundle zip.",
    )
    p_approve.add_argument("--pack-dir", required=True, help="Path to deliverable pack directory")
    p_approve.add_argument("--report-json", required=True, help="Path to E2E report.json")
    p_approve.add_argument("--approved-by", required=True, help="Human reviewer name (non-empty)")
    p_approve.add_argument("--notes", default="", help="Optional review sign-off notes")
    p_approve.add_argument("--bundle-zip", default=None, help="Optional output zip path for immutable publish bundle")
    p_approve.add_argument("--json", action="store_true", help="Output deterministic JSON instead of Markdown")

    p_verify = subparsers.add_parser(
        "verify-approval",
        help="Verify approval_manifest.json and byte-for-byte SHA-256 hashes of all 7 deliverable files.",
    )
    p_verify.add_argument("--pack-dir", required=True, help="Path to deliverable pack directory")
    p_verify.add_argument("--json", action="store_true", help="Output deterministic JSON instead of Markdown")

    args = parser.parse_args(argv)

    if args.command == "inspect-pack":
        result = inspect_pack(args.pack_dir, report_json=args.report_json)
        if args.json:
            sys.stdout.write(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
        else:
            sys.stdout.write(format_inspect_markdown(result))
        return 0 if result["pack_dir_exists"] else 1

    if args.command == "approve":
        result = approve_pack(
            args.pack_dir,
            args.report_json,
            args.approved_by,
            notes=args.notes,
            bundle_zip=args.bundle_zip,
        )
        if args.json:
            sys.stdout.write(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
        else:
            sys.stdout.write(format_approve_markdown(result))
        return 0 if result["approved"] else 1

    if args.command == "verify-approval":
        result = verify_approval(args.pack_dir)
        if args.json:
            sys.stdout.write(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
        else:
            sys.stdout.write(format_verify_markdown(result))
        return 0 if result["verified"] else 1

    parser.error(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
