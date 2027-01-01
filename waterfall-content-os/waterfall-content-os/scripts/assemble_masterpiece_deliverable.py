#!/usr/bin/env python3
"""
Turnkey Masterpiece Deliverable Compiler & GCS Uploader for Enterprise Waterfall v2.

Compiles a pipeline output / state dict (up to 60 active v3 fields) into 4 publication-ready deliverables:

  1. masterpiece_page_md                 - long-form Markdown page (YAML frontmatter, 3-second hero,
                                           clickable TOC, Parts 01-06, offer stack, page-grounded FAQ).
  2. masterpiece_page_ssr_html           - complete HTML5 SSR document (JSON-LD @graph with retired
                                           FAQPage/HowTo stripped, semantic landmarks, <details> FAQ,
                                           100% readable with JS disabled).
  3. media_and_voice_production_pack     - consolidated L5-901..L5-914 production bundle.
  4. agentic_commerce_and_paid_pack      - consolidated L4-911 + L6-901..L6-904 + L1-902 bundle.

Zero external dependencies (Python standard library only).

Public API:
  compile_deliverables(pipeline_result_or_state, site_base_url=None) -> dict
  write_deliverable_bundle(compiled, out_dir) -> dict
  upload_deliverable_bundle_to_gcs(compiled, bucket_name, prefix=None) -> dict

CLI:
  python assemble_masterpiece_deliverable.py --input-json <path> --out-dir <dir>
"""

from __future__ import annotations

import argparse
import hashlib
import html as html_lib
from html.parser import HTMLParser
import importlib.util
import inspect
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Iterable

ASSEMBLER_VERSION = "4.8.0"
CMS_TARGETS: tuple[str, ...] = (
    "wordpress_rest_v2",
    "webflow_cms_v2",
    "shopify_os2",
    "nextjs_app_router",
)
SCRIPT_DIR = Path(__file__).resolve().parent

DEFAULT_GCS_BUCKET = (
    f"{os.environ.get('GCP_PROJECT') or os.environ.get('GOOGLE_CLOUD_PROJECT')}-seo-waterfall-v2-assets"
    if (os.environ.get("GCP_PROJECT") or os.environ.get("GOOGLE_CLOUD_PROJECT"))
    else "seo-waterfall-v2-assets"
)
METADATA_TOKEN_URL = (
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
)
GCS_UPLOAD_URL = "https://storage.googleapis.com/upload/storage/v1/b/{bucket}/o?uploadType=media&name={name}"

RETIRED_SCHEMA_TYPES: frozenset[str] = frozenset({"FAQPage", "HowTo"})
SSR_PARITY_TARGET = 0.95


class GCSStateError(RuntimeError):
    """Raised when reading/writing GCS state fails for any reason other than HTTP 404 (not found)."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        is_offline_metadata: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.is_offline_metadata = is_offline_metadata


GCSReadError = GCSStateError
GCSCheckpointError = GCSStateError


def compute_content_sha256(html_text: str, markdown_text: str) -> str:
    """Compute canonical SHA-256 hex digest binding HTML and Markdown deliverable content."""
    h = hashlib.sha256()
    h.update(str(html_text or "").encode("utf-8"))
    h.update(b"\x00")
    h.update(str(markdown_text or "").encode("utf-8"))
    return h.hexdigest()


def compile_seo_head_tags(meta: dict[str, Any]) -> str:
    """Compile safely HTML-escaped SEO/GEO <head> tags (canonical, robots, OG, Twitter, optional JSON-LD @graph)."""
    m = meta if isinstance(meta, dict) else {}
    title = str(m.get("title") or m.get("seo_title") or "")
    description = str(m.get("description") or m.get("meta_description") or "")
    canonical_url = str(m.get("canonical_url") or m.get("canonical") or "")
    og_type = str(m.get("og_type") or "article")
    og_title = str(m.get("og_title") or title)
    og_description = str(m.get("og_description") or description)
    og_image = str(m.get("og_image") or "")
    robots = str(m.get("robots") or "index,follow,max-image-preview:large,max-snippet:-1")

    tags = [
        f"<title>{_esc(title)}</title>",
        f'<meta name="description" content="{_esc(description)}">',
        f'<meta name="robots" content="{_esc(robots)}">',
    ]
    if canonical_url:
        tags.append(f'<link rel="canonical" href="{_esc(canonical_url)}">')
    tags += [
        f'<meta property="og:type" content="{_esc(og_type)}">',
        f'<meta property="og:title" content="{_esc(og_title)}">',
        f'<meta property="og:description" content="{_esc(og_description)}">',
    ]
    if canonical_url:
        tags.append(f'<meta property="og:url" content="{_esc(canonical_url)}">')
    if og_image:
        tags.append(f'<meta property="og:image" content="{_esc(og_image)}">')
    tags += [
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{_esc(og_title)}">',
        f'<meta name="twitter:description" content="{_esc(og_description)}">',
    ]
    json_ld_graph = m.get("json_ld_graph")
    if json_ld_graph is not None:
        ld = json.dumps(json_ld_graph, ensure_ascii=False, indent=2).replace("</", "<\\/")
        tags.append(f'<script type="application/ld+json">\n{ld}\n</script>')
    return "\n".join(tags)


class _SeoHtmlAuditParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_title = False
        self.in_style_or_script = False
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self.has_meta_description = False
        self.has_canonical = False
        self.canonical_url = ""
        self.og_props: set[str] = set()
        self.twitter_names: set[str] = set()
        self.has_json_ld = False
        self.h1_count = 0
        self.h2_count = 0
        self.internal_link_count = 0
        self.images_missing_alt = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        ad = {k.lower(): (v or "").strip() for k, v in attrs}
        if t == "title":
            self.in_title = True
        elif t in ("script", "style"):
            self.in_style_or_script = True
            if t == "script" and ad.get("type", "").lower() == "application/ld+json":
                self.has_json_ld = True
        elif t == "meta":
            name = ad.get("name", "").lower()
            prop = ad.get("property", "").lower()
            content = ad.get("content", "")
            if name == "description" and content:
                self.has_meta_description = True
            if prop.startswith("og:") and content:
                self.og_props.add(prop)
            if name.startswith("twitter:") and content:
                self.twitter_names.add(name)
        elif t == "link":
            if ad.get("rel", "").lower() == "canonical" and ad.get("href"):
                self.has_canonical = True
                self.canonical_url = ad.get("href", "")
        elif t == "h1":
            self.h1_count += 1
        elif t == "h2":
            self.h2_count += 1
        elif t == "a":
            href = ad.get("href", "")
            if href and not href.startswith(("#", "mailto:", "tel:", "javascript:")):
                self.internal_link_count += 1
        elif t == "img":
            alt = ad.get("alt")
            if alt is None or not alt.strip():
                self.images_missing_alt += 1

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self.in_title = False
        elif t in ("script", "style"):
            self.in_style_or_script = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        if not self.in_style_or_script:
            self.text_parts.append(data)


def audit_rendered_html_seo(html_text: str) -> dict[str, Any]:
    """Deterministic HTML5 on-page SEO/GEO audit (0 LLM tokens, stdlib HTMLParser)."""
    parser = _SeoHtmlAuditParser()
    parser.feed(str(html_text or ""))
    parser.close()

    title = " ".join(" ".join(parser.title_parts).split())
    has_title = bool(title)
    title_length = len(title)
    has_og_tags = {"og:title", "og:description"}.issubset(parser.og_props)
    has_twitter_tags = "twitter:card" in parser.twitter_names
    word_count = len(re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z0-9]+)?", " ".join(parser.text_parts)))
    canonical_url = parser.canonical_url
    canonical_problem = ""
    if parser.has_canonical:
        _, canonical_problem = _validated_canonical_url(canonical_url)

    issues: list[str] = []
    score = 100
    if not has_title:
        issues.append("Missing <title> tag")
        score -= 20
    if not parser.has_meta_description:
        issues.append("Missing <meta name='description'>")
        score -= 15
    if not parser.has_canonical:
        issues.append("Missing <link rel='canonical'>")
        score -= 15
    elif canonical_problem:
        reason = "placeholder host" if canonical_problem == "placeholder" else "not an absolute public http(s) URL"
        issues.append(f"Canonical URL is unusable ({reason}): {canonical_url}")
        score -= 20
    if not has_og_tags:
        issues.append("Missing required OpenGraph tags (og:title, og:description)")
        score -= 10
    if not has_twitter_tags:
        issues.append("Missing Twitter Card tag (twitter:card)")
        score -= 5
    if not parser.has_json_ld:
        issues.append("Missing JSON-LD structured data script")
        score -= 10
    if parser.h1_count != 1:
        issues.append(f"Expected exactly 1 <h1>, found {parser.h1_count}")
        score -= 15
    if parser.images_missing_alt > 0:
        issues.append(f"{parser.images_missing_alt} image(s) missing alt text")
        score -= min(10, parser.images_missing_alt * 5)

    score = max(0, min(100, score))
    return {
        "has_title": has_title,
        "title_length": title_length,
        "has_meta_description": parser.has_meta_description,
        "has_canonical": parser.has_canonical,
        "canonical_url": canonical_url,
        "canonical_url_problem": canonical_problem,
        "has_og_tags": has_og_tags,
        "has_twitter_tags": has_twitter_tags,
        "has_json_ld": parser.has_json_ld,
        "h1_count": parser.h1_count,
        "h2_count": parser.h2_count,
        "word_count": word_count,
        "internal_link_count": parser.internal_link_count,
        "images_missing_alt": parser.images_missing_alt,
        "score_0_100": score,
        "passed": score >= 80
        and has_title
        and parser.has_canonical
        and not canonical_problem
        and parser.h1_count == 1,
        "issues": issues,
    }


_BANNED_SLOP_PHRASES: tuple[str, ...] = (
    "delve into",
    "in today's fast-paced world",
    "tapestry of",
    "testament to",
    "game-changer",
    "it is important to note",
    "in conclusion",
    "at the end of the day",
    "unlock the power of",
    "ever-evolving landscape",
)


def _approx_syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    groups = re.findall(r"[aeiouy]{1,2}", w)
    return max(1, len(groups))


def audit_prose_readability_and_slop(markdown_text: str, primary_keyword: str = "") -> dict[str, Any]:
    """Deterministic readability & anti-AI-slop audit on Markdown prose (0 LLM tokens)."""
    text = str(markdown_text or "")
    # Strip YAML frontmatter if present
    body = re.sub(r"\A---\r?\n.*?\r?\n---\r?\n", "", text, count=1, flags=re.DOTALL)
    lines = body.splitlines()
    heading_count = sum(1 for ln in lines if re.match(r"^\s*#{1,6}\s+\S", ln))
    table_row_count = sum(1 for ln in lines if re.match(r"^\s*\|.*\|\s*$", ln))
    bullet_count = sum(1 for ln in lines if re.match(r"^\s*(?:[-*+]|\d+\.)\s+\S", ln))

    plain = re.sub(r"`{3}.*?`{3}", " ", body, flags=re.DOTALL)
    plain = re.sub(r"[#*_>`|~]", " ", plain)
    words = re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z0-9]+)?", plain)
    word_count = len(words)
    sentences = [s for s in re.split(r"[.!?]+(?:\s+|$)", plain) if re.search(r"[A-Za-z0-9]", s)]
    sentence_count = max(1, len(sentences)) if word_count > 0 else 0
    avg_sentence_words = round(word_count / sentence_count, 2) if sentence_count > 0 else 0.0
    total_syllables = sum(_approx_syllables(w) for w in words)
    flesch_reading_ease = (
        round(206.835 - 1.015 * (word_count / sentence_count) - 84.6 * (total_syllables / word_count), 2)
        if word_count > 0 and sentence_count > 0
        else 0.0
    )

    body_lower = body.lower()
    slop_phrase_hits = [p for p in _BANNED_SLOP_PHRASES if p in body_lower]

    kw = str(primary_keyword or "").strip().lower()
    if kw and word_count > 0:
        kw_count = len(re.findall(r"\b" + re.escape(kw) + r"\b", body_lower))
        primary_keyword_present = kw_count > 0
        keyword_density_pct = round((kw_count * len(kw.split()) / word_count) * 100.0, 2)
    else:
        primary_keyword_present = False
        keyword_density_pct = 0.0

    score = 100
    score -= min(60, len(slop_phrase_hits) * 12)
    if avg_sentence_words > 28:
        score -= 10
    if word_count < 30:
        score -= 10
    if kw and not primary_keyword_present:
        score -= 10
    score = max(0, min(100, score))

    return {
        "word_count": word_count,
        "sentence_count": sentence_count,
        "avg_sentence_words": avg_sentence_words,
        "flesch_reading_ease": flesch_reading_ease,
        "heading_count": heading_count,
        "table_row_count": table_row_count,
        "bullet_count": bullet_count,
        "slop_phrase_hits": slop_phrase_hits,
        "primary_keyword_present": primary_keyword_present,
        "keyword_density_pct": keyword_density_pct,
        "passed": len(slop_phrase_hits) == 0 and score >= 75,
        "score_0_100": score,
    }


def _invoke_lookup_callback(
    callback: Callable[..., dict[str, Any] | None],
    approval_id: str,
    target_ref: str,
    content_hash: str,
) -> dict[str, Any] | None:
    """Call an approval lookup/verifier callback supporting 1-arg or 3-arg signatures."""
    try:
        sig = inspect.signature(callback)
        pos_params = [
            p
            for p in sig.parameters.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
    except (TypeError, ValueError):
        return callback(approval_id)
    if has_varargs or len(pos_params) >= 3:
        return callback(approval_id, target_ref, content_hash)
    if len(pos_params) == 2:
        return callback(approval_id, target_ref)
    return callback(approval_id)


def run_pre_publish_gate(
    html_text: str,
    markdown_text: str,
    primary_keyword: str = "",
    media_pack: dict[str, Any] | None = None,
    human_review: dict[str, Any] | None = None,
    *,
    ledger_records: Iterable[dict[str, Any]] | None = None,
    lookup_approval: Callable[..., dict[str, Any] | None] | None = None,
    approval_ledger: Iterable[dict[str, Any]] | None = None,
    approval_verifier: Callable[[str, str, str], dict[str, Any] | None] | None = None,
    target_ref: str = "",
    content_sha256: str = "",
    content_hash: str = "",
    submitted_by: str = "",
    legacy_compat: bool = False,
    require_verified_approval: bool | None = None,
    require_ledger: bool | None = None,
) -> dict[str, Any]:
    """Unified one-shot pre-publish gate (0 LLM tokens) combining HTML SEO, prose quality, media hygiene, and ledger-verified human review."""
    html_audit = audit_rendered_html_seo(html_text)
    prose_audit = audit_prose_readability_and_slop(markdown_text, primary_keyword)
    blockers: list[str] = []

    if not html_audit["passed"]:
        blockers.extend(f"html: {iss}" for iss in html_audit["issues"])
    if not prose_audit["passed"]:
        if prose_audit["slop_phrase_hits"]:
            blockers.append(f"prose: slop_phrase_hits={prose_audit['slop_phrase_hits']}")
        if prose_audit["score_0_100"] < 75:
            blockers.append(f"prose: score_0_100={prose_audit['score_0_100']} (<75)")

    media_checked = isinstance(media_pack, dict)
    legacy_vendor_hits: list[str] = []
    media_score = 100
    if media_checked:
        serialized = json.dumps(media_pack, ensure_ascii=False).lower()
        for legacy in ("eleven" + "labs",):
            if legacy in serialized:
                legacy_vendor_hits.append(legacy)
        if legacy_vendor_hits:
            blockers.append(f"media: legacy_vendor_hits={legacy_vendor_hits}")
            media_score -= 40
    media_audit = {
        "checked": media_checked,
        "legacy_vendor_hits": legacy_vendor_hits,
        "score_0_100": max(0, media_score),
        "passed": len(legacy_vendor_hits) == 0,
    }

    hr = human_review if isinstance(human_review, dict) else {}
    computed_hash = compute_content_sha256(html_text, markdown_text)
    approval_id = str(hr.get("approval_id") or "").strip()
    arg_target_ref = str(target_ref or "").strip()
    hr_target_ref = str(hr.get("target_ref") or "").strip()
    req_target_ref = arg_target_ref or hr_target_ref
    arg_content_hash = str(content_hash or content_sha256 or "").strip().lower()
    hr_content_hash = str(hr.get("content_sha256") or hr.get("content_hash") or "").strip().lower()
    req_content_hash = arg_content_hash or hr_content_hash
    req_submitted_by = str(
        submitted_by or hr.get("submitted_by") or hr.get("requested_by") or hr.get("author") or hr.get("created_by") or ""
    ).strip()

    effective_ledger = ledger_records if ledger_records is not None else approval_ledger
    effective_lookup = lookup_approval if lookup_approval is not None else approval_verifier

    approved_by = ""
    approved_at = ""
    verified_principal = ""
    verified_target_ref = req_target_ref
    verified_content_hash = ""
    human_review_approved = False

    use_legacy_compat = bool(
        (
            legacy_compat
            or require_ledger is False
            or require_verified_approval is False
        )
        and require_verified_approval is not True
        and require_ledger is not True
    )

    if use_legacy_compat:
        legacy_by = str(hr.get("approved_by") or "").strip()
        legacy_at = str(hr.get("approved_at") or "").strip()
        if legacy_by and legacy_at:
            if req_submitted_by and req_submitted_by.lower() == legacy_by.lower():
                blockers.append("AWAITING_HUMAN_REVIEW: self-approval rejected (approver cannot match submitter)")
            else:
                human_review_approved = True
                approved_by = legacy_by
                approved_at = legacy_at
                verified_principal = str(hr.get("principal") or legacy_by).strip()
        else:
            blockers.append("AWAITING_HUMAN_REVIEW: human_review.approved_by and human_review.approved_at required")
    elif not approval_id:
        if hr.get("approved_by") or hr.get("approved_at"):
            blockers.append(
                "AWAITING_HUMAN_REVIEW: client-asserted approved_by/approved_at rejected; ledger-backed approval_id required"
            )
        else:
            blockers.append("AWAITING_HUMAN_REVIEW: ledger-backed human_review.approval_id required")
    else:
        matched: dict[str, Any] | None = None
        if callable(effective_lookup):
            matched = _invoke_lookup_callback(
                effective_lookup, approval_id, req_target_ref, req_content_hash or computed_hash
            )
        elif effective_ledger is not None:
            matched = next(
                (rec for rec in effective_ledger if isinstance(rec, dict) and rec.get("approval_id") == approval_id),
                None,
            )
        else:
            blockers.append(
                "AWAITING_HUMAN_REVIEW: approval_id cannot be verified without ledger_records or lookup_approval"
            )

        if matched is None or not isinstance(matched, dict):
            if callable(effective_lookup) or effective_ledger is not None:
                blockers.append(f"AWAITING_HUMAN_REVIEW: approval_id {approval_id!r} not found in approval ledger")
        else:
            rec_hr = matched.get("human_review") if isinstance(matched.get("human_review"), dict) else {}
            ledger_approved_by = str(rec_hr.get("approved_by") or matched.get("approved_by") or "").strip()
            ledger_approved_at = str(rec_hr.get("approved_at") or matched.get("approved_at") or "").strip()
            ledger_principal = str(
                matched.get("principal") or rec_hr.get("principal") or matched.get("actor") or ledger_approved_by
            ).strip()
            ledger_target_ref = str(matched.get("target_ref") or rec_hr.get("target_ref") or "").strip()
            ledger_content_hash = str(
                matched.get("content_sha256")
                or matched.get("content_hash")
                or rec_hr.get("content_sha256")
                or rec_hr.get("content_hash")
                or ""
            ).strip().lower()
            rec_status = str(matched.get("status") or "").strip().upper()
            rec_submitted_by = str(
                req_submitted_by
                or matched.get("submitted_by")
                or rec_hr.get("submitted_by")
                or matched.get("author")
                or ""
            ).strip()
            claimed_approved_by = str(hr.get("approved_by") or "").strip()

            disallowed_principals = {"anonymous", "anon", "unknown", "none", "null", "system", "bot", "auto", "self"}
            hr_blockers: list[str] = []
            if matched.get("revoked") is True or rec_status in ("REVOKED", "REJECTED", "EXPIRED"):
                hr_blockers.append(
                    f"AWAITING_HUMAN_REVIEW: ledger record {approval_id!r} is revoked/inactive"
                )
            if not (ledger_approved_by and ledger_approved_at):
                hr_blockers.append(
                    f"AWAITING_HUMAN_REVIEW: ledger record {approval_id!r} missing approved_by/approved_at"
                )
            if claimed_approved_by and ledger_approved_by and claimed_approved_by != ledger_approved_by:
                hr_blockers.append(
                    f"AWAITING_HUMAN_REVIEW: client-asserted approved_by {claimed_approved_by!r} does not match ledger record"
                )
            if rec_submitted_by and (
                rec_submitted_by.lower() == ledger_approved_by.lower()
                or rec_submitted_by.lower() == ledger_principal.lower()
            ):
                hr_blockers.append(
                    f"AWAITING_HUMAN_REVIEW: self-approval rejected for {approval_id!r} (approver matches submitter)"
                )
            if (
                ledger_approved_by.lower() in disallowed_principals
                or ledger_principal.lower() in disallowed_principals
                or ledger_approved_by.lower().endswith(".gserviceaccount.com")
                or ledger_principal.lower().endswith(".gserviceaccount.com")
                or ledger_principal.lower().startswith(("serviceaccount:", "svc:", "bot:", "automation:"))
            ):
                hr_blockers.append(
                    f"AWAITING_HUMAN_REVIEW: ledger record {approval_id!r} has non-human/disallowed principal"
                )
            if arg_target_ref and hr_target_ref and arg_target_ref != hr_target_ref:
                hr_blockers.append(
                    f"AWAITING_HUMAN_REVIEW: conflicting target_ref values ({arg_target_ref!r} vs {hr_target_ref!r})"
                )
            if not ledger_target_ref:
                hr_blockers.append(
                    f"AWAITING_HUMAN_REVIEW: ledger record {approval_id!r} missing target_ref binding"
                )
            elif (ledger_target_ref or req_target_ref) and ledger_target_ref != req_target_ref:
                hr_blockers.append(
                    f"AWAITING_HUMAN_REVIEW: target_ref mismatch (ledger={ledger_target_ref!r}, request={req_target_ref!r})"
                )
            if arg_content_hash and hr_content_hash and arg_content_hash != hr_content_hash:
                hr_blockers.append(
                    "AWAITING_HUMAN_REVIEW: conflicting content_sha256 values in request"
                )
            if req_content_hash:
                if req_content_hash != computed_hash:
                    hr_blockers.append(
                        "AWAITING_HUMAN_REVIEW: supplied content_sha256 does not match html_text/markdown_text"
                    )
                if not ledger_content_hash or ledger_content_hash != req_content_hash:
                    hr_blockers.append(
                        "AWAITING_HUMAN_REVIEW: ledger content_sha256 does not match requested content_sha256"
                    )
            if not ledger_content_hash:
                hr_blockers.append(
                    "AWAITING_HUMAN_REVIEW: ledger record missing content_sha256 binding"
                )
            elif ledger_content_hash != computed_hash:
                hr_blockers.append(
                    "AWAITING_HUMAN_REVIEW: ledger content_sha256 does not match deliverable content"
                )

            if hr_blockers:
                blockers.extend(hr_blockers)
            else:
                human_review_approved = True
                approved_by = ledger_approved_by
                approved_at = ledger_approved_at
                verified_principal = ledger_principal
                verified_target_ref = ledger_target_ref
                verified_content_hash = ledger_content_hash

    if media_checked:
        composite = round(
            html_audit["score_0_100"] * 0.45
            + prose_audit["score_0_100"] * 0.40
            + media_audit["score_0_100"] * 0.15,
            2,
        )
    else:
        composite = round(
            html_audit["score_0_100"] * 0.55 + prose_audit["score_0_100"] * 0.45,
            2,
        )

    content_clean = bool(html_audit["passed"] and prose_audit["passed"] and media_audit["passed"])
    ready_to_publish = bool(content_clean and human_review_approved and not blockers)
    publish_status = "APPROVED_FOR_PUBLISH" if ready_to_publish else "AWAITING_HUMAN_REVIEW"
    if ready_to_publish and composite >= 95:
        gate_band = "SHIP_READY_MASTERPIECE"
    elif ready_to_publish:
        gate_band = "SHIP_READY"
    else:
        gate_band = "BLOCKED"

    return {
        "ready_to_publish": ready_to_publish,
        "publish_status": publish_status,
        "gate_band": gate_band,
        "composite_gate_score": composite,
        "blockers": blockers,
        "human_review": {
            "approved": human_review_approved,
            "ledger_verified": bool(human_review_approved and bool(approval_id)),
            "approval_id": approval_id or None,
            "approved_by": approved_by or None,
            "approved_at": approved_at or None,
            "principal": verified_principal or None,
            "target_ref": verified_target_ref or None,
            "content_sha256": verified_content_hash or None,
            "content_hash": verified_content_hash or None,
        },
        "html_audit": html_audit,
        "prose_audit": prose_audit,
        "media_audit": media_audit,
    }


def validate_entity_schema_graph_2026(schema_input: dict[str, Any] | list[Any] | str) -> dict[str, Any]:
    """Deterministic 2026 Entity Schema @graph validator (0 LLM tokens). Accepts dict/list JSON-LD or HTML string."""
    graphs: list[Any] = []
    issues: list[str] = []

    if isinstance(schema_input, str):
        raw_s = schema_input.strip()
        if "<script" in raw_s.lower():
            blocks = re.findall(
                r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
                raw_s,
                flags=re.IGNORECASE | re.DOTALL,
            )
            if not blocks:
                issues.append("No <script type='application/ld+json'> block found")
            for blk in blocks:
                try:
                    graphs.append(json.loads(blk.strip().replace("<\\/", "</")))
                except Exception as exc:
                    issues.append(f"Invalid JSON-LD block: {exc}")
        elif raw_s:
            try:
                graphs.append(json.loads(raw_s))
            except Exception as exc:
                issues.append(f"Invalid JSON-LD string: {exc}")
    elif isinstance(schema_input, (dict, list)):
        graphs.append(schema_input)
    else:
        issues.append("Unsupported schema_input type")

    nodes: list[dict[str, Any]] = []
    has_schema_org_context = False
    for g in graphs:
        if isinstance(g, dict):
            ctx = str(g.get("@context") or "").lower()
            if "schema.org" in ctx:
                has_schema_org_context = True
            if isinstance(g.get("@graph"), list):
                nodes.extend(n for n in g["@graph"] if isinstance(n, dict))
            elif "@type" in g:
                nodes.append(g)
        elif isinstance(g, list):
            for item in g:
                if isinstance(item, dict):
                    if "schema.org" in str(item.get("@context") or "").lower():
                        has_schema_org_context = True
                    nodes.append(item)

    entity_types: list[str] = []
    retired_types_found: list[str] = []
    missing_type_count = 0
    missing_id_count = 0
    for n in nodes:
        t = n.get("@type")
        t_list = [str(x) for x in t] if isinstance(t, list) else ([str(t)] if t else [])
        if not t_list:
            missing_type_count += 1
        for tv in t_list:
            if tv not in entity_types:
                entity_types.append(tv)
            if tv in RETIRED_SCHEMA_TYPES and tv not in retired_types_found:
                retired_types_found.append(tv)
        if not n.get("@id"):
            missing_id_count += 1

    score = 100
    if not graphs or not nodes:
        issues.append("No JSON-LD @graph nodes found")
        score -= 40
    if graphs and not has_schema_org_context:
        issues.append("Missing https://schema.org @context")
        score -= 15
    if retired_types_found:
        issues.append(f"Retired 2026 schema types present: {retired_types_found}")
        score -= min(40, len(retired_types_found) * 20)
    if missing_type_count > 0:
        issues.append(f"{missing_type_count} node(s) missing @type")
        score -= min(15, missing_type_count * 5)
    if missing_id_count > 0:
        issues.append(f"{missing_id_count} node(s) missing @id")
        score -= min(10, missing_id_count * 2)

    score = max(0, min(100, score))
    return {
        "has_schema_org_context": has_schema_org_context,
        "node_count": len(nodes),
        "entity_types": entity_types,
        "retired_types_found": retired_types_found,
        "missing_type_count": missing_type_count,
        "missing_id_count": missing_id_count,
        "score_0_100": score,
        "passed": len(nodes) > 0 and has_schema_org_context and not retired_types_found and missing_type_count == 0,
        "issues": issues,
    }

PART_SPECS: tuple[tuple[str, str], ...] = (
    ("L4-901", "Intro (BLUF)"),
    ("L4-902", "Core Deep Dive"),
    ("L4-903", "Framework & Process"),
    ("L4-904", "Proof, Cases & Data"),
    ("L4-905", "Pitfalls & Advanced"),
    ("L4-906", "Conclusion & Next Step"),
)

MEDIA_PACK_SPEC: tuple[tuple[str, str], ...] = (
    ("L5-901", "visual_brand_art_direction"),
    ("L5-902", "hero_image"),
    ("L5-903", "editorial_illustrations"),
    ("L5-904", "infographics_data_viz"),
    ("L5-905", "pdp_narrative_gallery"),
    ("L5-906", "social_thumbnail_variants"),
    ("L5-907", "video_creative_brief"),
    ("L5-908", "video_scene_storyboard"),
    ("L5-909", "ai_video_generation_prompts"),
    ("L5-910", "voiceover_ssml_script"),
    ("L5-911", "voice_casting_and_prosody"),
    ("L5-912", "audio_sound_design_and_music_spec"),
    ("L5-913", "captions_srt_chapters_videoobject"),
    ("L5-914", "shortform_9x16_cutdowns"),
)

COMMERCE_PACK_SPEC: tuple[tuple[str, str], ...] = (
    ("L4-911", "agentic_commerce_feed_ucp_acp_merchant_center"),
    ("L6-901", "ssr_raw_html_parity_check"),
    ("L6-902", "cwv_field_p75_bundle"),
    ("L6-903", "shopify_web_pixel_audit"),
    ("L6-904", "pmax_governance_config"),
    ("L1-902", "google_update_window_tag"),
)

PLACEHOLDER_MARKERS: tuple[str, ...] = (
    "grounded specification #",
    "faq_human_ux_section item",
    "lorem ipsum",
    ":pending]",
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------
def _load_sibling(module_name: str, filename: str) -> Any:
    path = SCRIPT_DIR / filename
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    if not spec or not spec.loader:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _to_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


_PLACEHOLDER_ORIGIN_HOSTS = ("example.com", "example.org", "example.net")


def _field_value_text(value: Any) -> str:
    """Return a plain string from a value or a contract-shaped `{value: ...}` object."""
    if isinstance(value, dict):
        value = value.get("value")
    return str(value or "").strip()


def _public_origin_problem(raw: str) -> str:
    """Return '' for a usable public origin, else 'invalid' or 'placeholder'."""
    parsed = urllib.parse.urlsplit(raw)
    host = (parsed.hostname or "").rstrip(".").lower()
    if parsed.scheme.lower() not in ("http", "https") or not host:
        return "invalid"
    if parsed.username or parsed.password or parsed.query or parsed.fragment or re.search(r"\s", raw):
        return "invalid"
    if any(host == h or host.endswith("." + h) for h in _PLACEHOLDER_ORIGIN_HOSTS):
        return "placeholder"
    return ""


def _validated_public_origin(value: Any) -> tuple[str, str]:
    """Return (normalized_origin, problem). RFC 2606 placeholder hosts are rejected."""
    raw = _field_value_text(value)
    if not raw:
        return "", "missing"
    problem = _public_origin_problem(raw)
    return (raw.rstrip("/"), "") if not problem else ("", problem)


def _validated_canonical_url(value: Any) -> tuple[str, str]:
    """Return (canonical_url, problem). Rejects placeholder, credentialed or malformed URLs."""
    raw = _field_value_text(value)
    if not raw:
        return "", "missing"
    parsed = urllib.parse.urlsplit(raw)
    host = (parsed.hostname or "").rstrip(".").lower()
    if parsed.scheme.lower() not in ("http", "https") or not host:
        return "", "invalid"
    if parsed.username or parsed.password or parsed.fragment or re.search(r"\s", raw):
        return "", "invalid"
    if any(host == h or host.endswith("." + h) for h in _PLACEHOLDER_ORIGIN_HOSTS):
        return "", "placeholder"
    return raw, ""


def _norm_nl(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _truthy(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict, tuple, set)):
        return len(value) > 0
    return True


def _items_of(value: Any) -> list[Any]:
    """Return the list payload of a structured field (`items` / `faqs` / bare list)."""
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in ("items", "faqs", "questions"):
            if isinstance(value.get(key), list):
                return value[key]
    return []


def _humanize(slug: str) -> str:
    words = re.sub(r"[_\-]+", " ", str(slug)).strip().split()
    return " ".join(w.upper() if w.lower() in ("cta", "sla", "faq", "roi", "usp") else w.capitalize() for w in words)


def _esc(text: Any) -> str:
    return html_lib.escape(str(text), quote=True)


def _plain_inline(text: str) -> str:
    """Strip inline markdown so that heading text / callouts are plain."""
    t = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"(\*\*|__|`)", "", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)([^*]+?)(?<!\s)\*(?![\w*])", r"\1", t)
    return re.sub(r"\s+", " ", t).strip()


def _gfm_slug(text: str) -> str:
    t = _plain_inline(text).lower()
    t = re.sub(r"[^\w\s\-]", "", t, flags=re.UNICODE)
    t = re.sub(r"\s", "-", t.strip())
    return t or "section"


def _file_slug(text: str) -> str:
    t = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return t or "page"


class _SlugRegistry:
    """GFM-style unique anchor generator (foo, foo-1, foo-2 ...)."""

    def __init__(self) -> None:
        self._seen: dict[str, int] = {}

    def make(self, text: str) -> str:
        base = _gfm_slug(text)
        n = self._seen.get(base, 0)
        self._seen[base] = n + 1
        return base if n == 0 else f"{base}-{n}"


def _safe_url(url: str) -> str:
    u = url.strip()
    if re.match(r"^(https?://|mailto:|tel:|/|#|\./|\.\./)", u, flags=re.IGNORECASE):
        return u
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.\-]*:", u):
        return "#"  # reject javascript:, data:, etc.
    return u


# ---------------------------------------------------------------------------
# Minimal Markdown -> HTML renderer (headings, paragraphs, lists, tables, quotes, code)
# ---------------------------------------------------------------------------
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE_RE = re.compile(r"^\s*```")
_LIST_RE = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
_HR_RE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")


def _render_inline(text: str) -> str:
    codes: list[str] = []

    def stash_code(m: re.Match[str]) -> str:
        codes.append(f"<code>{html_lib.escape(m.group(1), quote=False)}</code>")
        return f"\x00{len(codes) - 1}\x00"

    s = re.sub(r"`([^`]+)`", stash_code, text)
    s = html_lib.escape(s, quote=False)

    def img(m: re.Match[str]) -> str:
        return f'<img src="{_esc(_safe_url(html_lib.unescape(m.group(2))))}" alt="{_esc(html_lib.unescape(m.group(1)))}" loading="lazy">'

    def link(m: re.Match[str]) -> str:
        return f'<a href="{_esc(_safe_url(html_lib.unescape(m.group(2))))}">{m.group(1)}</a>'

    s = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", img, s)
    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"__(.+?)__", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
    s = re.sub(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])", r"<em>\1</em>", s)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], s)


def _split_table_row(line: str) -> list[str]:
    row = line.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|"):
        row = row[:-1]
    return [c.strip() for c in row.split("|")]


def _render_list(lines: list[str], start: int) -> tuple[str, int]:
    """Render a (possibly nested) list starting at lines[start]; returns (html, next_index)."""
    m0 = _LIST_RE.match(lines[start])
    assert m0
    base_indent = len(m0.group(1).expandtabs(2))
    ordered = m0.group(2)[0].isdigit()
    tag = "ol" if ordered else "ul"
    out = [f"<{tag}>"]
    i = start
    while i < len(lines):
        m = _LIST_RE.match(lines[i])
        if not m:
            break
        indent = len(m.group(1).expandtabs(2))
        if indent < base_indent:
            break
        if indent > base_indent:
            break
        item_html = _render_inline(m.group(3))
        i += 1
        # nested list or continuation lines
        while i < len(lines):
            nxt = lines[i]
            nm = _LIST_RE.match(nxt)
            if nm and len(nm.group(1).expandtabs(2)) > base_indent:
                sub, i = _render_list(lines, i)
                item_html += sub
            elif nxt.strip() and not nm and nxt.startswith("  ") and not _HEADING_RE.match(nxt.strip()):
                item_html += " " + _render_inline(nxt.strip())
                i += 1
            else:
                break
        out.append(f"<li>{item_html}</li>")
    out.append(f"</{tag}>")
    return "".join(out), i


def md_to_html(md: str, heading_ids: Iterable[str] | None = None) -> str:
    """Render the Markdown subset used by the waterfall blueprints to semantic HTML."""
    ids = iter(heading_ids) if heading_ids is not None else None
    lines = _norm_nl(md).split("\n")
    out: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if _FENCE_RE.match(line):
            i += 1
            buf: list[str] = []
            while i < n and not _FENCE_RE.match(lines[i]):
                buf.append(lines[i])
                i += 1
            i += 1
            out.append(f"<pre><code>{html_lib.escape(chr(10).join(buf), quote=False)}</code></pre>")
            continue
        hm = _HEADING_RE.match(line.strip())
        if hm:
            level = len(hm.group(1))
            text = hm.group(2)
            hid = next(ids, None) if ids is not None else None
            id_attr = f' id="{_esc(hid)}"' if hid else ""
            out.append(f"<h{level}{id_attr}>{_render_inline(text)}</h{level}>")
            i += 1
            continue
        if _HR_RE.match(line):
            out.append("<hr>")
            i += 1
            continue
        if line.lstrip().startswith("|") and i + 1 < n and _TABLE_SEP_RE.match(lines[i + 1]):
            header = _split_table_row(line)
            i += 2
            rows: list[list[str]] = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(_split_table_row(lines[i]))
                i += 1
            th = "".join(f'<th scope="col">{_render_inline(c)}</th>' for c in header)
            tb = "".join(
                "<tr>" + "".join(f"<td>{_render_inline(c)}</td>" for c in r) + "</tr>" for r in rows
            )
            out.append(f"<table><thead><tr>{th}</tr></thead><tbody>{tb}</tbody></table>")
            continue
        if line.lstrip().startswith(">"):
            buf = []
            while i < n and lines[i].lstrip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            out.append(f"<blockquote>{md_to_html(chr(10).join(buf))}</blockquote>")
            continue
        if _LIST_RE.match(line):
            html_list, i = _render_list(lines, i)
            out.append(html_list)
            continue
        # paragraph
        buf = [line.strip()]
        i += 1
        while i < n:
            nxt = lines[i]
            if (
                not nxt.strip()
                or _FENCE_RE.match(nxt)
                or _HEADING_RE.match(nxt.strip())
                or _LIST_RE.match(nxt)
                or nxt.lstrip().startswith((">", "|"))
                or _HR_RE.match(nxt)
            ):
                break
            buf.append(nxt.strip())
            i += 1
        out.append(f"<p>{_render_inline(' '.join(buf))}</p>")
    return "\n".join(out)


def _extract_headings(md: str) -> list[tuple[int, str]]:
    """Headings in document order, using the same detection rules as md_to_html."""
    found: list[tuple[int, str]] = []
    in_fence = False
    for line in _norm_nl(md).split("\n"):
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        hm = _HEADING_RE.match(line.strip())
        if hm and not line.lstrip().startswith(">"):
            found.append((len(hm.group(1)), hm.group(2)))
    return found


# ---------------------------------------------------------------------------
# Input normalisation
# ---------------------------------------------------------------------------
def resolve_pipeline_state(obj: dict[str, Any]) -> dict[str, Any]:
    """Accepts a run_pipeline result, a run_stage result, a state dict, or a bare fields map."""
    if not isinstance(obj, dict):
        raise ValueError("pipeline result/state must be a JSON object")
    for key in ("pipeline_result", "state"):
        inner = obj.get(key)
        if isinstance(inner, dict) and (isinstance(inner.get("fields"), dict) or isinstance(inner.get("state"), dict)):
            return resolve_pipeline_state(inner)
    fields = obj.get("fields")
    if not isinstance(fields, dict):
        fields = {k: v for k, v in obj.items() if re.match(r"^L[1-7]-\d+$", str(k))}
    l1_000_raw = fields.get("L1-000") if isinstance(fields.get("L1-000"), dict) else {}
    ct_val = obj.get("content_type") or _to_text(fields.get("L1-901")) or "unknown"
    meta = {
        "content_type": ct_val,
        "webpage_kind": obj.get("webpage_kind") or _to_text(l1_000_raw.get("webpage_kind")) or ct_val,
        "keyword": obj.get("keyword") or _to_text(fields.get("L1-001")),
        "location": obj.get("location") or _to_text(fields.get("L1-002")),
        "analysis_date": obj.get("analysis_date") or "",
        "dry_run": bool(obj.get("dry_run", False)),
        "status": obj.get("status", ""),
        "masterpiece_score": obj.get("masterpiece_score"),
        "google_update_window": obj.get("google_update_window"),
        "site_base_url": obj.get("site_base_url") or _field_value_text(fields.get("L1-007")),
        "site_description": obj.get("site_description") or _to_text(fields.get("L1-903")),
        "canonical_url": obj.get("canonical_url") or "",
        "media_status": obj.get("media_status") or _to_text(fields.get("L6-516")).strip(),
        "defer_media": bool(obj.get("defer_media", False)),
    }
    return {"fields": fields, **meta}


def _parse_maybe_json(value: Any) -> Any:
    if isinstance(value, str) and value.strip().startswith(("{", "[")):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _build_site_dna_summary(state: dict[str, Any]) -> dict[str, Any]:
    """Extract subject-independent dynamic Site-DNA metadata from L1-000, L1-903, and L1-905."""
    f = state["fields"]
    l1_000 = _parse_maybe_json(f.get("L1-000"))
    l1_903 = f.get("L1-903")
    l1_905 = _parse_maybe_json(f.get("L1-905"))

    brief = l1_000 if isinstance(l1_000, dict) else {}
    dna = l1_905 if isinstance(l1_905, dict) else {}

    site_desc = (
        _to_text(l1_903).strip()
        or _to_text(brief.get("overall_site_description")).strip()
        or _to_text(state.get("site_description")).strip()
    )
    topics_raw = brief.get("topics")
    topics = [str(t).strip() for t in topics_raw if str(t).strip()] if isinstance(topics_raw, list) else []
    guardrails_raw = dna.get("compliance_guardrails")
    guardrails = (
        [str(g).strip() for g in guardrails_raw if str(g).strip()] if isinstance(guardrails_raw, list) else []
    )

    inferred_vertical = _to_text(dna.get("inferred_subject_vertical")).strip()
    brand_voice_persona = _to_text(dna.get("brand_voice_and_persona")).strip()
    adapted_system_directive = _to_text(dna.get("adapted_system_directive")).strip()
    adapted_prompt_framing = _to_text(dna.get("adapted_prompt_framing")).strip()
    visual_style_seed = _to_text(dna.get("visual_style_seed")).strip()
    is_regulated_ymyl = bool(dna.get("is_regulated_ymyl", False))

    l1_005 = _parse_maybe_json(f.get("L1-005"))
    sources_present = [fid for fid in ("L1-000", "L1-903", "L1-905") if _truthy(f.get(fid))]
    return {
        "overall_site_description": site_desc,
        "intake_mode": _to_text(brief.get("intake_mode")).strip(),
        "content_type_profile": _to_text(brief.get("content_type_profile")).strip() or state["content_type"],
        "main_keyword": _to_text(brief.get("main_keyword")).strip() or state["keyword"],
        "topics": topics,
        "desired_outcome": _to_text(brief.get("desired_outcome")).strip(),
        "target_market": _to_text(brief.get("target_market")).strip() or state["location"],
        "inferred_subject_vertical": inferred_vertical,
        "is_regulated_ymyl": is_regulated_ymyl,
        "brand_voice_and_persona": brand_voice_persona,
        "adapted_system_directive": adapted_system_directive,
        "adapted_prompt_framing": adapted_prompt_framing,
        "visual_style_seed": visual_style_seed,
        "compliance_guardrails": guardrails,
        "audience_and_persona_profile_present": _truthy(l1_005),
        "sources_present": sources_present,
        "has_site_dna": bool(site_desc or inferred_vertical or brand_voice_persona),
    }


def _score_of(state: dict[str, Any]) -> dict[str, Any]:
    score = state.get("masterpiece_score")
    if isinstance(score, dict) and "composite_score" in score:
        return score
    try:
        scorer = _load_sibling("wf2_masterpiece_for_assembler", "masterpiece_scorer.py")
        return scorer.score_pipeline_output(
            {
                "content_type": state["content_type"],
                "keyword": state["keyword"],
                "location": state["location"],
                "fields": state["fields"],
            }
        )
    except Exception as exc:  # scoring must never block delivery
        return {"composite_score": None, "tier": "UNSCORED", "error": str(exc)}


# ---------------------------------------------------------------------------
# JSON-LD (2026 active graph; retired FAQPage/HowTo are stripped)
# ---------------------------------------------------------------------------
def _retired_types_of(node: Any) -> list[str]:
    if not isinstance(node, dict):
        return []
    t = node.get("@type")
    types = t if isinstance(t, list) else [t]
    return [x for x in types if isinstance(x, str) and x in RETIRED_SCHEMA_TYPES]


def _is_retired_node(node: Any) -> bool:
    return bool(_retired_types_of(node))


def scrub_retired_schema(node: Any) -> tuple[Any, list[str]]:
    """Recursively drop FAQPage/HowTo nodes. Returns (clean_node, removed_type_names)."""
    removed: list[str] = []

    def walk(x: Any) -> Any:
        if isinstance(x, list):
            kept = []
            for el in x:
                if _is_retired_node(el):
                    removed.extend(_retired_types_of(el))
                    continue
                kept.append(walk(el))
            return kept
        if isinstance(x, dict):
            clean: dict[str, Any] = {}
            for k, v in x.items():
                if _is_retired_node(v):
                    removed.extend(_retired_types_of(v))
                    continue
                clean[k] = walk(v)
            return clean
        return x

    return walk(node), removed


_PLACEHOLDER_URL_RE = re.compile(
    r"^https?://(?:www\.)?(?:example\.com|example\.org|example\.net)(?P<path>/[^#]*)?(?P<frag>#.*)?$",
    re.IGNORECASE,
)


def _rewrite_placeholder_json_ld_urls(node: Any, canonical: str) -> Any:
    """Replace RFC 2606 placeholder origins (example.com/org/net) inside JSON-LD with the real canonical/origin."""
    if not canonical:
        return node
    parsed_can = urllib.parse.urlsplit(canonical)
    if not parsed_can.scheme or not parsed_can.netloc:
        return node
    origin = f"{parsed_can.scheme}://{parsed_can.netloc}"

    def _walk(val: Any) -> Any:
        if isinstance(val, str):
            m = _PLACEHOLDER_URL_RE.match(val.strip())
            if not m:
                return val
            path = m.group("path") or ""
            frag = m.group("frag") or ""
            frag_l = frag.lower()
            if path in ("", "/") and (not frag or frag_l in ("#organization", "#website", "#org", "#publisher")):
                return f"{origin}/{frag.lstrip('#') if False else ''}".rstrip("/") + frag
            if path in ("", "/") and frag:
                return f"{canonical}{frag}"
            return f"{canonical}{frag}"
        if isinstance(val, list):
            return [_walk(item) for item in val]
        if isinstance(val, dict):
            return {k: _walk(v) for k, v in val.items()}
        return val

    return _walk(node)


def build_json_ld(
    fields: dict[str, Any], title: str, description: str, canonical: str
) -> tuple[dict[str, Any], list[str], str]:
    """Returns (json_ld_graph, removed_retired_types, source)."""
    raw = fields.get("L4-910")
    candidate: Any = None
    source = "L4-910.json_ld"
    if isinstance(raw, dict):
        candidate = raw.get("json_ld")
        if isinstance(candidate, str):
            try:
                candidate = json.loads(candidate)
            except ValueError:
                candidate = None
        if not (isinstance(candidate, dict) and candidate.get("@graph")):
            nodes = [it for it in _items_of(raw) if isinstance(it, dict) and it.get("@type")]
            if nodes:
                candidate = {"@context": "https://schema.org", "@graph": nodes}
                source = "L4-910.items"
            else:
                candidate = None
    removed: list[str] = []
    if isinstance(candidate, dict):
        candidate, removed = scrub_retired_schema(candidate)
        candidate.setdefault("@context", "https://schema.org")
        graph = candidate.get("@graph")
        if isinstance(graph, list) and graph:
            if canonical:
                candidate = _rewrite_placeholder_json_ld_urls(candidate, canonical)
            return candidate, removed, source
    webpage: dict[str, Any] = {
        "@type": "WebPage",
        "name": title,
        "description": description,
        "inLanguage": "en",
    }
    if canonical:
        webpage["@id"] = f"{canonical}#webpage"
        webpage["url"] = canonical
    fallback = {"@context": "https://schema.org", "@graph": [webpage]}
    return fallback, removed, "fallback_webpage"


# ---------------------------------------------------------------------------
# Document model (single source of truth -> Markdown + HTML renderers)
# ---------------------------------------------------------------------------
_PART_TITLE_RE = re.compile(r"^(?:longform\s+)?part\s*0?\d+\b[^:\u2013\u2014]*[:\u2013\u2014]\s*(.+)$", re.IGNORECASE)


def _normalize_part(n: int, role: str, raw: str) -> tuple[str, str]:
    """Returns (clean_title, body_markdown) where body starts with an H2 'Part NN: ...' heading."""
    lines = _norm_nl(raw).strip().split("\n")
    first_idx = next((k for k, ln in enumerate(lines) if ln.strip()), None)
    heading_text = ""
    if first_idx is not None:
        hm = _HEADING_RE.match(lines[first_idx].strip())
        if hm:
            heading_text = _plain_inline(hm.group(2))
            lines = lines[first_idx + 1 :]
    pm = _PART_TITLE_RE.match(heading_text)
    remainder = pm.group(1).strip() if pm else heading_text
    if re.match(r"^part\s*0?\d+\b", remainder, flags=re.IGNORECASE):
        title = remainder
    else:
        title = f"Part {n:02d}: {remainder or role}"
    # demote stray H1s inside the body (the page owns the single H1)
    body_lines: list[str] = []
    in_fence = False
    for ln in lines:
        if _FENCE_RE.match(ln):
            in_fence = not in_fence
        if not in_fence:
            hm2 = _HEADING_RE.match(ln.strip())
            if hm2 and len(hm2.group(1)) == 1:
                ln = "## " + hm2.group(2)
        body_lines.append(ln)
    body = "\n".join(body_lines).strip()
    return title, f"## {title}\n\n{body}\n"


def _key_takeaway(body_md: str) -> str:
    """First concrete sentence (contains a digit) from the first prose paragraph(s)."""
    in_fence = False
    for block in re.split(r"\n\s*\n", body_md):
        b = block.strip()
        if not b or _FENCE_RE.match(b):
            in_fence = not in_fence if _FENCE_RE.match(b) else in_fence
            continue
        if b.startswith(("#", "|", ">", "-", "*", "+", "```")) or re.match(r"^\d+[.)]\s", b):
            continue
        plain = _plain_inline(b)
        for sentence in re.split(r"(?<=[.!?])\s+", plain):
            if re.search(r"\d", sentence) and 40 <= len(sentence) <= 260:
                return sentence
    return ""


def _link_target(item: dict[str, Any]) -> str:
    for key in ("href", "url", "target_url", "target", "path"):
        v = item.get(key)
        if isinstance(v, str) and v.strip() and re.match(r"^(https?://|/|#)", v.strip()):
            return v.strip()
    return ""


def _link_text(item: dict[str, Any]) -> str:
    for key in ("anchor_text", "anchor", "title", "label", "name"):
        v = item.get(key)
        if isinstance(v, str) and v.strip():
            return _plain_inline(v)
    return ""


def _asset_url(item: Any) -> str:
    if isinstance(item, dict):
        for key in ("asset_url", "image_url", "url", "src"):
            v = item.get(key)
            if isinstance(v, str) and re.match(r"^(https?://|/)", v.strip()):
                return v.strip()
    return ""


def _cta_section_for_context(context: str) -> str:
    c = context.lower()
    if "hero" in c or "above" in c or "top" in c:
        return "hero"
    if "offer" in c or "stack" in c or "guarantee" in c:
        return "offer"
    if "comparison" in c or "pricing" in c or "table" in c:
        return "part:3"
    if "proof" in c or "warranty" in c or "case" in c:
        return "part:4"
    if "conclusion" in c or "final" in c or "closing" in c or "bottom" in c:
        return "part:6"
    return "part:5"


def _flatten_text_field(val: Any) -> str:
    """Convert string, dict (label/text/copy/statement/summary), or list into clean human text."""
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, dict):
        for k in ("label", "text", "copy", "statement", "headline", "title", "summary", "description", "guarantee", "promise"):
            if isinstance(val.get(k), str) and val[k].strip():
                return val[k].strip()
        parts = [f"{_humanize(k)}: {_flatten_text_field(v)}" for k, v in val.items() if _flatten_text_field(v)]
        return "; ".join(parts)
    if isinstance(val, list):
        pieces = [_flatten_text_field(x) for x in val]
        return " \u2022 ".join(p for p in pieces if p)
    return str(val).strip()


def _extract_offer_stack(offer_raw: Any) -> tuple[str, str]:
    """Build mid-page Conversion Offer Stack Markdown and dedicated Risk-Reversal Guarantee text."""
    offer = _parse_maybe_json(offer_raw)
    if not (isinstance(offer, dict) and _truthy(offer)):
        return "", ""

    lines = ["## Conversion Offer Stack", ""]
    summary_txt = _flatten_text_field(offer.get("summary") or offer.get("overview"))
    if summary_txt:
        lines += [summary_txt, ""]

    for label, key in (
        ("Core offer", "core_offer"),
        ("Core deliverable", "core_deliverable"),
        ("Pricing framing", "pricing_framing"),
        ("Timeline promise", "timeline_promise"),
        ("Timeline", "timeline"),
    ):
        txt = _flatten_text_field(offer.get(key))
        if txt and not any(txt in ln for ln in lines):
            lines.append(f"- **{label}:** {txt}")

    for anchor_key in ("value_anchors", "included_components", "bonuses", "deliverables", "cta_ladder"):
        anchors = offer.get(anchor_key)
        if isinstance(anchors, list):
            for it in anchors:
                if isinstance(it, str) and it.strip():
                    lines.append(f"- {it.strip()}")
                elif isinstance(it, dict):
                    nm = _flatten_text_field(it.get("title") or it.get("name") or it.get("component") or it.get("label") or it.get("step"))
                    val_str = _flatten_text_field(it.get("value") or it.get("benefit") or it.get("description") or it.get("deliverable") or it.get("cta"))
                    if nm and val_str:
                        lines.append(f"- **{nm}** \u2014 {val_str}")
                    elif nm or val_str:
                        lines.append(f"- {nm or val_str}")

    for list_key in ("items", "tiers", "pricing_tiers", "offer_components", "offer_stack", "packages"):
        seq = offer.get(list_key)
        if not isinstance(seq, list):
            continue
        for it in seq:
            if isinstance(it, str) and it.strip():
                lines.append(f"- {it.strip()}")
            elif isinstance(it, dict):
                name = _flatten_text_field(it.get("tier") or it.get("name") or it.get("title") or it.get("label"))
                rest = [
                    f"**{_humanize(k)}:** {_flatten_text_field(v)}"
                    for k, v in it.items()
                    if k not in ("tier", "name", "title", "label", "index") and _flatten_text_field(v)
                ]
                if name or rest:
                    lines.append(f"- **{name or 'Offer'}** \u2014 " + "; ".join(rest))

    guarantee_txt = _flatten_text_field(
        offer.get("risk_reversal_guarantee") or offer.get("risk_reversal") or offer.get("guarantee")
    )
    if len(lines) <= 2 and not guarantee_txt:
        _meta_skip = {"summary", "overview", "confidence", "status", "notes"}
        for k, v in offer.items():
            if k in _meta_skip:
                continue
            txt = _flatten_text_field(v)
            if txt:
                lines.append(f"- **{_humanize(k)}:** {txt}")
    if guarantee_txt:
        lines += ["", f"> **Risk-Reversal Guarantee:** {guarantee_txt}"]

    if len(lines) <= 2:
        return "", ""
    return "\n".join(lines).strip() + "\n", guarantee_txt


def _extract_microcopy_items(micro_raw: Any) -> list[dict[str, str]]:
    """Extract normalized objection-snapping microcopy entries from L4-908 across list AND dict-keyed JSON shapes."""
    obj = _parse_maybe_json(micro_raw)
    candidates: list[Any] = []
    if isinstance(obj, list):
        candidates = obj
    elif isinstance(obj, dict):
        for key in ("items", "microcopy_blocks", "cta_microcopy", "microcopy_items", "objections", "ctas"):
            if isinstance(obj.get(key), list):
                candidates = obj[key]
                break
    out: list[dict[str, str]] = []
    for it in candidates:
        if isinstance(it, str) and it.strip():
            out.append({"context": "CTA", "microcopy": it.strip()})
        elif isinstance(it, dict):
            mc = _flatten_text_field(
                it.get("microcopy") or it.get("copy") or it.get("text") or it.get("rebuttal") or it.get("answer")
            )
            if mc:
                ctx = _flatten_text_field(
                    it.get("cta_context") or it.get("placement") or it.get("context") or it.get("objection") or it.get("slot")
                ) or "CTA"
                out.append({"context": ctx, "microcopy": mc})
    # Fallback for dict-keyed placements (e.g., {"hero_cta": "...", "offer_cta": {...}, "footer_cta": "..."})
    if not out and isinstance(obj, dict):
        _skip_keys = {"summary", "confidence", "status", "notes", "version", "metadata"}
        for k, v in obj.items():
            if k in _skip_keys or v is None:
                continue
            mc = _flatten_text_field(v)
            if mc:
                out.append({"context": _humanize(k), "microcopy": mc})
    return out


_EDITORIAL_ARCHETYPES: frozenset[str] = frozenset({"informational_blog", "technical_deep_dive"})


def _build_document(state: dict[str, Any], site_base_url: str | None, score: dict[str, Any]) -> dict[str, Any]:
    f: dict[str, Any] = state["fields"]
    keyword = state["keyword"]
    location = state["location"]
    is_editorial = state["content_type"] in _EDITORIAL_ARCHETYPES
    warnings: list[str] = []

    hero_parsed = _parse_maybe_json(f.get("L3-904"))
    hero_raw = hero_parsed if isinstance(hero_parsed, dict) else {}
    meta_title = _to_text(f.get("L4-301")).strip()
    meta_desc = _to_text(f.get("L4-302")).strip()
    h1 = (
        _flatten_text_field(hero_raw.get("headline") or hero_raw.get("hero_headline") or hero_raw.get("title"))
        or _to_text(f.get("L4-345")).strip()
        or meta_title
        or _humanize(keyword or "Masterpiece Page")
    )
    seo_title = meta_title or h1
    subheadline = (
        _flatten_text_field(hero_raw.get("subheadline") or hero_raw.get("subhead") or hero_raw.get("value_proposition"))
        or _to_text(f.get("L4-321")).strip()
        or meta_desc
    )
    description = meta_desc or _plain_inline(subheadline)
    slug = _to_text(f.get("L4-303")).strip() or _file_slug(f"{keyword} {location}")
    slug = _file_slug(slug)

    raw_base = site_base_url or state.get("site_base_url") or os.getenv("SITE_BASE_URL") or ""
    base, base_problem = _validated_public_origin(raw_base)
    if base_problem:
        raw_base_text = _field_value_text(raw_base)
        if base_problem == "placeholder":
            warnings.append(
                f"site_base_url {raw_base_text!r} is an RFC 2606 placeholder host; canonical/og:url were omitted."
            )
        else:
            warnings.append(
                "No valid site_base_url (L1-007 / SITE_BASE_URL); canonical/og:url were omitted instead of "
                "fabricating a placeholder origin."
            )
    canonical = ""
    raw_canonical = state.get("canonical_url") or ""
    if raw_canonical:
        canonical, canonical_problem = _validated_canonical_url(raw_canonical)
        if canonical_problem:
            warnings.append(
                f"canonical_url {_field_value_text(raw_canonical)!r} is not a usable public URL "
                f"({canonical_problem}); canonical omitted."
            )
    if not canonical and base:
        canonical = f"{base}/{slug}"

    registry = _SlugRegistry()
    registry.make(h1)  # the H1
    registry.make("Table of Contents")

    # ---- Parts 01-06
    parts: list[dict[str, Any]] = []
    missing_parts: list[str] = []
    for idx, (fid, role) in enumerate(PART_SPECS, start=1):
        raw = f.get(fid)
        if not (isinstance(raw, str) and raw.strip()):
            missing_parts.append(fid)
            continue
        title, body = _normalize_part(idx, role, raw)
        heads = _extract_headings(body)
        ids = [registry.make(text) for _, text in heads]
        parts.append(
            {
                "n": idx,
                "field_id": fid,
                "role": role,
                "title": title,
                "body_md": body,
                "heading_ids": ids,
                "headings": [(lvl, _plain_inline(t), hid) for (lvl, t), hid in zip(heads, ids)],
                "takeaway": _key_takeaway(body),
                "related": [],
                "ctas": [],
                "visuals": [],
            }
        )
    if missing_parts:
        warnings.append(f"Missing long-form parts: {missing_parts}.")
    part_by_n = {p["n"]: p for p in parts}

    # ---- Mid-page Conversion Offer Stack & Risk-Reversal Guarantee (L3-905)
    offer_md, offer_guarantee = _extract_offer_stack(f.get("L3-905"))
    offer_id = registry.make("Conversion Offer Stack") if offer_md else ""
    offer_after_part = 3 if 3 in part_by_n else (parts[len(parts) // 2]["n"] if parts else 0)

    # ---- FAQ (L4-907)
    faq_items: list[dict[str, str]] = []
    for it in _items_of(_parse_maybe_json(f.get("L4-907"))):
        if isinstance(it, dict) and _to_text(it.get("question")).strip() and _to_text(it.get("answer")).strip():
            faq_items.append(
                {
                    "question": _plain_inline(_to_text(it["question"])),
                    "answer": _to_text(it["answer"]).strip(),
                    "grounded_in": _to_text(it.get("grounded_in")).strip(),
                }
            )
    faq_id = registry.make("Frequently Asked Questions") if faq_items else ""
    for it in faq_items:
        it["id"] = registry.make(it["question"])
    if not faq_items:
        warnings.append("L4-907 FAQ missing or empty; FAQ section omitted.")
    elif not 10 <= len(faq_items) <= 15:
        warnings.append(f"L4-907 has {len(faq_items)} FAQs; target range is 10-15.")

    # ---- CTA / Hero (L3-904) + Objection-Snapping Microcopy (L4-908)
    raw_cta = hero_raw.get("primary_cta") or hero_raw.get("cta") or hero_raw.get("cta_text")
    cta_label = _flatten_text_field(raw_cta) or _to_text(f.get("L4-322")).strip()
    cta_url_candidate = (
        (raw_cta.get("url") or raw_cta.get("href")) if isinstance(raw_cta, dict) else None
    ) or hero_raw.get("cta_url")

    micro_items = _extract_microcopy_items(f.get("L4-908"))
    hero_micro: list[str] = []
    hero_mc_txt = _flatten_text_field(hero_raw.get("objection_microcopy") or hero_raw.get("microcopy"))
    if hero_mc_txt:
        hero_micro.append(hero_mc_txt)
    offer_ctas: list[dict[str, str]] = []
    section_ctas: dict[str, list[dict[str, str]]] = {}
    for mi in micro_items:
        target = _cta_section_for_context(mi["context"])
        if target == "hero":
            if mi["microcopy"] not in hero_micro:
                hero_micro.append(mi["microcopy"])
        elif target == "offer":
            offer_ctas.append(mi)
        else:
            section_ctas.setdefault(target, []).append(mi)

    if cta_url_candidate and _link_target({"url": cta_url_candidate}):
        cta_href = str(cta_url_candidate).strip()
    elif offer_id:
        cta_href = f"#{offer_id}"
    elif parts:
        cta_href = f"#{parts[-1]['heading_ids'][0]}"
    elif faq_id:
        cta_href = f"#{faq_id}"
    else:
        cta_href = "#"

    trust_proof = _flatten_text_field(
        hero_raw.get("trust_proof") or hero_raw.get("proof_bar") or hero_raw.get("social_proof")
    )
    hero_items = []
    for it in _items_of(hero_raw):
        if isinstance(it, dict):
            copy_txt = _flatten_text_field(it.get("copy") or it.get("text") or it.get("value") or it.get("description"))
            slot_val = _to_text(it.get("slot") or it.get("label") or it.get("name"))
            if copy_txt and slot_val not in ("primary_cta", "trust_proof"):
                hero_items.append({"label": _humanize(slot_val or "outcome"), "copy": copy_txt})
    if not hero_raw and not is_editorial:
        warnings.append("L3-904 hero absent for this content type; hero derived from meta/headline fields.")

    for target, cards in section_ctas.items():
        if target.startswith("part:"):
            n = int(target.split(":")[1])
            if n in part_by_n:
                part_by_n[n]["ctas"].extend(cards)
            elif parts:
                parts[-1]["ctas"].extend(cards)
    if offer_ctas and not offer_md and parts:
        parts[-1]["ctas"].extend(offer_ctas)
        offer_ctas = []

    # ---- Internal links (L3-903): only render items that carry a real target
    links = []
    for it in _items_of(_parse_maybe_json(f.get("L3-903"))):
        if isinstance(it, dict) and _link_target(it) and _link_text(it):
            links.append({"text": _link_text(it), "href": _link_target(it), "part": it.get("source_part") or it.get("part")})
    if _items_of(_parse_maybe_json(f.get("L3-903"))) and not links:
        warnings.append("L3-903 internal-link items carry no resolvable href/url; no contextual links rendered.")
    for k, lk in enumerate(links):
        pn = lk["part"] if isinstance(lk["part"], int) else None
        if pn is None and isinstance(lk["part"], str):
            m = re.search(r"(?:90|part\s*0?)([1-6])", lk["part"], flags=re.IGNORECASE)
            pn = int(m.group(1)) if m else None
        target_part = part_by_n.get(pn or 0) or (parts[k % len(parts)] if parts else None)
        if target_part and len(target_part["related"]) < 3:
            target_part["related"].append(lk)

    # ---- Visual placement markers
    hero_visual = None
    hero_items_media = _items_of(f.get("L5-902"))
    if isinstance(f.get("L5-902"), dict) or hero_items_media:
        first = hero_items_media[0] if hero_items_media and isinstance(hero_items_media[0], dict) else {}
        hero_visual = {"field_id": "L5-902", "role": "hero", "item": first}

    def place(fid: str, role: str, order: tuple[int, ...], limit: int) -> None:
        its = [it for it in _items_of(f.get(fid)) if isinstance(it, dict)][:limit]
        for k, it in enumerate(its):
            pn = order[k % len(order)]
            target = part_by_n.get(pn) or (parts[min(k, len(parts) - 1)] if parts else None)
            if target:
                target["visuals"].append({"field_id": fid, "role": role, "item": it})

    place("L5-903", "editorial_illustration", (2, 3, 5), 3)
    place("L5-904", "infographic", (4, 2), 2)

    return {
        "h1": h1,
        "seo_title": seo_title,
        "description": description,
        "subheadline": subheadline,
        "slug": slug,
        "canonical": canonical,
        "content_type": state["content_type"],
        "webpage_kind": state.get("webpage_kind", state["content_type"]),
        "is_editorial": is_editorial,
        "keyword": keyword,
        "location": location,
        "score": score,
        "cta_label": cta_label,
        "cta_href": cta_href,
        "hero_micro": hero_micro,
        "trust_proof": trust_proof,
        "hero_items": hero_items,
        "hero_visual": hero_visual,
        "parts": parts,
        "missing_parts": missing_parts,
        "offer_md": offer_md,
        "offer_id": offer_id,
        "offer_after_part": offer_after_part,
        "offer_guarantee": offer_guarantee,
        "offer_ctas": offer_ctas,
        "faq": faq_items,
        "faq_id": faq_id,
        "toc_id": _gfm_slug("Table of Contents"),
        "warnings": warnings,
        "og_title": _to_text(f.get("L4-341")).strip() or seo_title,
        "og_description": _to_text(f.get("L4-342")).strip() or description,
    }


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------
def _toc_entries(doc: dict[str, Any]) -> list[tuple[int, str, str]]:
    entries: list[tuple[int, str, str]] = []
    offer_inserted = False
    for p in doc["parts"]:
        for k, (lvl, text, hid) in enumerate(p["headings"]):
            if k == 0:
                entries.append((1, text, hid))
            elif lvl == 3:
                entries.append((2, text, hid))
        if doc["offer_id"] and not offer_inserted and p["n"] == doc["offer_after_part"]:
            entries.append((1, "Conversion Offer Stack", doc["offer_id"]))
            offer_inserted = True
    if doc["offer_id"] and not offer_inserted:
        entries.append((1, "Conversion Offer Stack", doc["offer_id"]))
    if doc["faq_id"]:
        entries.append((1, "Frequently Asked Questions", doc["faq_id"]))
    return entries


def _visual_comment(v: dict[str, Any]) -> str:
    it = v["item"] if isinstance(v.get("item"), dict) else {}
    dims = ""
    if isinstance(it.get("width"), int) and isinstance(it.get("height"), int):
        dims = f" | {it['width']}x{it['height']}"
    slot = _to_text(it.get("slot")) or v["role"]
    return f"<!-- visual-placement: {v['field_id']} | {v['role']} | slot={slot}{dims} -->"


def _yaml_scalar(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    return json.dumps(str(v), ensure_ascii=False)


def render_markdown(doc: dict[str, Any]) -> str:
    score = doc["score"].get("composite_score")
    fm = [
        "---",
        f"title: {_yaml_scalar(doc['h1'])}",
        f"seo_title: {_yaml_scalar(doc['seo_title'])}",
        f"meta_description: {_yaml_scalar(doc['description'])}",
        f"slug: {_yaml_scalar(doc['slug'])}",
        f"canonical_url: {_yaml_scalar(doc['canonical'])}",
        f"content_type: {_yaml_scalar(doc['content_type'])}",
        f"webpage_kind: {_yaml_scalar(doc.get('webpage_kind', doc['content_type']))}",
        f"keyword: {_yaml_scalar(doc['keyword'])}",
        f"location: {_yaml_scalar(doc['location'])}",
        f"masterpiece_composite_score: {_yaml_scalar(score)}",
        "---",
        "",
    ]
    out = ["\n".join(fm), f"# {doc['h1']}", ""]
    if doc["hero_visual"]:
        out += [_visual_comment(doc["hero_visual"]), ""]
    if doc["subheadline"]:
        out += [f"**{_plain_inline(doc['subheadline'])}**", ""]
    if doc["cta_label"]:
        out.append(f"[**{_plain_inline(doc['cta_label'])}**]({doc['cta_href']})  ")
    for mc in doc["hero_micro"]:
        out.append(f"*{mc}*  ")
    if doc["cta_label"] or doc["hero_micro"]:
        out.append("")
    if doc["trust_proof"]:
        out += [f"**Proof:** {doc['trust_proof']}", ""]
    for it in doc["hero_items"]:
        out.append(f"- **{it['label']}:** {it['copy']}")
    if doc["hero_items"]:
        out.append("")

    out += ["## Table of Contents", ""]
    for depth, text, hid in _toc_entries(doc):
        out.append(f"{'  ' * (depth - 1)}- [{text}](#{hid})")
    out.append("")

    offer_rendered = False
    for p in doc["parts"]:
        out += [p["body_md"].rstrip(), ""]
        if p["takeaway"]:
            out += [f"> **Key takeaway:** {p['takeaway']}", ""]
        for v in p["visuals"]:
            out += [_visual_comment(v), ""]
        for c in p["ctas"]:
            if doc["cta_label"]:
                out += [f"> [**{_plain_inline(doc['cta_label'])}**]({doc['cta_href']})  ", f"> *{c['microcopy']}*", ""]
            else:
                out += [f"> **{c['context']}:** {c['microcopy']}", ""]
        if p["related"]:
            links = " \u00b7 ".join(f"[{lk['text']}]({lk['href']})" for lk in p["related"])
            out += [f"> **Related reading:** {links}", ""]
        if doc["offer_md"] and not offer_rendered and p["n"] == doc["offer_after_part"]:
            out += [doc["offer_md"].rstrip(), ""]
            for oc in doc["offer_ctas"]:
                if doc["cta_label"]:
                    out += [f"> [**{_plain_inline(doc['cta_label'])}**]({doc['cta_href']})  ", f"> *{oc['microcopy']}*", ""]
                else:
                    out += [f"> **{oc['context']}:** {oc['microcopy']}", ""]
            offer_rendered = True

    if doc["offer_md"] and not offer_rendered:
        out += [doc["offer_md"].rstrip(), ""]
        for oc in doc["offer_ctas"]:
            if doc["cta_label"]:
                out += [f"> [**{_plain_inline(doc['cta_label'])}**]({doc['cta_href']})  ", f"> *{oc['microcopy']}*", ""]
            else:
                out += [f"> **{oc['context']}:** {oc['microcopy']}", ""]
    if doc["faq"]:
        out += ["## Frequently Asked Questions", ""]
        for it in doc["faq"]:
            out += [f"### {it['question']}", "", it["answer"], ""]
            if it["grounded_in"]:
                out += [f"*Grounded in {_grounded_label(it['grounded_in'])}.*", ""]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).rstrip() + "\n"


def _grounded_label(grounded_in: str) -> str:
    m = re.search(r"L4-90([1-6])", grounded_in)
    if m:
        return f"Part {int(m.group(1)):02d}"
    return grounded_in


_CSS = (
    "body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;line-height:1.65;color:#14213d;"
    "max-width:52rem;margin:0 auto;padding:1rem}"
    "header.hero{padding:1.5rem 0;border-bottom:1px solid #d9dee8}"
    ".cta-card{border:1px solid #1d4ed8;border-radius:.5rem;padding:1rem;margin:1rem 0;background:#f5f8ff}"
    ".cta-button{display:inline-block;background:#1d4ed8;color:#fff;padding:.7rem 1.2rem;border-radius:.4rem;"
    "font-weight:700;text-decoration:none}"
    ".microcopy{font-size:.9rem;margin:.5rem 0 0}"
    ".callout{border-left:4px solid #1d4ed8;padding:.5rem 1rem;margin:1.25rem 0;background:#f8fafc}"
    "table{border-collapse:collapse;width:100%}th,td{border:1px solid #d9dee8;padding:.4rem .6rem;text-align:left}"
    "details{border:1px solid #d9dee8;border-radius:.4rem;padding:.6rem 1rem;margin:.6rem 0}"
    "summary{cursor:pointer;font-weight:600}.visual-slot{min-height:0}"
)


def _render_cta_card(doc: dict[str, Any], microcopy: list[str], context: str = "") -> str:
    parts = ['<aside class="cta-card" aria-label="Call to action">']
    if doc["cta_label"]:
        parts.append(f'<a class="cta-button" href="{_esc(_safe_url(doc["cta_href"]))}">{_render_inline(doc["cta_label"])}</a>')
    elif context:
        parts.append(f"<strong>{_esc(context)}:</strong>")
    for mc in microcopy:
        parts.append(f'<p class="microcopy"><em>{_render_inline(mc)}</em></p>')
    parts.append("</aside>")
    return "".join(parts)


def _visual_html(v: dict[str, Any]) -> str:
    it = v["item"] if isinstance(v.get("item"), dict) else {}
    slot = _to_text(it.get("slot")) or v["role"]
    attrs = f'data-field="{_esc(v["field_id"])}" data-role="{_esc(v["role"])}" data-slot="{_esc(slot)}"'
    if isinstance(it.get("width"), int) and isinstance(it.get("height"), int):
        attrs += f' data-width="{it["width"]}" data-height="{it["height"]}"'
    url = _asset_url(it)
    if url:
        alt = _to_text(it.get("alt_text")) or _humanize(slot)
        return (
            f"{_visual_comment(v)}\n<figure {attrs}><img src=\"{_esc(_safe_url(url))}\" alt=\"{_esc(alt)}\" loading=\"lazy\">"
            f"<figcaption>{_esc(alt)}</figcaption></figure>"
        )
    return f'{_visual_comment(v)}\n<div class="visual-slot" {attrs} aria-hidden="true"></div>'


def render_html(doc: dict[str, Any], json_ld: dict[str, Any], og_image: str = "") -> str:
    head_tags = compile_seo_head_tags(
        {
            "title": doc["seo_title"],
            "description": doc["description"],
            "canonical_url": doc["canonical"],
            "og_type": "article",
            "og_title": doc["og_title"],
            "og_description": doc["og_description"],
            "og_image": og_image,
            "json_ld_graph": json_ld,
        }
    )
    head = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        head_tags,
        f"<style>{_CSS}</style>",
        "</head>",
        "<body>",
    ]

    header_cls = "editorial-header" if doc.get("is_editorial") else "hero"
    body: list[str] = [f'<header class="{header_cls}">', f"<h1>{_render_inline(doc['h1'])}</h1>"]
    if doc["hero_visual"]:
        body.append(_visual_html(doc["hero_visual"]))
    if doc["subheadline"]:
        body.append(f"<p><strong>{_render_inline(_plain_inline(doc['subheadline']))}</strong></p>")
    if doc["cta_label"] or doc["hero_micro"]:
        body.append(_render_cta_card(doc, doc["hero_micro"], "Hero"))
    if doc["trust_proof"]:
        body.append(f"<p><strong>Proof:</strong> {_render_inline(doc['trust_proof'])}</p>")
    if doc["hero_items"]:
        body.append(
            "<ul>"
            + "".join(f"<li><strong>{_esc(it['label'])}:</strong> {_render_inline(it['copy'])}</li>" for it in doc["hero_items"])
            + "</ul>"
        )
    body.append("</header>")

    toc = ['<nav aria-label="Table of Contents">', "<h2>Table of Contents</h2>", "<ul>"]
    depth_open = False
    for depth, text, hid in _toc_entries(doc):
        li = f'<a href="#{_esc(hid)}">{_esc(text)}</a>'
        if depth == 2:
            if not depth_open:
                toc.append("<ul>")
                depth_open = True
            toc.append(f"<li>{li}</li>")
        else:
            if depth_open:
                toc.append("</ul>")
                depth_open = False
            toc.append(f"<li>{li}</li>")
    if depth_open:
        toc.append("</ul>")
    toc += ["</ul>", "</nav>"]
    body += toc

    body += ["<main>", "<article>"]
    offer_rendered_html = False
    for p in doc["parts"]:
        sec = ["<section>", md_to_html(p["body_md"], p["heading_ids"])]
        if p["takeaway"]:
            sec.append(f'<aside class="callout" role="note"><strong>Key takeaway:</strong> {_render_inline(p["takeaway"])}</aside>')
        for v in p["visuals"]:
            sec.append(_visual_html(v))
        for c in p["ctas"]:
            sec.append(_render_cta_card(doc, [c["microcopy"]], c["context"]))
        if p["related"]:
            links = " &middot; ".join(f'<a href="{_esc(_safe_url(lk["href"]))}">{_esc(lk["text"])}</a>' for lk in p["related"])
            sec.append(f'<aside class="callout"><strong>Related reading:</strong> {links}</aside>')
        sec.append("</section>")
        body.append("\n".join(sec))
        if doc["offer_md"] and not offer_rendered_html and p["n"] == doc["offer_after_part"]:
            offer_sec = ['<section class="offer-stack">', md_to_html(doc["offer_md"], [doc["offer_id"]])]
            for oc in doc["offer_ctas"]:
                offer_sec.append(_render_cta_card(doc, [oc["microcopy"]], oc["context"]))
            offer_sec.append("</section>")
            body.append("\n".join(offer_sec))
            offer_rendered_html = True
    if doc["offer_md"] and not offer_rendered_html:
        offer_sec = ['<section class="offer-stack">', md_to_html(doc["offer_md"], [doc["offer_id"]])]
        for oc in doc["offer_ctas"]:
            offer_sec.append(_render_cta_card(doc, [oc["microcopy"]], oc["context"]))
        offer_sec.append("</section>")
        body.append("\n".join(offer_sec))
    if doc["faq"]:
        faq = ["<section>", f'<h2 id="{_esc(doc["faq_id"])}">Frequently Asked Questions</h2>']
        for it in doc["faq"]:
            ans = md_to_html(it["answer"])
            src = (
                f"<p><em>Grounded in {_esc(_grounded_label(it['grounded_in']))}.</em></p>" if it["grounded_in"] else ""
            )
            faq.append(
                f'<details id="{_esc(it["id"])}"><summary>{_esc(it["question"])}</summary>{ans}{src}</details>'
            )
        faq.append("</section>")
        body.append("\n".join(faq))
    body += ["</article>", "</main>", "</body>", "</html>"]
    return "\n".join(head + body) + "\n"


# ---------------------------------------------------------------------------
# Token parity (SSR readability with JS disabled)
# ---------------------------------------------------------------------------
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _md_visible_tokens(md: str) -> Counter[str]:
    t = re.sub(r"\A---\n.*?\n---\n", "", md, flags=re.DOTALL)
    t = re.sub(r"<!--.*?-->", "", t, flags=re.DOTALL)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)
    return Counter(_TOKEN_RE.findall(t.lower()))


def _html_visible_tokens(doc_html: str) -> Counter[str]:
    t = re.sub(r"<!--.*?-->", "", doc_html, flags=re.DOTALL)
    t = re.sub(r"<(script|style|head)\b.*?</\1>", "", t, flags=re.DOTALL | re.IGNORECASE)
    t = html_lib.unescape(re.sub(r"<[^>]+>", " ", t))
    return Counter(_TOKEN_RE.findall(t.lower()))


def compute_ssr_token_parity(md: str, doc_html: str) -> float:
    md_tok = _md_visible_tokens(md)
    total = sum(md_tok.values())
    if not total:
        return 1.0
    html_tok = _html_visible_tokens(doc_html)
    matched = sum(min(c, html_tok.get(tok, 0)) for tok, c in md_tok.items())
    return round(matched / total, 4)


# ---------------------------------------------------------------------------
# Production packs
# ---------------------------------------------------------------------------
def _dimension_pairs(obj: Any) -> list[tuple[int, int]]:
    pairs: list[tuple[int, int]] = []

    def walk(n: Any) -> None:
        if isinstance(n, dict):
            w, h = n.get("width"), n.get("height")
            if isinstance(w, (int, float)) and isinstance(h, (int, float)) and not isinstance(w, bool):
                pairs.append((int(w), int(h)))
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)

    walk(obj)
    return pairs


def _placeholder_fields(fields: dict[str, Any], ids: Iterable[str]) -> list[str]:
    hits = []
    for fid in ids:
        text = _to_text(fields.get(fid)).lower()
        if any(m in text for m in PLACEHOLDER_MARKERS):
            hits.append(fid)
    return hits


def _extract_render_job_queue_counts(fields: dict[str, Any]) -> dict[str, Any]:
    """Compute multimodal render job queue counts via fish_audio_pack_compiler (with deterministic fallback)."""
    compiler_path = SCRIPT_DIR / "fish_audio_pack_compiler.py"
    if compiler_path.exists():
        try:
            mod = _load_sibling("wf2_fish_audio_compiler_for_assembler", "fish_audio_pack_compiler.py")
            compiled_jobs = mod.compile_multimodal_render_jobs(fields)
            if isinstance(compiled_jobs, dict):
                counts = (
                    compiled_jobs.get("render_job_queue_counts")
                    or compiled_jobs.get("job_counts")
                    or compiled_jobs.get("counts")
                    or compiled_jobs.get("summary")
                )
                tts_list = compiled_jobs.get("tts_jobs") or (compiled_jobs.get("jobs") or {}).get("tts") or []
                img_list = compiled_jobs.get("image_jobs") or (compiled_jobs.get("jobs") or {}).get("image") or []
                vid_list = compiled_jobs.get("video_jobs") or (compiled_jobs.get("jobs") or {}).get("video") or []
                if isinstance(counts, dict) and any(k in counts for k in ("tts_jobs", "image_jobs", "video_jobs", "total_jobs")):
                    tts_n = int(counts.get("tts_jobs", len(tts_list) if isinstance(tts_list, list) else 0))
                    img_n = int(counts.get("image_jobs", len(img_list) if isinstance(img_list, list) else 0))
                    vid_n = int(counts.get("video_jobs", len(vid_list) if isinstance(vid_list, list) else 0))
                    tot_n = int(counts.get("total_jobs", tts_n + img_n + vid_n))
                else:
                    tts_n = len(tts_list) if isinstance(tts_list, list) else 0
                    img_n = len(img_list) if isinstance(img_list, list) else 0
                    vid_n = len(vid_list) if isinstance(vid_list, list) else 0
                    tot_n = tts_n + img_n + vid_n
                return {
                    "source": "fish_audio_pack_compiler",
                    "tts_jobs": tts_n,
                    "image_jobs": img_n,
                    "video_jobs": vid_n,
                    "total_jobs": tot_n,
                }
        except Exception:
            pass
    img_n = sum(max(len(_items_of(fields.get(fid))), 1 if _truthy(fields.get(fid)) else 0) for fid in ("L5-902", "L5-903", "L5-904", "L5-905", "L5-906"))
    vid_n = sum(max(len(_items_of(fields.get(fid))), 1 if _truthy(fields.get(fid)) else 0) for fid in ("L5-909", "L5-914"))
    ssml_text = _to_text(fields.get("L5-910"))
    tts_n = max(1, len(re.findall(r"<break\b", ssml_text, flags=re.IGNORECASE))) if ssml_text.strip() else 0
    return {
        "source": "deterministic_fallback",
        "tts_jobs": tts_n,
        "image_jobs": img_n,
        "video_jobs": vid_n,
        "total_jobs": tts_n + img_n + vid_n,
    }


def _build_deferred_media_brief(state: dict[str, Any]) -> dict[str, Any]:
    """Build a structured deferred-media brief grounded in L1-905 + finalized L4 page title/outline/copy.

    When media production is deferred to a later stage (Phase 2), this brief provides
    everything Stage L5 needs to be triggered on demand with zero missing-key errors.
    """
    f = state["fields"]
    l1_905 = _parse_maybe_json(f.get("L1-905"))
    dna = l1_905 if isinstance(l1_905, dict) else {}

    # L4 finalized content anchors
    seo_title = _to_text(f.get("L4-301")).strip() or _to_text(f.get("L4-345")).strip()
    meta_desc = _to_text(f.get("L4-302")).strip()
    slug = _to_text(f.get("L4-303")).strip()

    # Outline / section structure from PART_SPECS (L4-901..L4-906)
    outline_sections: list[dict[str, str]] = []
    for fid, label in PART_SPECS:
        val = f.get(fid)
        if _truthy(val):
            text = _to_text(val)
            outline_sections.append({"field_id": fid, "label": label, "has_content": True, "char_count": len(text)})
        else:
            outline_sections.append({"field_id": fid, "label": label, "has_content": False, "char_count": 0})

    # Visual style seed and brand voice from L1-905
    visual_style_seed = _to_text(dna.get("visual_style_seed")).strip()
    brand_voice = _to_text(dna.get("brand_voice_and_persona")).strip()
    inferred_vertical = _to_text(dna.get("inferred_subject_vertical")).strip()
    compliance_guardrails = dna.get("compliance_guardrails")
    guardrails_list = (
        [str(g).strip() for g in compliance_guardrails if str(g).strip()]
        if isinstance(compliance_guardrails, list)
        else []
    )

    # Keyword and location from state
    keyword = state.get("keyword") or _to_text(f.get("L1-001"))
    location = state.get("location") or _to_text(f.get("L1-002"))
    content_type = state.get("content_type") or "unknown"

    return {
        "deferred_media_brief_version": ASSEMBLER_VERSION,
        "content_type": content_type,
        "keyword": keyword,
        "location": location,
        "seo_title": seo_title,
        "meta_description": meta_desc,
        "slug": slug,
        "site_dna": {
            "visual_style_seed": visual_style_seed,
            "brand_voice_and_persona": brand_voice,
            "inferred_subject_vertical": inferred_vertical,
            "compliance_guardrails": guardrails_list,
        },
        "outline_sections": outline_sections,
        "l5_fields_required": [fid for fid, _ in MEDIA_PACK_SPEC],
        "resume_instructions": (
            "To resume media production, re-run the pipeline with media_only=True "
            "or POST /v2/jobs/wave-plan?media_only=true. All L1-905 site DNA and "
            "L4 finalized copy are preserved above for zero-missing-key L5 generation."
        ),
    }


def build_media_and_voice_pack(state: dict[str, Any]) -> dict[str, Any]:
    f = state["fields"]

    # Detect deferred media: explicit flag or all L5-* fields absent when defer_media=True
    media_status = _to_text(state.get("media_status")).strip().upper()
    defer_media_flag = bool(state.get("defer_media", False))
    l5_field_ids = [fid for fid, _ in MEDIA_PACK_SPEC]
    l5_present_count = sum(1 for fid in l5_field_ids if _truthy(f.get(fid)))
    is_deferred = (
        media_status == "DEFERRED_TO_LATER_STAGE"
        or (defer_media_flag and l5_present_count == 0)
    )

    assets: dict[str, Any] = {}
    present: list[str] = []
    missing: list[str] = []
    for fid, key in MEDIA_PACK_SPEC:
        val = f.get(fid)
        if _truthy(val):
            present.append(fid)
            assets[key], _ = scrub_retired_schema(val)
        else:
            missing.append(fid)
            assets[key] = None
    image_ids = ("L5-901", "L5-902", "L5-903", "L5-904", "L5-905", "L5-906")
    dims = [d for fid in image_ids for d in _dimension_pairs(f.get(fid))]
    bad_dims = [d for d in dims if d[0] < 500 or d[1] < 500]
    ssml = _to_text(f.get("L5-910"))
    ssml_ok = False
    ssml_error = ""
    if ssml.strip():
        try:
            ET.fromstring(ssml)
            ssml_ok = True
        except ET.ParseError as exc:
            ssml_error = str(exc)
    audio_text = (ssml + " " + _to_text(f.get("L5-911")) + " " + _to_text(f.get("L5-912"))).lower()
    all_media_text = json.dumps(assets, ensure_ascii=False).lower()
    fish_audio_declared = bool(re.search(r"fish[_\-\s]?audio|s2\.1-pro|drama-3", audio_text))
    legacy_tts_absent = "elevenlabs" not in all_media_text
    queue_val = f.get("L6-515") if _truthy(f.get("L6-515")) else None
    render_job_queue_counts = _extract_render_job_queue_counts(f)

    result: dict[str, Any] = {
        "pack": "media_and_voice_production_pack",
        "assembler_version": ASSEMBLER_VERSION,
        "content_type": state["content_type"],
        "webpage_kind": state.get("webpage_kind", state["content_type"]),
        "keyword": state["keyword"],
        "location": state["location"],
        "assets": assets,
        "production_queue": queue_val,
        "render_job_queue_counts": render_job_queue_counts,
        "readiness": {
            "fields_present": present,
            "fields_missing": missing,
            "coverage": f"{len(present)}/{len(MEDIA_PACK_SPEC)}",
            "image_specs_checked": len(dims),
            "image_specs_below_500x500": bad_dims,
            "min_image_floor_ok": bool(dims) and not bad_dims,
            "voiceover_ssml_well_formed": ssml_ok,
            "voiceover_ssml_error": ssml_error,
            "voiceover_break_markers": len(re.findall(r"<break\b", ssml, flags=re.IGNORECASE)),
            "fish_audio_tts_declared": fish_audio_declared,
            "legacy_tts_vendor_absent": legacy_tts_absent,
            "loudness_target_minus_14_lufs_declared": bool(re.search(r"-\s?14(?:\.0)?\s*lufs", audio_text)),
            "vertical_9x16_declared": bool(re.search(r"9\s*:\s*16|1080\s*x\s*1920", _to_text(f.get("L5-914")).lower())),
            "placeholder_fields": _placeholder_fields(f, present),
        },
    }

    # Attach deferred-media brief when media production is deferred to Stage L5
    if is_deferred:
        result["media_deferred"] = True
        result["media_status"] = "DEFERRED_TO_LATER_STAGE"
        result["deferred_media_brief"] = _build_deferred_media_brief(state)
    else:
        result["media_deferred"] = False

    return result


def build_agentic_commerce_and_paid_pack(state: dict[str, Any], ssr_parity: float) -> dict[str, Any]:
    f = state["fields"]
    assets: dict[str, Any] = {}
    present: list[str] = []
    missing: list[str] = []
    for fid, key in COMMERCE_PACK_SPEC:
        val = f.get(fid)
        if fid == "L1-902" and not _truthy(val):
            val = state.get("google_update_window")
        if _truthy(val):
            present.append(fid)
            assets[key], _ = scrub_retired_schema(val)
        else:
            missing.append(fid)
            assets[key] = None
    dims = _dimension_pairs(f.get("L4-911"))
    bad_dims = [d for d in dims if d[0] < 500 or d[1] < 500]
    window = assets.get("google_update_window_tag") or {}
    cwv_obj = assets.get("cwv_field_p75_bundle")
    pixel_obj = assets.get("shopify_web_pixel_audit")
    cwv_status = cwv_obj.get("telemetry_status") if isinstance(cwv_obj, dict) else None
    pixel_status = pixel_obj.get("telemetry_status") if isinstance(pixel_obj, dict) else None
    governance_reports = {
        k: f.get(fid)
        for fid, k in (("L6-501", "editorial_and_factual_quality_report"), ("L6-502", "unified_publish_manifest"))
        if _truthy(f.get(fid))
    }
    return {
        "pack": "agentic_commerce_and_paid_pack",
        "assembler_version": ASSEMBLER_VERSION,
        "content_type": state["content_type"],
        "webpage_kind": state.get("webpage_kind", state["content_type"]),
        "keyword": state["keyword"],
        "location": state["location"],
        "assets": assets,
        "governance_reports": governance_reports,
        "readiness": {
            "fields_present": present,
            "fields_missing": missing,
            "coverage": f"{len(present)}/{len(COMMERCE_PACK_SPEC)}",
            "merchant_image_specs_checked": len(dims),
            "merchant_image_specs_below_500x500": bad_dims,
            "merchant_image_floor_ok": bool(dims) and not bad_dims,
            "pmax_opted_out_declared": "opted_out" in _to_text(f.get("L6-904")).lower(),
            "cwv_telemetry_status": cwv_status or ("FIELD_RUM_PRESENT" if isinstance(cwv_obj, dict) else "MISSING"),
            "pixel_audit_telemetry_status": pixel_status
            or ("STORE_EVENTS_PRESENT" if isinstance(pixel_obj, dict) else "MISSING"),
            "assembled_page_ssr_token_parity": ssr_parity,
            "assembled_page_ssr_parity_ok": ssr_parity >= SSR_PARITY_TARGET,
            "google_update_window_suppress_reactive_rewrites": (
                bool(window.get("suppress_reactive_rewrites")) if isinstance(window, dict) else False
            ),
            "placeholder_fields": _placeholder_fields(f, present),
        },
    }


# ---------------------------------------------------------------------------
# Public compile API
# ---------------------------------------------------------------------------
DELIVERABLE_KEYS: tuple[str, ...] = (
    "masterpiece_page_md",
    "masterpiece_page_ssr_html",
    "media_and_voice_production_pack",
    "agentic_commerce_and_paid_pack",
)


def compile_deliverables(pipeline_result_or_state: dict[str, Any], site_base_url: str | None = None) -> dict[str, Any]:
    """Compile the 4 publication-ready deliverables plus a verification `summary`."""
    state = resolve_pipeline_state(pipeline_result_or_state)
    f = state["fields"]
    score = _score_of(state)
    doc = _build_document(state, site_base_url, score)

    md = render_markdown(doc)
    json_ld, removed, ld_source = build_json_ld(f, doc["seo_title"], doc["description"], doc["canonical"])
    og_image = ""
    for it in _items_of(f.get("L4-911")):
        og_image = og_image or _asset_url(it)
    for it in _items_of(f.get("L5-902")):
        og_image = og_image or _asset_url(it)
    page_html = render_html(doc, json_ld, og_image)
    parity = compute_ssr_token_parity(md, page_html)

    media_pack = build_media_and_voice_pack(state)
    commerce_pack = build_agentic_commerce_and_paid_pack(state, parity)
    site_dna_summary = _build_site_dna_summary(state)

    ld_text = json.dumps(json_ld)
    graph = json_ld.get("@graph", [])
    placeholders = sorted(
        set(media_pack["readiness"]["placeholder_fields"])
        | set(commerce_pack["readiness"]["placeholder_fields"])
        | set(_placeholder_fields(f, [fid for fid, _ in PART_SPECS] + ["L4-907", "L3-904", "L3-905", "L4-908"]))
    )
    warnings = list(doc["warnings"])
    if state.get("dry_run"):
        warnings.append("Source pipeline ran with dry_run=true: copy is deterministic scaffold output, not live-model prose.")
    if placeholders:
        warnings.append(f"Placeholder/scaffold markers detected in fields: {placeholders}.")
    if parity < SSR_PARITY_TARGET:
        warnings.append(f"SSR token parity {parity} is below the {SSR_PARITY_TARGET} target.")

    summary = {
        "assembler_version": ASSEMBLER_VERSION,
        "content_type": state["content_type"],
        "webpage_kind": state.get("webpage_kind", state["content_type"]),
        "keyword": state["keyword"],
        "location": state["location"],
        "slug": doc["slug"],
        "canonical_url": doc["canonical"],
        "seo_title": doc["seo_title"],
        "masterpiece_composite_score": score.get("composite_score"),
        "masterpiece_tier": score.get("tier"),
        "fields_received": len(f),
        "parts_present": [p["field_id"] for p in doc["parts"]],
        "parts_missing": doc["missing_parts"],
        "faq_count": len(doc["faq"]),
        "faq_count_in_10_15_range": 10 <= len(doc["faq"]) <= 15,
        "offer_stack_included": bool(doc["offer_md"]),
        "markdown_chars": len(md),
        "markdown_words": len(_TOKEN_RE.findall(_md_visible_tokens_text(md))),
        "html_chars": len(page_html),
        "ssr_token_parity": parity,
        "ssr_token_parity_ok": parity >= SSR_PARITY_TARGET,
        "json_ld_source": ld_source,
        "json_ld_graph_nodes": len(graph) if isinstance(graph, list) else 0,
        "retired_schema_types_stripped": sorted(set(removed)),
        "retired_schema_types_in_output": [t for t in RETIRED_SCHEMA_TYPES if f'"{t}"' in ld_text],
        "media_pack_coverage": media_pack["readiness"]["coverage"],
        "commerce_pack_coverage": commerce_pack["readiness"]["coverage"],
        "render_job_queue_counts": media_pack["render_job_queue_counts"],
        "media_deferred": media_pack.get("media_deferred", False),
        "site_dna_summary": site_dna_summary,
        "placeholder_fields": placeholders,
        "warnings": warnings,
    }
    return {
        "masterpiece_page_md": md,
        "masterpiece_page_ssr_html": page_html,
        "media_and_voice_production_pack": media_pack,
        "agentic_commerce_and_paid_pack": commerce_pack,
        "summary": summary,
    }


def _md_visible_tokens_text(md: str) -> str:
    return " ".join(_md_visible_tokens(md).elements())


def deliverables_only(compiled: dict[str, Any]) -> dict[str, Any]:
    return {k: compiled[k] for k in DELIVERABLE_KEYS}


# ---------------------------------------------------------------------------
# Bundle writer / GCS uploader
# ---------------------------------------------------------------------------
def compile_multi_cms_import_pack(
    row_context: dict[str, Any],
    assembled: dict[str, Any] | None = None,
    targets: list[str] | tuple[str, ...] | None = None,
    site_base_url: str | None = None,
) -> dict[str, Any]:
    """Compile draft-safe, subject-independent CMS import payloads for WordPress, Webflow, Shopify OS 2.0, and Next.js App Router."""
    compiled = (
        assembled
        if isinstance(assembled, dict) and "masterpiece_page_ssr_html" in assembled
        else compile_deliverables(row_context, site_base_url=site_base_url)
    )
    summary = compiled.get("summary") or {}
    md_text = str(compiled.get("masterpiece_page_md") or "")
    html_full = str(compiled.get("masterpiece_page_ssr_html") or "")
    state = resolve_pipeline_state(row_context)
    fields = state["fields"]

    # Extract inner body HTML and clean JSON-LD @graph
    body_match = re.search(r"<body[^>]*>(.*)</body>", html_full, flags=re.DOTALL | re.IGNORECASE)
    body_html = body_match.group(1).strip() if body_match else html_full
    title = str(summary.get("seo_title") or _to_text(fields.get("L4-301")) or summary.get("keyword") or "Masterpiece Page").strip()
    description = str(_to_text(fields.get("L4-302")) or "").strip()
    if not description:
        dm = re.search(r'<meta name="description" content="([^"]*)"', html_full, flags=re.IGNORECASE)
        description = html_lib.unescape(dm.group(1)) if dm else ""
    slug = str(summary.get("slug") or _file_slug(title))
    canonical = str(summary.get("canonical_url") or "").strip()
    if not canonical:
        cm = re.search(r'<link\s+rel="canonical"\s+href="([^"]+)"', html_full, flags=re.IGNORECASE)
        if cm:
            cand_can, prob = _validated_canonical_url(html_lib.unescape(cm.group(1)))
            if cand_can and not prob:
                canonical = cand_can
    if not canonical:
        raw_base = site_base_url or state.get("site_base_url") or ""
        valid_base, base_prob = _validated_public_origin(raw_base)
        if valid_base and not base_prob and slug:
            canonical = f"{valid_base}/{slug}"
    json_ld_graph, _, _ = build_json_ld(fields, title, description, canonical)
    ld_script = f'<script type="application/ld+json">{json.dumps(json_ld_graph, ensure_ascii=False)}</script>'
    fm_match = re.match(r"\A(---\n.*?\n---)\n?", md_text, flags=re.DOTALL)
    mdx_frontmatter = fm_match.group(1) if fm_match else f'---\ntitle: "{title}"\nslug: "{slug}"\n---'

    selected = [t for t in (targets or CMS_TARGETS) if t in CMS_TARGETS]
    if not selected:
        selected = list(CMS_TARGETS)

    all_payloads: dict[str, dict[str, Any]] = {
        "wordpress_rest_v2": {
            "title": title,
            "slug": slug,
            "status": "draft",
            "excerpt": description,
            "content": f"{body_html}\n{ld_script}",
            "meta": {
                "rank_math_title": title,
                "rank_math_description": description,
                "_yoast_wpseo_title": title,
                "_yoast_wpseo_metadesc": description,
                "waterfall_schema_json_ld": json_ld_graph,
                "waterfall_masterpiece_score": summary.get("masterpiece_composite_score"),
            },
        },
        "webflow_cms_v2": {
            "isArchived": False,
            "isDraft": True,
            "fieldData": {
                "name": title,
                "slug": slug,
                "post-body": body_html,
                "meta-title": title,
                "meta-description": description,
                "schema-json-ld": json.dumps(json_ld_graph, ensure_ascii=False),
            },
        },
        "shopify_os2": {
            "title": title,
            "handle": slug,
            "published": False,
            "body_html": body_html,
            "metafields": [
                {"namespace": "global", "key": "title_tag", "type": "single_line_text_field", "value": title},
                {"namespace": "global", "key": "description_tag", "type": "multi_line_text_field", "value": description},
                {"namespace": "seo_waterfall", "key": "schema_json_ld", "type": "json", "value": json.dumps(json_ld_graph, ensure_ascii=False)},
            ],
        },
        "nextjs_app_router": {
            "metadata": {
                "title": title,
                "description": description,
                "alternates": {"canonical": canonical},
                "openGraph": {"title": title, "description": description, "url": canonical, "type": "article"},
            },
            "json_ld_graph": json_ld_graph,
            "mdx_frontmatter": mdx_frontmatter,
            "html_body": body_html,
        },
    }
    return {
        "assembler_version": ASSEMBLER_VERSION,
        "content_type": summary.get("content_type", state["content_type"]),
        "slug": slug,
        "targets": selected,
        "payloads": {k: all_payloads[k] for k in selected},
    }


def _bundle_files(compiled: dict[str, Any]) -> list[tuple[str, bytes, str]]:
    """[(relative_name, payload_bytes, content_type)] for the 4 deliverables + manifest."""
    files = [
        ("masterpiece_page.md", compiled["masterpiece_page_md"].encode("utf-8"), "text/markdown; charset=utf-8"),
        ("masterpiece_page.html", compiled["masterpiece_page_ssr_html"].encode("utf-8"), "text/html; charset=utf-8"),
        (
            "media_and_voice_production_pack.json",
            json.dumps(compiled["media_and_voice_production_pack"], ensure_ascii=False, indent=2).encode("utf-8"),
            "application/json",
        ),
        (
            "agentic_commerce_and_paid_pack.json",
            json.dumps(compiled["agentic_commerce_and_paid_pack"], ensure_ascii=False, indent=2).encode("utf-8"),
            "application/json",
        ),
    ]
    summary_obj = compiled.get("summary", {})
    manifest = {
        "assembler_version": ASSEMBLER_VERSION,
        "site_dna_summary": summary_obj.get("site_dna_summary", {}),
        "cms_targets": list(CMS_TARGETS),
        "summary": summary_obj,
        "files": [
            {"name": n, "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest(), "content_type": ct}
            for n, b, ct in files
        ],
    }
    files.append(
        ("deliverable_manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"), "application/json")
    )
    return files


def write_deliverable_bundle(compiled: dict[str, Any], out_dir: str | os.PathLike[str]) -> dict[str, Any]:
    """Write the 4 deliverables + manifest to `out_dir`. Returns {out_dir, files:[{name,path,bytes,sha256}]}."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name, payload, _ct in _bundle_files(compiled):
        path = out / name
        path.write_bytes(payload)
        written.append(
            {"name": name, "path": str(path), "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
        )
    return {"out_dir": str(out), "files": written}


def default_gcs_prefix(compiled: dict[str, Any]) -> str:
    s = compiled.get("summary", {})
    return "/".join(
        ["masterpiece", _file_slug(str(s.get("content_type", "page"))), _file_slug(str(s.get("slug", "page")))]
    )


def _fetch_metadata_token(timeout: float = 2.0) -> str:
    req = urllib.request.Request(METADATA_TOKEN_URL, headers={"Metadata-Flavor": "Google"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https/http metadata host
        data = json.loads(resp.read().decode("utf-8"))
    token = data.get("access_token")
    if not token:
        raise RuntimeError("metadata server returned no access_token")
    return str(token)


def read_json_from_gcs(
    bucket: str,
    obj_name: str,
    timeout: float = 5.0,
    *,
    meta_out: dict[str, Any] | None = None,
) -> Any | None:
    """
    Read a JSON object from GCS.

    Returns ``None`` cleanly ONLY on HTTP 404 (object does not exist).
    Raises ``GCSReadError`` on all auth/token, network, HTTP != 404, or JSON decode errors
    so callers never mistake a transient failure for an empty checkpoint/ledger.
    """
    token = os.getenv("GCP_ACCESS_TOKEN", "").strip()
    if not token:
        try:
            token = _fetch_metadata_token(timeout=min(2.0, float(timeout)))
        except Exception as exc:
            raise GCSStateError(
                f"GCS auth/token error reading gs://{bucket}/{obj_name}: {type(exc).__name__}: {exc}",
                is_offline_metadata=True,
            ) from exc

    url = (
        f"https://storage.googleapis.com/storage/v1/b/"
        f"{urllib.parse.quote(bucket, safe='')}/o/{urllib.parse.quote(obj_name.lstrip('/'), safe='')}?alt=media"
    )
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Cache-Control": "no-store, no-cache, max-age=0",
            "Pragma": "no-cache",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            raw_bytes = resp.read()
            headers = getattr(resp, "headers", None)
            gen_val: int | None = None
            if headers is not None:
                raw_gen = headers.get("x-goog-generation") or headers.get("X-Goog-Generation")
                if raw_gen is not None and str(raw_gen).strip().isdigit():
                    gen_val = int(str(raw_gen).strip())
            try:
                parsed = json.loads(raw_bytes.decode("utf-8"))
            except Exception as exc:
                raise GCSReadError(
                    f"GCS invalid JSON in gs://{bucket}/{obj_name}: {type(exc).__name__}: {exc}"
                ) from exc
            if meta_out is not None:
                meta_out["not_found"] = False
                meta_out["generation"] = gen_val
            return parsed
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            if meta_out is not None:
                meta_out["not_found"] = True
                meta_out["generation"] = 0
            return None
        raise GCSStateError(
            f"GCS HTTP {exc.code} reading gs://{bucket}/{obj_name}: {exc.reason}",
            status_code=exc.code,
        ) from exc
    except GCSStateError:
        raise
    except Exception as exc:
        raise GCSStateError(
            f"GCS read failed for gs://{bucket}/{obj_name}: {type(exc).__name__}: {exc}"
        ) from exc


def read_json_from_gcs_with_generation(
    bucket: str,
    obj_name: str,
    timeout: float = 5.0,
) -> tuple[Any | None, int | None]:
    """Read a JSON object from GCS and return ``(parsed_or_none, generation_or_zero)``."""
    meta: dict[str, Any] = {}
    parsed = read_json_from_gcs(bucket, obj_name, timeout=timeout, meta_out=meta)
    gen = meta.get("generation")
    if parsed is None and gen is None:
        gen = 0
    return parsed, gen


def upload_bytes_to_gcs(
    objects: list[tuple[str, bytes, str]],
    bucket_name: str | None = None,
    prefix: str | None = None,
    dry_run: bool | None = None,
    if_generation_match: int | str | None = None,
) -> dict[str, Any]:
    """
    Upload arbitrary `(relative_name, payload_bytes, content_type)` objects via the GCS JSON API
    using the GCP metadata-server access token (clean `dry_run` fallback when outside GCP).
    """
    bucket = (bucket_name or os.getenv("GCS_ASSETS_BUCKET") or DEFAULT_GCS_BUCKET).strip()
    pfx = (prefix or "").strip("/")
    plan = [
        {
            "object": f"{pfx}/{name}" if pfx else name,
            "gs_uri": f"gs://{bucket}/{pfx + '/' if pfx else ''}{name}",
            "bytes": len(payload),
            "content_type": ct,
        }
        for name, payload, ct in objects
    ]
    if dry_run is None:
        dry_run = os.getenv("GCS_UPLOAD_DRY_RUN", "").strip().lower() in ("1", "true", "yes")
    if dry_run:
        return {"status": "dry_run", "reason": "GCS_UPLOAD_DRY_RUN requested", "bucket": bucket, "prefix": pfx, "objects": plan}
    token = os.getenv("GCP_ACCESS_TOKEN", "").strip()
    if not token:
        try:
            token = _fetch_metadata_token()
        except Exception as exc:
            return {
                "status": "dry_run",
                "reason": f"GCP metadata server unavailable ({type(exc).__name__}); not running in GCP",
                "bucket": bucket,
                "prefix": pfx,
                "objects": plan,
            }
    results = []
    for (_name, payload, ct), meta in zip(objects, plan):
        url = GCS_UPLOAD_URL.format(bucket=urllib.parse.quote(bucket, safe=""), name=urllib.parse.quote(meta["object"], safe=""))
        if if_generation_match is not None:
            url = f"{url}&ifGenerationMatch={urllib.parse.quote(str(if_generation_match), safe='')}"
        http_ok = False
        last_exc: Exception | None = None
        for attempt in range(4):
            req = urllib.request.Request(
                url,
                data=payload,
                method="POST",
                headers={"Authorization": f"Bearer {token}", "Content-Type": ct, "Content-Length": str(len(payload))},
            )
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
                    raw_resp = resp.read()
                    resp_gen: int | None = None
                    if raw_resp:
                        try:
                            parsed_meta = json.loads(raw_resp.decode("utf-8"))
                            if isinstance(parsed_meta, dict) and str(parsed_meta.get("generation", "")).strip().isdigit():
                                resp_gen = int(str(parsed_meta["generation"]).strip())
                        except Exception:
                            pass
                    results.append({**meta, "status": "uploaded", "http_status": resp.status, "generation": resp_gen})
                    http_ok = True
                    break
            except urllib.error.HTTPError as exc:
                if exc.code in (429, 500, 502, 503, 504) and attempt < 3:
                    import random
                    time.sleep(0.6 * (2 ** attempt) + random.uniform(0.05, 0.35))
                    last_exc = exc
                    continue
                results.append(
                    {
                        **meta,
                        "status": "error",
                        "http_status": exc.code,
                        "precondition_failed": exc.code == 412,
                        "error": exc.reason,
                    }
                )
                http_ok = True
                break
            except Exception as exc:
                last_exc = exc
                if attempt < 3:
                    time.sleep(0.6 * (2 ** attempt))
                    continue
                results.append({**meta, "status": "error", "error": f"{type(exc).__name__}: {exc}"})
                http_ok = True
                break
        if not http_ok and last_exc is not None:
            results.append({**meta, "status": "error", "error": f"{type(last_exc).__name__}: {last_exc}"})
    ok = all(r["status"] == "uploaded" for r in results)
    precond_failed = any(bool(r.get("precondition_failed")) for r in results)
    return {
        "status": "uploaded" if ok else "partial_failure",
        "precondition_failed": precond_failed,
        "bucket": bucket,
        "prefix": pfx,
        "objects": results,
    }


def upload_deliverable_bundle_to_gcs(
    compiled: dict[str, Any],
    bucket_name: str | None = None,
    prefix: str | None = None,
    dry_run: bool | None = None,
) -> dict[str, Any]:
    """
    Upload the bundle via the GCS JSON API using the GCP metadata-server access token.

    Never raises: when not running in GCP (no metadata server) or `GCS_UPLOAD_DRY_RUN=1`, returns a
    clean `dry_run` plan listing the objects that would be written. Tokens are never logged/returned.
    """
    pfx = (prefix if prefix is not None else default_gcs_prefix(compiled)).strip("/")
    return upload_bytes_to_gcs(_bundle_files(compiled), bucket_name=bucket_name, prefix=pfx, dry_run=dry_run)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile Enterprise Waterfall v2 output into masterpiece deliverables")
    parser.add_argument("--input-json", required=True, help="pipeline result / state JSON file")
    parser.add_argument("--out-dir", required=True, help="directory for the deliverable bundle")
    parser.add_argument("--site-base-url", default=None, help="origin used for canonical URL")
    parser.add_argument("--upload-gcs-bucket", default=None, help="optionally upload the bundle to this GCS bucket")
    parser.add_argument("--gcs-prefix", default=None)
    args = parser.parse_args(argv)

    try:
        data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
        compiled = compile_deliverables(data, site_base_url=args.site_base_url)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    written = write_deliverable_bundle(compiled, args.out_dir)
    result: dict[str, Any] = {"summary": compiled["summary"], "written": written}
    if args.upload_gcs_bucket:
        result["gcs_upload"] = upload_deliverable_bundle_to_gcs(compiled, args.upload_gcs_bucket, args.gcs_prefix)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
