#!/usr/bin/env python3
"""
Stdlib-Only Multi-Row Excel (.xlsx / .csv) Batch Orchestrator for Enterprise Waterfall v3.

Capabilities:
  - Pure Python 3.12 stdlib `.xlsx` reader (`read_xlsx_rows`) and OOXML `.xlsx` writer
    (`write_xlsx_workbook`) using `zipfile` + `xml.etree.ElementTree` with exact sparse
    column alignment (`A1`..`AA1`..`BH1`..`BK1`..`IC1`) and lossless round-trip.
  - Pure stdlib `.csv` reader (`read_csv_rows`) and UTF-8-SIG `.csv` writer (`write_csv_text`).
  - Subject-independent intake parser (`parse_uploaded_excel_payload`) supporting:
      * Single-First-Column Mode (`Col A` / `L1-000` structured or freeform brief)
      * Multi-Column Leftmost Mode (`Cols A..G`: `excel_base_brief`,
        `overall_site_description`, `content_type_profile`, `keyword`,
        `page_topics_and_outcome`, `location`, `site_base_url`)
      * Automatic skipping of template metadata rows (`EXCEL_COL_1_...`,
        `L1|deterministic_tool_tier|...`, objective rows, and unfilled `<primary target keyword>` rows)
  - Full batch runner (`run_excel_batch`) executing `run_pipeline(...)` per row and
    exporting the dynamically resolved active left-to-right columns from
    `field_library_v2.json` (`60` active v3 columns `L1-000`..`L7-612`) plus `3` trailing
    summary columns (`MASTERPIECE_SCORE`, `MASTERPIECE_TIER`, `VALIDATION_STATUS`) = `63`
    columns as both UTF-8-SIG `.csv` and base64-encoded `.xlsx`.

Zero external dependencies (Python 3.12 standard library only).
100% subject-independent across all industries, niches, and content archetypes.
"""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import importlib.util
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from xml.sax.saxutils import escape as xml_escape

BATCH_RUNNER_VERSION = "4.8.0"

SCRIPT_DIR = Path(__file__).resolve().parent
STAGE_RUNNER_PATH = SCRIPT_DIR / "run_enterprise_waterfall_7stage.py"
DELIVERABLE_ASSEMBLER_PATH = SCRIPT_DIR / "assemble_masterpiece_deliverable.py"

DEFAULT_GCS_BUCKET = (
    f"{os.environ.get('GCP_PROJECT') or os.environ.get('GOOGLE_CLOUD_PROJECT')}-seo-waterfall-v2-assets"
    if (os.environ.get("GCP_PROJECT") or os.environ.get("GOOGLE_CLOUD_PROJECT"))
    else "seo-waterfall-v2-assets"
)
METADATA_TOKEN_URL = (
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
)
GCS_UPLOAD_URL = (
    "https://storage.googleapis.com/upload/storage/v1/b/{bucket}/o?uploadType=media&name={name}"
)

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

EXCEL_MAX_CELL_CHARS = 32767
EXCEL_TRUNCATION_SUFFIX = " ...[truncated]"
MAX_XLSX_COMPRESSED_BYTES = int(os.getenv("WATERFALL_MAX_XLSX_COMPRESSED_BYTES", str(20 * 1024 * 1024)))
MAX_XLSX_MEMBER_BYTES = int(os.getenv("WATERFALL_MAX_XLSX_MEMBER_BYTES", str(10 * 1024 * 1024)))
MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES = int(os.getenv("WATERFALL_MAX_XLSX_TOTAL_BYTES", str(50 * 1024 * 1024)))
MAX_XLSX_ZIP_ENTRIES = int(os.getenv("WATERFALL_MAX_XLSX_ZIP_ENTRIES", "500"))
_XML_DTD_OR_ENTITY_RE = re.compile(rb"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)

try:  # Optional hardened parser; explicit DTD/ENTITY guard always runs first.
    import defusedxml.ElementTree as _DEFUSED_ET  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - stdlib-only default environment
    _DEFUSED_ET = None

TRAILING_SUMMARY_COLUMNS: tuple[str, str, str] = (
    "MASTERPIECE_SCORE",
    "MASTERPIECE_TIER",
    "VALIDATION_STATUS",
)

_CELL_REF_RE = re.compile(r"^([A-Za-z]+)(\d+)$")
_FIELD_HEADER_RE = re.compile(r"^L[1-7]-\d{3}(?::[A-Za-z0-9_]+)?$", re.IGNORECASE)
_STAGE_MODEL_META_RE = re.compile(r"^L[1-7]\|", re.IGNORECASE)
_ILLEGAL_XML_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_INVALID_SHEET_NAME_RE = re.compile(r"[\[\]\*\?\/\\:]")

_KNOWN_INTAKE_HEADERS: frozenset[str] = frozenset(
    {
        "l1-000",
        "l1-903",
        "l1-901",
        "l1-001",
        "l1-904",
        "l1-002",
        "l1-007",
        "excel_base_brief",
        "overall_site_description",
        "site_description",
        "site_overview",
        "content_type_profile",
        "content_type",
        "page_type",
        "keyword",
        "main_keyword",
        "primary_keyword",
        "target_keyword",
        "page_topics_and_outcome",
        "topics",
        "topic",
        "desired_outcome",
        "outcome",
        "location",
        "target_market",
        "market",
        "site_base_url",
        "structured_description",
        "base_brief",
        "col_a",
    }
)

_METADATA_ROW_PREFIXES: tuple[str, ...] = (
    "EXCEL_COL_1_",
    "EXCEL_LEFT_",
    "AUTO_WATERFALL_",
    "AUTO_GOOGLE_",
    "DETERMINISTIC_TOOL_STAGE_",
    "LLM_DYNAMIC_",
    "OPTIONAL_EXCEL_",
    "Leftmost Column 1",
    "Subject-independent overall description of the website",
)

_POSITIONAL_LEFT_COLUMNS: tuple[str, ...] = (
    "L1-000:excel_base_brief",
    "L1-903:overall_site_description",
    "L1-901:content_type_profile",
    "L1-001:keyword",
    "L1-904:page_topics_and_outcome",
    "L1-002:location",
    "L1-007:site_base_url",
)

_STAGE_RUNNER_CACHE: Any | None = None
_DELIVERABLE_ASSEMBLER_CACHE: Any | None = None
_DELIVERABLE_ASSEMBLER_MTIME: float | None = None


# ---------------------------------------------------------------------------
# Sibling runner & deliverable assembler loaders
# ---------------------------------------------------------------------------
def _get_stage_runner() -> Any:
    """Lazy-load `run_enterprise_waterfall_7stage.py` from the sibling scripts directory."""
    global _STAGE_RUNNER_CACHE
    if _STAGE_RUNNER_CACHE is not None:
        return _STAGE_RUNNER_CACHE
    if not STAGE_RUNNER_PATH.exists():
        raise FileNotFoundError(f"Stage runner not found at {STAGE_RUNNER_PATH}")
    spec = importlib.util.spec_from_file_location(
        "wf2_stage_runner_for_excel_batch", str(STAGE_RUNNER_PATH)
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load stage runner spec from {STAGE_RUNNER_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _STAGE_RUNNER_CACHE = mod
    return mod


def _get_deliverable_assembler() -> Any:
    """Dynamically lazy-load `assemble_masterpiece_deliverable.py` (mtime-aware)."""
    global _DELIVERABLE_ASSEMBLER_CACHE, _DELIVERABLE_ASSEMBLER_MTIME
    if not DELIVERABLE_ASSEMBLER_PATH.exists():
        raise FileNotFoundError(
            f"Deliverable assembler not found at {DELIVERABLE_ASSEMBLER_PATH}"
        )
    mtime = DELIVERABLE_ASSEMBLER_PATH.stat().st_mtime
    if _DELIVERABLE_ASSEMBLER_CACHE is not None and _DELIVERABLE_ASSEMBLER_MTIME == mtime:
        return _DELIVERABLE_ASSEMBLER_CACHE
    spec = importlib.util.spec_from_file_location(
        "wf3_deliverable_assembler_for_excel_batch", str(DELIVERABLE_ASSEMBLER_PATH)
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(
            f"Unable to load deliverable assembler spec from {DELIVERABLE_ASSEMBLER_PATH}"
        )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _DELIVERABLE_ASSEMBLER_CACHE = mod
    _DELIVERABLE_ASSEMBLER_MTIME = mtime
    return mod


def _compile_row_deliverable_bundle(
    assembler: Any,
    pipeline_result: dict[str, Any],
    *,
    row_index: int,
    site_base_url: str | None = None,
) -> dict[str, Any]:
    """Compile per-row Markdown, SSR HTML, Media/Voice, Commerce, and Manifest summaries."""
    compiled = assembler.compile_deliverables(
        pipeline_result, site_base_url=site_base_url
    )
    summary = dict(compiled.get("summary") or {})
    md_text = str(compiled.get("masterpiece_page_md") or "")
    html_text = str(compiled.get("masterpiece_page_ssr_html") or "")
    media_pack = compiled.get("media_and_voice_production_pack") or {}
    commerce_pack = compiled.get("agentic_commerce_and_paid_pack") or {}

    md_bytes = md_text.encode("utf-8")
    html_bytes = html_text.encode("utf-8")
    media_bytes = json.dumps(media_pack, ensure_ascii=False, indent=2).encode("utf-8")
    commerce_bytes = json.dumps(commerce_pack, ensure_ascii=False, indent=2).encode("utf-8")

    manifest_files = [
        {
            "name": "masterpiece_page.md",
            "bytes": len(md_bytes),
            "sha256": hashlib.sha256(md_bytes).hexdigest(),
            "content_type": "text/markdown; charset=utf-8",
        },
        {
            "name": "masterpiece_page.html",
            "bytes": len(html_bytes),
            "sha256": hashlib.sha256(html_bytes).hexdigest(),
            "content_type": "text/html; charset=utf-8",
        },
        {
            "name": "media_and_voice_production_pack.json",
            "bytes": len(media_bytes),
            "sha256": hashlib.sha256(media_bytes).hexdigest(),
            "content_type": "application/json",
        },
        {
            "name": "agentic_commerce_and_paid_pack.json",
            "bytes": len(commerce_bytes),
            "sha256": hashlib.sha256(commerce_bytes).hexdigest(),
            "content_type": "application/json",
        },
    ]

    manifest = {
        "assembler_version": summary.get("assembler_version"),
        "slug": summary.get("slug", ""),
        "canonical_url": summary.get("canonical_url", ""),
        "site_dna_summary": summary.get("site_dna_summary", {}),
        "files": manifest_files,
    }

    return {
        "row_index": row_index,
        "status": "PASS",
        "content_type": pipeline_result.get("content_type", ""),
        "keyword": pipeline_result.get("keyword", ""),
        "slug": summary.get("slug", ""),
        "summary": summary,
        "markdown_summary": {
            "chars": len(md_text),
            "words": summary.get("markdown_words", 0),
            "sha256": manifest_files[0]["sha256"],
        },
        "html_summary": {
            "chars": len(html_text),
            "ssr_token_parity": summary.get("ssr_token_parity"),
            "ssr_token_parity_ok": summary.get("ssr_token_parity_ok"),
            "json_ld_graph_nodes": summary.get("json_ld_graph_nodes", 0),
            "sha256": manifest_files[1]["sha256"],
        },
        "media_summary": {
            "coverage": summary.get("media_pack_coverage"),
            "readiness": media_pack.get("readiness", {}),
            "render_job_queue_counts": summary.get("render_job_queue_counts"),
        },
        "commerce_summary": {
            "coverage": summary.get("commerce_pack_coverage"),
            "readiness": commerce_pack.get("readiness", {}),
        },
        "manifest": manifest,
        "deliverables": {
            "masterpiece_page_md": md_text,
            "masterpiece_page_ssr_html": html_text,
            "media_and_voice_production_pack": media_pack,
            "agentic_commerce_and_paid_pack": commerce_pack,
        },
    }


# ---------------------------------------------------------------------------
# Excel column & XML helpers
# ---------------------------------------------------------------------------
def col_index_to_letters(col_index_1based: int) -> str:
    """Convert 1-based column index to Excel column letters (1->A, 26->Z, 27->AA, 60->BH, 63->BK, 237->IC)."""
    if col_index_1based < 1:
        raise ValueError(f"Column index must be >= 1, got {col_index_1based}")
    letters: list[str] = []
    n = col_index_1based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters.append(chr(ord("A") + rem))
    return "".join(reversed(letters))


def col_letters_to_index(letters: str) -> int:
    """Convert Excel column letters to 0-based column index (A->0, Z->25, AA->26, BH->59, BK->62, IC->236)."""
    clean = (letters or "").strip().upper()
    if not clean or not clean.isalpha():
        raise ValueError(f"Invalid Excel column reference letters: {letters!r}")
    idx = 0
    for ch in clean:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _local_name(tag: str) -> str:
    """Return XML local tag name without namespace prefix."""
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _sanitize_xml_text(text: str) -> str:
    """Normalize line endings and strip characters disallowed by XML 1.0."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return _ILLEGAL_XML_CHARS_RE.sub("", normalized)


def _sanitize_sheet_name(sheet_name: str) -> str:
    """Sanitize worksheet title to satisfy Excel's 31-char and character restrictions."""
    cleaned = _INVALID_SHEET_NAME_RE.sub("_", str(sheet_name or "")).strip().strip("'")
    cleaned = _sanitize_xml_text(cleaned)[:31].strip("'")
    return cleaned or "Waterfall_v3"


def _serialize_cell_value(value: Any, *, truncate_for_excel: bool = False) -> str:
    """Serialize any Python value to a clean cell string."""
    if value is None:
        return ""
    if isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False)
    else:
        text = str(value)

    if truncate_for_excel:
        text = _sanitize_xml_text(text)
        if len(text) > EXCEL_MAX_CELL_CHARS:
            keep = EXCEL_MAX_CELL_CHARS - len(EXCEL_TRUNCATION_SUFFIX)
            text = text[:keep] + EXCEL_TRUNCATION_SUFFIX
    return text


def _extract_text_nodes(elem: ET.Element) -> str:
    """Concatenate all descendant `<t>` text elements (supports plain and rich-text `<si>`/`<is>`)."""
    parts: list[str] = []
    for node in elem.iter():
        if _local_name(node.tag) == "t" and node.text:
            parts.append(node.text)
    return "".join(parts)


def _read_zip_member_bounded(
    zf: zipfile.ZipFile,
    member_name: str,
    budget: list[int],
    *,
    max_member_bytes: int | None = None,
) -> bytes:
    """Read a ZIP member with strict per-member and total decompressed byte caps."""
    eff_max_member = MAX_XLSX_MEMBER_BYTES if max_member_bytes is None else int(max_member_bytes)
    info = zf.getinfo(member_name)
    if info.file_size > eff_max_member:
        raise ValueError(
            f"XLSX member {member_name!r} exceeds per-member limit ({info.file_size} > {eff_max_member} bytes)"
        )
    chunks: list[bytes] = []
    member_read = 0
    with zf.open(info, "r") as fh:
        while True:
            read_cap = min(65536, max(1, min(eff_max_member - member_read, budget[0]) + 1))
            chunk = fh.read(read_cap)
            if not chunk:
                break
            member_read += len(chunk)
            if member_read > eff_max_member:
                raise ValueError(
                    f"XLSX member {member_name!r} exceeded per-member limit of {eff_max_member} bytes while decompressing"
                )
            budget[0] -= len(chunk)
            if budget[0] < 0:
                raise ValueError(
                    f"XLSX archive exceeded total decompressed limit of {MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES} bytes"
                )
            chunks.append(chunk)
    return b"".join(chunks)


def _parse_xml_safe(xml_bytes: bytes, *, member_name: str = "") -> ET.Element:
    """Parse XML bytes after rejecting any DOCTYPE or ENTITY declarations (XML bomb protection)."""
    if _XML_DTD_OR_ENTITY_RE.search(xml_bytes) or _XML_DTD_OR_ENTITY_RE.search(
        xml_bytes.replace(b"\x00", b"")
    ):
        raise ValueError(f"Rejected forbidden DTD/ENTITY declaration in XLSX XML member {member_name!r}")
    if _DEFUSED_ET is not None:
        return _DEFUSED_ET.fromstring(xml_bytes)
    return ET.fromstring(xml_bytes)


def _resolve_first_sheet_path(
    zf: zipfile.ZipFile,
    *,
    budget: list[int] | None = None,
) -> str:
    """Resolve the zip member path for the first worksheet in an `.xlsx` archive."""
    names = set(zf.namelist())
    if "xl/worksheets/sheet1.xml" in names:
        return "xl/worksheets/sheet1.xml"

    eff_budget = budget if budget is not None else [MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES]

    # Attempt official OOXML workbook.xml -> workbook.xml.rels resolution
    if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
        wb_bytes = _read_zip_member_bounded(zf, "xl/workbook.xml", eff_budget)
        wb_root = _parse_xml_safe(wb_bytes, member_name="xl/workbook.xml")
        first_rid: str | None = None
        for elem in wb_root.iter():
            if _local_name(elem.tag) == "sheet":
                for attr_k, attr_v in elem.attrib.items():
                    if attr_k.endswith("}id") or attr_k == "id":
                        first_rid = attr_v
                        break
                if first_rid:
                    break
        if first_rid:
            rels_bytes = _read_zip_member_bounded(zf, "xl/_rels/workbook.xml.rels", eff_budget)
            rels_root = _parse_xml_safe(rels_bytes, member_name="xl/_rels/workbook.xml.rels")
            for rel in rels_root.iter():
                if _local_name(rel.tag) == "Relationship" and rel.attrib.get("Id") == first_rid:
                    target = rel.attrib.get("Target", "").lstrip("/")
                    cand = target if target.startswith("xl/") else f"xl/{target}"
                    if cand in names:
                        return cand

    sheet_candidates = sorted(
        n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
    )
    if sheet_candidates:
        return sheet_candidates[0]
    raise ValueError("No worksheet XML found inside .xlsx archive")


# ---------------------------------------------------------------------------
# Stdlib `.xlsx` reader & writer
# ---------------------------------------------------------------------------
def read_xlsx_rows(xlsx_bytes: bytes) -> list[list[str]]:
    """
    Parse the first worksheet of an OOXML `.xlsx` archive into dense string rows.

    Handles:
      - `xl/sharedStrings.xml` (`t="s"` shared string indices, including rich-text `<r><t>`)
      - Inline strings (`t="inlineStr"`, including `<is><t>` and `<is><r><t>`)
      - Direct string / numeric / boolean / formula-result cells (`<v>`)
      - Sparse column cell references (`A1`, `B1`, ..., `AA1`, `IC1`, `ID1`) so skipped
        empty Excel cells preserve exact column alignment.
    """
    if not xlsx_bytes:
        return []
    if len(xlsx_bytes) > MAX_XLSX_COMPRESSED_BYTES:
        raise ValueError(
            f"XLSX compressed payload ({len(xlsx_bytes)} bytes) exceeds limit ({MAX_XLSX_COMPRESSED_BYTES} bytes)"
        )

    with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
        infos = zf.infolist()
        if len(infos) > MAX_XLSX_ZIP_ENTRIES:
            raise ValueError(
                f"XLSX archive entry count ({len(infos)}) exceeds limit ({MAX_XLSX_ZIP_ENTRIES})"
            )
        total_declared = sum(max(0, info.file_size) for info in infos)
        if total_declared > MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES:
            raise ValueError(
                f"XLSX archive declared uncompressed size ({total_declared} bytes) exceeds limit "
                f"({MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES} bytes)"
            )
        budget = [MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES]
        names = set(zf.namelist())
        shared_strings: list[str] = []

        if "xl/sharedStrings.xml" in names:
            sst_bytes = _read_zip_member_bounded(zf, "xl/sharedStrings.xml", budget)
            sst_root = _parse_xml_safe(sst_bytes, member_name="xl/sharedStrings.xml")
            for elem in sst_root.iter():
                if _local_name(elem.tag) == "si":
                    shared_strings.append(_extract_text_nodes(elem))

        sheet_path = _resolve_first_sheet_path(zf, budget=budget)
        sheet_bytes = _read_zip_member_bounded(zf, sheet_path, budget)
        sheet_root = _parse_xml_safe(sheet_bytes, member_name=sheet_path)

    sheet_data: ET.Element | None = None
    for elem in sheet_root.iter():
        if _local_name(elem.tag) == "sheetData":
            sheet_data = elem
            break
    if sheet_data is None:
        return []

    parsed_rows: list[list[str]] = []
    for row_elem in sheet_data:
        if _local_name(row_elem.tag) != "row":
            continue

        row_map: dict[int, str] = {}
        col_cursor = 0
        for cell_elem in row_elem:
            if _local_name(cell_elem.tag) != "c":
                continue

            cell_ref = cell_elem.attrib.get("r", "")
            m = _CELL_REF_RE.match(cell_ref)
            if m:
                col_idx = col_letters_to_index(m.group(1))
            else:
                col_idx = col_cursor
            col_cursor = col_idx + 1

            cell_type = cell_elem.attrib.get("t", "")
            value = ""

            if cell_type == "inlineStr":
                is_elem = next(
                    (ch for ch in cell_elem if _local_name(ch.tag) == "is"), None
                )
                if is_elem is not None:
                    value = _extract_text_nodes(is_elem)
            elif cell_type == "s":
                v_elem = next(
                    (ch for ch in cell_elem if _local_name(ch.tag) == "v"), None
                )
                if v_elem is not None and v_elem.text is not None:
                    try:
                        sst_idx = int(v_elem.text.strip())
                        if 0 <= sst_idx < len(shared_strings):
                            value = shared_strings[sst_idx]
                    except ValueError:
                        value = v_elem.text
            elif cell_type == "b":
                v_elem = next(
                    (ch for ch in cell_elem if _local_name(ch.tag) == "v"), None
                )
                raw_b = (v_elem.text or "").strip() if v_elem is not None else ""
                if raw_b == "1":
                    value = "TRUE"
                elif raw_b == "0":
                    value = "FALSE"
                else:
                    value = raw_b
            else:
                v_elem = next(
                    (ch for ch in cell_elem if _local_name(ch.tag) == "v"), None
                )
                if v_elem is not None and v_elem.text is not None:
                    value = v_elem.text
                else:
                    is_elem = next(
                        (ch for ch in cell_elem if _local_name(ch.tag) == "is"), None
                    )
                    if is_elem is not None:
                        value = _extract_text_nodes(is_elem)

            row_map[col_idx] = value

        if not row_map:
            parsed_rows.append([])
        else:
            width = max(row_map.keys()) + 1
            dense_row = [""] * width
            for idx, val in row_map.items():
                dense_row[idx] = val
            parsed_rows.append(dense_row)

    return parsed_rows


def write_xlsx_workbook(
    rows: list[list[Any]], sheet_name: str = "Waterfall_v3"
) -> bytes:
    """
    Build a valid minimal OOXML `.xlsx` zip archive using only Python stdlib.

    Archive entries:
      - `[Content_Types].xml`
      - `_rels/.rels`
      - `xl/workbook.xml`
      - `xl/_rels/workbook.xml.rels`
      - `xl/styles.xml`
      - `xl/worksheets/sheet1.xml` (XML-escaped `inlineStr` cells)

    Opens cleanly in Excel / LibreOffice / Google Sheets and round-trips through
    `read_xlsx_rows()`.
    """
    safe_sheet_name = _sanitize_sheet_name(sheet_name)
    escaped_sheet_name = xml_escape(safe_sheet_name, {'"': "&quot;", "'": "&apos;"})

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        "</Types>"
    )

    root_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PKG_REL_NS}">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{MAIN_NS}" xmlns:r="{REL_NS}">'
        "<sheets>"
        f'<sheet name="{escaped_sheet_name}" sheetId="1" r:id="rId1"/>'
        "</sheets>"
        "</workbook>"
    )

    workbook_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PKG_REL_NS}">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
        "</Relationships>"
    )

    # Minimal ECMA-376 compliant styles.xml (Excel requires both `none` and `gray125` fills)
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<styleSheet xmlns="{MAIN_NS}">'
        '<fonts count="2">'
        '<font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font>'
        "</fonts>"
        '<fills count="2">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        "</fills>"
        '<borders count="1">'
        "<border><left/><right/><top/><bottom/><diagonal/></border>"
        "</borders>"
        '<cellStyleXfs count="1">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>'
        "</cellStyleXfs>"
        '<cellXfs count="2">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        "</cellXfs>"
        '<cellStyles count="1">'
        '<cellStyle name="Normal" xfId="0" builtinId="0"/>'
        "</cellStyles>"
        "</styleSheet>"
    )

    max_row = len(rows)
    max_col = max((len(r) for r in rows), default=0)

    sheet_parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        f'<worksheet xmlns="{MAIN_NS}">',
    ]
    if max_row > 0 and max_col > 0:
        end_ref = f"{col_index_to_letters(max_col)}{max_row}"
        sheet_parts.append(f'<dimension ref="A1:{end_ref}"/>')
    sheet_parts.append(
        '<sheetViews><sheetView tabSelected="1" workbookViewId="0"/></sheetViews>'
    )
    sheet_parts.append("<sheetData>")

    for row_idx, row in enumerate(rows, start=1):
        style_attr = ' s="1"' if row_idx == 1 else ""
        if not row:
            sheet_parts.append(f'<row r="{row_idx}"/>')
            continue
        row_chunks: list[str] = [f'<row r="{row_idx}">']
        for col_idx, raw_val in enumerate(row, start=1):
            cell_ref = f"{col_index_to_letters(col_idx)}{row_idx}"
            cell_text = _serialize_cell_value(raw_val, truncate_for_excel=True)
            if cell_text == "":
                row_chunks.append(f'<c r="{cell_ref}"{style_attr}/>')
            else:
                escaped_val = xml_escape(cell_text)
                row_chunks.append(
                    f'<c r="{cell_ref}"{style_attr} t="inlineStr">'
                    f'<is><t xml:space="preserve">{escaped_val}</t></is></c>'
                )
        row_chunks.append("</row>")
        sheet_parts.append("".join(row_chunks))

    sheet_parts.append("</sheetData></worksheet>")
    sheet_xml = "".join(sheet_parts)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml.encode("utf-8"))
        zf.writestr("_rels/.rels", root_rels_xml.encode("utf-8"))
        zf.writestr("xl/workbook.xml", workbook_xml.encode("utf-8"))
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels_xml.encode("utf-8"))
        zf.writestr("xl/styles.xml", styles_xml.encode("utf-8"))
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml.encode("utf-8"))

    return buf.getvalue()


# ---------------------------------------------------------------------------
# Stdlib `.csv` reader & writer
# ---------------------------------------------------------------------------
def read_csv_rows(csv_text: str) -> list[list[str]]:
    """Read a CSV string (with optional UTF-8 BOM) into non-empty string rows."""
    clean = (csv_text or "").lstrip("\ufeff")
    if not clean.strip():
        return []
    reader = csv.reader(io.StringIO(clean))
    return [row for row in reader if any(str(c).strip() for c in row)]


def write_csv_text(rows: list[list[Any]], *, include_bom: bool = True) -> str:
    """Serialize rows into a UTF-8-SIG (or plain UTF-8) CSV string."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    for row in rows:
        writer.writerow(
            [_serialize_cell_value(cell, truncate_for_excel=False) for cell in row]
        )
    text = buf.getvalue()
    return f"\ufeff{text}" if include_bom else text


# ---------------------------------------------------------------------------
# Subject-independent Excel upload parser (CSV / XLSX / raw rows)
# ---------------------------------------------------------------------------
def _decode_xlsx_base64(xlsx_base64: str) -> bytes:
    """Decode raw base64 (or data-URI base64) `.xlsx` payload to bytes."""
    raw = (xlsx_base64 or "").strip()
    if not raw:
        return b""
    if raw.lower().startswith("data:") and "," in raw:
        raw = raw.split(",", 1)[1].strip()
    max_b64_chars = ((MAX_XLSX_COMPRESSED_BYTES + 2) // 3) * 4 + 1024
    if len(raw) > max_b64_chars:
        raise ValueError(
            f"XLSX base64 payload ({len(raw)} chars) exceeds compressed limit ({MAX_XLSX_COMPRESSED_BYTES} bytes)"
        )
    decoded = base64.b64decode(raw)
    if len(decoded) > MAX_XLSX_COMPRESSED_BYTES:
        raise ValueError(
            f"XLSX compressed payload ({len(decoded)} bytes) exceeds limit ({MAX_XLSX_COMPRESSED_BYTES} bytes)"
        )
    return decoded


def _is_header_token(cell: str) -> bool:
    """Return True if a single cell looks like an Enterprise Waterfall column header."""
    s = cell.strip()
    if not s or "\n" in s or "\r" in s or len(s) > 80:
        return False
    if _FIELD_HEADER_RE.match(s):
        return True
    low = s.lower()
    if low in _KNOWN_INTAKE_HEADERS:
        return True
    if ":" in s:
        left, right = s.split(":", 1)
        if _FIELD_HEADER_RE.match(left.strip()) or right.strip().lower() in _KNOWN_INTAKE_HEADERS:
            return True
    return False


def _is_header_row(row: list[str]) -> bool:
    """Detect whether a table row is a column header row (never misclassifying Col A briefs)."""
    if not row:
        return False
    first = str(row[0]).strip()
    if _is_header_token(first):
        return True
    # Multi-column header where Col A might be blank or custom-named
    matched_left = sum(1 for cell in row[:7] if _is_header_token(str(cell)))
    return matched_left >= 2


_TEMPLATE_PLACEHOLDER_MARKERS: tuple[str, ...] = (
    "<primary target keyword>",
    "<describe website",
    "<comma-separated subtopics",
    "<target conversion or reader action>",
    "<global, country, or city>",
    "<landing_page_sales",
)

_DEFAULT_DROPDOWN_ONLY_VALUES: frozenset[str] = frozenset(
    {
        "landing_page_sales",
        "main_service_page",
        "informational_blog",
        "technical_deep_dive",
        "global",
        "https://example.com",
    }
)


def _is_placeholder_value(val: str) -> bool:
    s = val.strip()
    return not s or (s.startswith("<") and s.endswith(">"))


def _has_template_placeholder_marker(val: str) -> bool:
    low = val.strip().lower()
    return any(marker in low for marker in _TEMPLATE_PLACEHOLDER_MARKERS)


def _is_substantive_intake_cell(val: str) -> bool:
    """Return True if a cell carries real user content (not empty, placeholder, or bare default dropdown)."""
    s = val.strip()
    if _is_placeholder_value(s) or _has_template_placeholder_marker(s):
        return False
    if s.lower() in _DEFAULT_DROPDOWN_ONLY_VALUES:
        return False
    return True


def _is_template_metadata_row(row: list[str]) -> bool:
    """Detect structural metadata or unfilled skeleton rows from the master Excel template."""
    if not row or not any(str(c).strip() for c in row):
        return True
    c0 = str(row[0]).strip()
    c1 = str(row[1]).strip() if len(row) > 1 else ""

    if any(c0.startswith(pref) for pref in _METADATA_ROW_PREFIXES):
        return True
    if _STAGE_MODEL_META_RE.match(c0):
        return True
    if not c0 and (
        any(c1.startswith(pref) for pref in _METADATA_ROW_PREFIXES)
        or bool(_STAGE_MODEL_META_RE.match(c1))
    ):
        return True
    left_cells = [str(x).strip() for x in row[:7]]
    if any(_has_template_placeholder_marker(cell) for cell in left_cells) and not any(
        _is_substantive_intake_cell(cell) for cell in left_cells
    ):
        return True
    if _is_header_row(row):
        return True
    return False


def _maybe_parse_json_cell(val: Any) -> Any:
    """Parse JSON-encoded object/array strings (e.g. L1-904 or L1-005 cells) if valid JSON."""
    if not isinstance(val, str):
        return val
    s = val.strip()
    if (s.startswith("{") and s.endswith("}")) or (s.startswith("[") and s.endswith("]")):
        try:
            return json.loads(s)
        except json.JSONDecodeError:
            return val
    return val


_V48_PASSTHROUGH_KEYS: tuple[str, ...] = (
    "site_base_url",
    "first_party_evidence",
    "research_brief_path",
    "research_brief_sha256",
    "human_review",
)


def _normalize_row_dict_for_intake(row_dict: dict[str, Any]) -> dict[str, Any]:
    """Pre-normalize JSON-encoded fields in a row dict before passing to `parse_excel_intake_row`."""
    normalized: dict[str, Any] = {}
    for k, v in row_dict.items():
        if v is None:
            continue
        if isinstance(v, str) and not v.strip():
            continue
        k_low = str(k).strip().lower()
        if any(
            tok in k_low
            for tok in (
                "l1-904",
                "page_topics_and_outcome",
                "l1-005",
                "audience_and_persona_profile",
                "first_party_evidence",
                "human_review",
            )
        ):
            normalized[k] = _maybe_parse_json_cell(v)
        else:
            normalized[k] = v
    return normalized


def _extract_v48_passthrough_inputs(raw_map: dict[str, Any]) -> dict[str, Any]:
    """Extract optional v4.8 runtime gate keys cleanly for forwarding into `initial_inputs`."""
    out: dict[str, Any] = {}
    if not isinstance(raw_map, dict):
        return out
    for key in _V48_PASSTHROUGH_KEYS:
        val = raw_map.get(key)
        if val not in (None, ""):
            out[key] = _maybe_parse_json_cell(val)
    return out


def _is_metadata_dict(row_dict: dict[str, Any]) -> bool:
    """Detect whether a dict-shaped row represents template metadata or an unfilled skeleton."""
    if not row_dict:
        return True
    for cand in (
        "L1-000:excel_base_brief",
        "L1-000",
        "excel_base_brief",
        "col_a",
        "L1-903:overall_site_description",
        "L1-903",
        "overall_site_description",
    ):
        if row_dict.get(cand) not in (None, ""):
            val_str = str(row_dict[cand]).strip()
            if any(val_str.startswith(pref) for pref in _METADATA_ROW_PREFIXES):
                return True
            if _STAGE_MODEL_META_RE.match(val_str):
                return True

    str_values = [
        str(v).strip()
        for v in row_dict.values()
        if v not in (None, "") and not isinstance(v, (dict, list))
    ]
    has_structured_non_empty = any(
        isinstance(v, (dict, list)) and bool(v) for v in row_dict.values()
    )
    if (
        not has_structured_non_empty
        and any(_has_template_placeholder_marker(sv) for sv in str_values)
        and not any(_is_substantive_intake_cell(sv) for sv in str_values)
    ):
        return True
    return False


def _parse_table_rows(raw_rows: list[list[Any]]) -> list[dict[str, Any]]:
    """Parse a 2D row table (from `.xlsx`, `.csv`, or list-of-lists) into normalized intake dicts."""
    runner = _get_stage_runner()
    cleaned_rows = [
        ["" if c is None else str(c) for c in r]
        for r in raw_rows
        if any(str(c).strip() for c in r if c is not None)
    ]
    if not cleaned_rows:
        return []

    has_header = _is_header_row(cleaned_rows[0])
    headers = [str(h).strip() for h in cleaned_rows[0]] if has_header else []
    data_rows = cleaned_rows[1:] if has_header else cleaned_rows

    parsed_rows: list[dict[str, Any]] = []
    for row in data_rows:
        if _is_template_metadata_row(row):
            continue

        non_empty_indices = [i for i, cell in enumerate(row) if str(cell).strip()]
        if not non_empty_indices:
            continue

        if has_header:
            row_dict = {
                headers[i]: row[i]
                for i in range(min(len(headers), len(row)))
                if headers[i] and str(row[i]).strip()
            }
            if not row_dict or _is_metadata_dict(row_dict):
                continue
            norm_dict = _normalize_row_dict_for_intake(row_dict)
            parsed = runner.parse_excel_intake_row(norm_dict)
            extra_v48 = _extract_v48_passthrough_inputs(norm_dict)
            if extra_v48:
                parsed.setdefault("initial_inputs", {}).update(extra_v48)
            # Ensure intake_mode reflects exact Excel upload layout cleanly
            if non_empty_indices == [0] and _is_header_token(headers[0]):
                h0_low = headers[0].lower()
                if "l1-000" in h0_low or "excel_base_brief" in h0_low or h0_low in ("col_a", "base_brief", "structured_description"):
                    parsed["intake_mode"] = "single_first_column_excel"
                    parsed["excel_base_brief"]["intake_mode"] = "single_first_column_excel"
            elif any(idx in non_empty_indices for idx in (1, 2, 3, 4, 5, 6)):
                parsed["intake_mode"] = "multi_column_left_excel"
                parsed["excel_base_brief"]["intake_mode"] = "multi_column_left_excel"
            parsed_rows.append(parsed)
        else:
            if non_empty_indices == [0]:
                parsed = runner.parse_excel_intake_row(str(row[0]).strip())
                parsed["intake_mode"] = "single_first_column_excel"
                parsed["excel_base_brief"]["intake_mode"] = "single_first_column_excel"
                parsed_rows.append(parsed)
            else:
                pos_dict: dict[str, Any] = {}
                for idx, header_key in enumerate(_POSITIONAL_LEFT_COLUMNS):
                    if idx < len(row) and str(row[idx]).strip():
                        pos_dict[header_key] = row[idx]
                norm_dict = _normalize_row_dict_for_intake(pos_dict)
                parsed = runner.parse_excel_intake_row(norm_dict)
                parsed["intake_mode"] = "multi_column_left_excel"
                parsed["excel_base_brief"]["intake_mode"] = "multi_column_left_excel"
                parsed_rows.append(parsed)

    return parsed_rows


def parse_uploaded_excel_payload(
    *,
    csv_text: str | None = None,
    xlsx_base64: str | None = None,
    rows: list[Any] | None = None,
) -> list[dict[str, Any]]:
    """
    Parse an uploaded Excel payload (`.xlsx` base64, `.csv` text, or raw row lists/dicts)
    into normalized subject-independent intake dicts ready for `run_pipeline(...)`.

    Supports BOTH:
      1. Single-First-Column Mode (`Col A` `L1-000` structured or freeform site+page brief)
      2. Multi-Column Leftmost Mode (`Cols A..G`: `excel_base_brief`,
         `overall_site_description`, `content_type_profile`, `keyword`,
         `page_topics_and_outcome`, `location`, `site_base_url`)
    Automatically skips template metadata rows (`EXCEL_COL_1_...`,
    `L1|deterministic_tool_tier|...`, objective rows, and unfilled `<primary target keyword>` rows).
    """
    if isinstance(xlsx_base64, str) and xlsx_base64.strip():
        xlsx_bytes = _decode_xlsx_base64(xlsx_base64)
        return _parse_table_rows(read_xlsx_rows(xlsx_bytes))

    if isinstance(csv_text, str) and csv_text.strip():
        return _parse_table_rows(read_csv_rows(csv_text))

    if rows is not None:
        if not rows:
            return []
        # 2D table (list of lists/tuples)
        if all(isinstance(r, (list, tuple)) for r in rows):
            return _parse_table_rows([list(r) for r in rows])

        runner = _get_stage_runner()
        parsed_out: list[dict[str, Any]] = []
        for item in rows:
            if isinstance(item, dict):
                if _is_metadata_dict(item):
                    continue
                norm_dict = _normalize_row_dict_for_intake(item)
                if norm_dict:
                    parsed = runner.parse_excel_intake_row(norm_dict)
                    extra_v48 = _extract_v48_passthrough_inputs(norm_dict)
                    if extra_v48:
                        parsed.setdefault("initial_inputs", {}).update(extra_v48)
                    parsed_out.append(parsed)
            elif isinstance(item, str):
                s = item.strip()
                if not s or _is_template_metadata_row([s]):
                    continue
                parsed_out.append(runner.parse_excel_intake_row(s))
            elif isinstance(item, (list, tuple)):
                parsed_out.extend(_parse_table_rows([list(item)]))
        return parsed_out

    return []


# ---------------------------------------------------------------------------
# Dynamic v3 Active-Column (60 + 3 = 63) Export Schema & Batch Orchestrator
# ---------------------------------------------------------------------------
def get_active_export_columns(
    bundle: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Return `(active_fields, full_column_headers)` strictly ordered by `field_library_v2.json`
    active left-to-right column order (`L1-000`..`L7-612`, 60 active v3 columns) plus trailing
    summary columns (`MASTERPIECE_SCORE`, `MASTERPIECE_TIER`, `VALIDATION_STATUS`) = 63 columns.
    """
    if bundle is None:
        bundle = _get_stage_runner().load_enterprise_bundle()
    active_fields = [f for f in bundle["fields"] if f.get("is_active", True)]
    headers = [f"{f['field_id']}:{f['field_name']}" for f in active_fields] + list(
        TRAILING_SUMMARY_COLUMNS
    )
    return active_fields, headers


def parse_xlsx_bytes(xlsx_bytes: bytes) -> list[list[str]]:
    """Alias for `read_xlsx_rows(xlsx_bytes)` returning exact column-aligned string rows."""
    return read_xlsx_rows(xlsx_bytes)


def generate_blank_excel_template_xlsx_bytes(
    include_structural_guide_row: bool = True,
    *,
    sheet_name: str = "Waterfall_v3_Intake",
    bundle: dict[str, Any] | None = None,
) -> bytes:
    """
    Generate a valid stdlib-only OOXML `.xlsx` blank 63-column (`Cols A..BK`) intake
    workbook (60 active v3 columns + 3 trailing summary columns) with zero industry bias.
    Round-trips cleanly through `read_xlsx_rows()` / `parse_xlsx_bytes()`, and all
    structural/placeholder rows are automatically skipped by `parse_uploaded_excel_payload()`.
    """
    active_fields, headers = get_active_export_columns(bundle)
    rows: list[list[str]] = [headers]

    if include_structural_guide_row:
        roles: list[str] = []
        tiers: list[str] = []
        objectives: list[str] = []
        for fdef in active_fields:
            fid = str(fdef.get("field_id") or "")
            lvl = int(fdef.get("waterfall_level") or 0)
            fmode = str(fdef.get("field_mode") or "")
            exec_cfg = fdef.get("execution_config") or {}
            cap_tier = str(exec_cfg.get("capability_tier") or "extractor_tier")
            render_tier = str(exec_cfg.get("render_tier") or "none")

            if fid == "L1-000":
                role = "EXCEL_COL_1_STRUCTURED_BASE_BRIEF"
            elif fid in ("L1-903", "L1-901", "L1-001", "L1-904", "L1-002", "L1-007"):
                role = "EXCEL_LEFT_INTAKE_COLUMN"
            elif fid == "L1-902":
                role = "AUTO_GOOGLE_UPDATE_WINDOW_TAG"
            elif fid == "L1-905":
                role = "LLM_DYNAMIC_SITE_DNA_AND_PROMPT_ADAPTER"
            elif fmode == "deterministic_tool" or cap_tier == "deterministic_tool_tier":
                role = f"DETERMINISTIC_TOOL_STAGE_L{lvl}"
            else:
                role = f"AUTO_WATERFALL_STAGE_L{lvl}"
            roles.append(role)
            tiers.append(f"L{lvl}|{cap_tier}|{render_tier}")
            obj = str((fdef.get("system_instruction") or {}).get("objective") or "").strip()
            objectives.append(obj[:240])

        roles.extend(["TRAILING_SUMMARY_SCORE", "TRAILING_SUMMARY_TIER", "TRAILING_SUMMARY_STATUS"])
        tiers.extend(["SYSTEM|scorer|none", "SYSTEM|scorer|none", "SYSTEM|validator|none"])
        objectives.extend(
            [
                "Composite Masterpiece score (0-100) populated on export.",
                "Masterpiece quality tier populated on export.",
                "Overall pipeline validation status (PASS/FAIL/HARD_FAIL) populated on export.",
            ]
        )
        rows.extend([roles, tiers, objectives])

    # Single unfilled placeholder skeleton row (auto-skipped by parse_uploaded_excel_payload)
    placeholder_row = [""] * len(headers)
    if placeholder_row:
        placeholder_row[0] = (
            "Site Description: <describe website, business/domain, authority, brand voice>\n"
            "Page Type: <landing_page_sales | main_service_page | informational_blog | technical_deep_dive>\n"
            "Main Keyword: <primary target keyword>\n"
            "Topics: <comma-separated subtopics or questions to cover>\n"
            "Desired Outcome: <target conversion or reader action>\n"
            "Target Market: <Global, country, or city>"
        )
    rows.append(placeholder_row)

    return write_xlsx_workbook(rows, sheet_name=sheet_name)


def _build_export_row(
    pipeline_result: dict[str, Any] | None,
    active_fields: list[dict[str, Any]],
    *,
    intake: dict[str, Any],
    error: str | None = None,
) -> list[str]:
    """Assemble one dynamic left-to-right output row (60 active v3 fields + 3 summary columns = 63)."""
    fields_map: dict[str, Any] = (
        dict(pipeline_result.get("fields") or {})
        if isinstance(pipeline_result, dict)
        else {}
    )
    if not fields_map:
        # Fallback intake columns on hard runtime error so row remains traceable
        fields_map["L1-000"] = intake.get("excel_base_brief")
        fields_map["L1-903"] = intake.get("site_description")
        fields_map["L1-901"] = intake.get("content_type")
        fields_map["L1-001"] = intake.get("keyword")
        fields_map["L1-904"] = intake.get("page_topics_and_outcome")
        fields_map["L1-002"] = intake.get("location")
        site_url = (intake.get("initial_inputs") or {}).get("site_base_url")
        if site_url:
            fields_map["L1-007"] = site_url

    row_cells: list[str] = []
    for fdef in active_fields:
        fid = fdef["field_id"]
        val = fields_map.get(fid)
        row_cells.append(_serialize_cell_value(val, truncate_for_excel=False))

    ms = (
        pipeline_result.get("masterpiece_score")
        if isinstance(pipeline_result, dict)
        else None
    )
    score_str = (
        str(ms["composite_score"])
        if isinstance(ms, dict) and ms.get("composite_score") is not None
        else ""
    )
    tier_str = str(ms.get("tier", "")) if isinstance(ms, dict) else ""
    status_str = (
        str(pipeline_result.get("status", "ERROR"))
        if isinstance(pipeline_result, dict)
        else f"ERROR: {error}" if error else "ERROR"
    )
    row_cells.extend([score_str, tier_str, status_str])
    return row_cells


def build_single_row_excel_export(
    pipeline_result: dict[str, Any],
    *,
    sheet_name: str = "Waterfall_v3",
    intake: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Export one completed pipeline result as a full 63-column (60 active + 3 summary) CSV + base64 OOXML `.xlsx`."""
    runner = _get_stage_runner()
    bundle = runner.load_enterprise_bundle()
    active_fields, headers = get_active_export_columns(bundle)
    eff_intake = dict(intake or {})
    if not eff_intake:
        eff_intake = {
            "content_type": pipeline_result.get("content_type", ""),
            "webpage_kind": pipeline_result.get("webpage_kind", pipeline_result.get("content_type", "")),
            "keyword": pipeline_result.get("keyword", ""),
            "location": pipeline_result.get("location", "Global"),
        }
    row_cells = _build_export_row(pipeline_result, active_fields, intake=eff_intake)
    table = [headers, row_cells]
    fields_map = pipeline_result.get("fields") if isinstance(pipeline_result.get("fields"), dict) else {}
    empty_column_ids = [
        str(f["field_id"])
        for f, cell in zip(active_fields, row_cells[: len(active_fields)])
        if not str(cell).strip() or fields_map.get(f["field_id"]) in (None, "", [], {})
    ]
    filled_count = len(active_fields) - len(empty_column_ids)
    row_dict = {hdr: cell for hdr, cell in zip(headers, row_cells)}
    exported_csv = write_csv_text(table, include_bom=True)
    exported_xlsx_bytes = write_xlsx_workbook(table, sheet_name=sheet_name)
    exported_xlsx_base64 = base64.b64encode(exported_xlsx_bytes).decode("ascii")
    return {
        "columns": headers,
        "active_field_count": len(active_fields),
        "column_count": len(headers),
        "filled_column_count": filled_count,
        "empty_column_ids": empty_column_ids,
        "row_dict": row_dict,
        "exported_csv": exported_csv,
        "exported_xlsx_base64": exported_xlsx_base64,
    }


def run_excel_batch(
    *,
    csv_text: str | None = None,
    xlsx_base64: str | None = None,
    rows: list[Any] | None = None,
    dry_run: bool = True,
    start_stage: int = 1,
    end_stage: int = 7,
    max_rows: int = 25,
    analysis_date: str | None = None,
    executor: Callable[[dict[str, Any], dict[str, Any], str, dict[str, Any]], Any] | None = None,
    strict_hard_fail: bool = True,
    max_workers: int | None = None,
    max_repair_attempts: int = 2,
    refinement_passes: int = 1,
    use_batching: bool = True,
    batch_size: int = 6,
    use_council_deliberation: bool = True,
    use_adaptive_routing: bool = True,
    sheet_name: str = "Waterfall_v3",
    compile_deliverables_per_row: bool = False,
    site_base_url: str | None = None,
    upload_gcs: bool = False,
    gcs_bucket: str | None = None,
    gcs_prefix: str | None = None,
    defer_media: bool = False,
    media_only: bool = False,
    fill_all_columns: bool = True,
    formula_mode: bool | None = None,
    strict_research_gate: bool | None = None,
    enforce_evidence_gate: bool | None = None,
    auto_crawl_site: bool = False,
) -> dict[str, Any]:
    """
    Execute the 7-stage Enterprise Waterfall v3 pipeline across every parsed intake row
    and return the complete active-column table (60 active v3 columns + 3 trailing summary
    columns = 63 columns) with both UTF-8-SIG CSV and base64-encoded OOXML `.xlsx` exports.

    When `compile_deliverables_per_row=True`, dynamically loads sibling
    `assemble_masterpiece_deliverable.py` and attaches per-row compiled Markdown, SSR HTML,
    Media/Voice, Commerce, and Manifest summaries under `row_deliverables` (plus compact
    `deliverable_summary` on each `resultsSummary` item).

    When `upload_gcs=True`, uploads the exported 63-column `.xlsx`, UTF-8-SIG `.csv`, and
    `batch_manifest.json` (plus per-row deliverable bundles if compiled) to GCS using the
    GCP metadata server access token (or returns a clean `dry_run` plan off-GCP).

    Supports two-phase deferred media execution across all rows:
      - `defer_media=True`: Phase 1 content-first (L1–L4, L6–L7), defers L5 media.
        Each row's `media_status` is set to `"DEFERRED_TO_LATER_STAGE"`.
      - `media_only=True`: Phase 2 deferred media studio — runs ONLY Stage L5
        derived from finalized L4 + L1-905 website stylistic DNA.
    """
    if start_stage < 1 or end_stage > 7 or start_stage > end_stage:
        raise ValueError(
            f"Invalid stage range: start_stage={start_stage}, end_stage={end_stage} (must satisfy 1 <= start <= end <= 7)"
        )
    if defer_media and media_only:
        raise ValueError("Cannot set both defer_media=True and media_only=True.")
    effective_max_rows = max(0, int(max_rows))

    runner = _get_stage_runner()
    bundle = runner.load_enterprise_bundle()
    active_fields, headers = get_active_export_columns(bundle)
    assembler = _get_deliverable_assembler() if compile_deliverables_per_row else None

    parsed_rows = parse_uploaded_excel_payload(
        csv_text=csv_text,
        xlsx_base64=xlsx_base64,
        rows=rows,
    )
    selected_rows = parsed_rows[:effective_max_rows]
    cross_row_graph = build_cross_row_sibling_link_index(selected_rows)
    sibling_nodes = cross_row_graph["nodes"]

    output_table: list[list[Any]] = [headers]
    results_summary: list[dict[str, Any]] = []
    row_deliverables: list[dict[str, Any]] = []
    passed_count = 0

    for idx, intake in enumerate(selected_rows, start=1):
        t0 = time.perf_counter()
        try:
            row_node = sibling_nodes[idx - 1] if idx - 1 < len(sibling_nodes) else None
            row_siblings = [
                n for n in sibling_nodes if row_node is None or n["slug"] != row_node["slug"]
            ]
            row_initial_inputs = dict(intake.get("initial_inputs") or {})
            if row_siblings:
                row_initial_inputs["batch_sibling_pages"] = row_siblings
            is_single_col = intake.get("intake_mode") == "single_first_column_excel"
            row_excel_brief = intake["excel_base_brief"] if is_single_col else None
            row_excel_multi: dict[str, Any] | None = None
            if not is_single_col:
                row_excel_multi = {
                    "L1-903": intake["site_description"],
                    "L1-901": intake["content_type"],
                    "L1-001": intake["keyword"],
                    "L1-904": intake["page_topics_and_outcome"],
                    "L1-002": intake["location"],
                    "source_text": intake["source_text"],
                }
                site_url = row_initial_inputs.get("site_base_url")
                if site_url:
                    row_excel_multi["L1-007"] = site_url
            res = runner.run_pipeline(
                content_type=intake["content_type"],
                keyword=intake["keyword"],
                location=intake["location"],
                analysis_date=analysis_date,
                start_stage=start_stage,
                end_stage=end_stage,
                dry_run=dry_run,
                initial_inputs=row_initial_inputs or None,
                executor=executor,
                strict_hard_fail=strict_hard_fail,
                max_workers=max_workers,
                max_repair_attempts=max_repair_attempts,
                topic=intake["topic"],
                desired_outcome=intake["desired_outcome"],
                source_text=intake["source_text"],
                site_description=intake["site_description"],
                excel_base_brief=row_excel_brief,
                excel_row=row_excel_multi,
                refinement_passes=refinement_passes,
                use_batching=use_batching,
                batch_size=batch_size,
                use_council_deliberation=use_council_deliberation,
                use_adaptive_routing=use_adaptive_routing,
                defer_media=defer_media,
                media_only=media_only,
                webpage_kind=str(intake.get("webpage_kind") or ""),
                fill_all_columns=bool(fill_all_columns),
                formula_mode=formula_mode,
                strict_research_gate=strict_research_gate,
                enforce_evidence_gate=enforce_evidence_gate,
                auto_crawl_site=bool(auto_crawl_site),
            )
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            row_status = str(res.get("status", "FAIL"))
            if row_status == "PASS":
                passed_count += 1
            ms = res.get("masterpiece_score")
            # Compute per-row media_status for two-phase deferred media support
            if defer_media:
                row_media_status = "DEFERRED_TO_LATER_STAGE"
            elif media_only:
                row_media_status = "MEDIA_ONLY_PHASE"
            else:
                # Check if any L5-* fields are present in the result
                res_fields = res.get("fields") or {}
                has_l5 = any(k.startswith("L5-") for k in res_fields if res_fields[k] not in (None, ""))
                row_media_status = "INLINE_WITH_PIPELINE" if has_l5 else "NOT_APPLICABLE"
            row_fields_map = res.get("fields") or {}
            row_filled_count = sum(
                1 for fdef in active_fields if row_fields_map.get(fdef["field_id"]) not in (None, "", [], {})
            )
            row_summary: dict[str, Any] = {
                "row_index": idx,
                "intake_mode": intake["intake_mode"],
                "content_type": res["content_type"],
                "webpage_kind": res.get("webpage_kind", intake.get("webpage_kind", res["content_type"])),
                "filled_column_count": row_filled_count,
                "keyword": res["keyword"],
                "location": res["location"],
                "site_description": intake["site_description"],
                "status": row_status,
                "media_status": row_media_status,
                "stages_requested": res["stages_requested"],
                "halted_stage": res.get("halted_stage"),
                "validation_summary": res["validation_summary"],
                "masterpiece_score": (
                    ms.get("composite_score") if isinstance(ms, dict) else None
                ),
                "masterpiece_tier": (
                    ms.get("tier") if isinstance(ms, dict) else None
                ),
                "elapsed_ms": elapsed_ms,
            }
            if assembler is not None:
                eff_site_url = (
                    site_base_url
                    or (intake.get("initial_inputs") or {}).get("site_base_url")
                    or (res.get("fields") or {}).get("L1-007")
                    or None
                )
                try:
                    compiled_row = _compile_row_deliverable_bundle(
                        assembler,
                        res,
                        row_index=idx,
                        site_base_url=str(eff_site_url) if eff_site_url else None,
                    )
                    row_deliverables.append(compiled_row)
                    c_sum = compiled_row["summary"]
                    row_summary["deliverable_summary"] = {
                        "slug": compiled_row["slug"],
                        "canonical_url": c_sum.get("canonical_url"),
                        "markdown_chars": c_sum.get("markdown_chars"),
                        "markdown_words": c_sum.get("markdown_words"),
                        "html_chars": c_sum.get("html_chars"),
                        "ssr_token_parity": c_sum.get("ssr_token_parity"),
                        "ssr_token_parity_ok": c_sum.get("ssr_token_parity_ok"),
                        "media_pack_coverage": c_sum.get("media_pack_coverage"),
                        "commerce_pack_coverage": c_sum.get("commerce_pack_coverage"),
                        "json_ld_graph_nodes": c_sum.get("json_ld_graph_nodes"),
                        "manifest_files": [
                            f["name"] for f in compiled_row["manifest"]["files"]
                        ],
                    }
                except Exception as comp_exc:  # noqa: BLE001
                    err_entry = {
                        "row_index": idx,
                        "status": "ERROR",
                        "content_type": res.get("content_type", ""),
                        "keyword": res.get("keyword", ""),
                        "error": str(comp_exc),
                    }
                    row_deliverables.append(err_entry)
                    row_summary["deliverable_summary"] = {
                        "status": "ERROR",
                        "error": str(comp_exc),
                    }
            results_summary.append(row_summary)
            output_table.append(
                _build_export_row(res, active_fields, intake=intake)
            )
        except Exception as exc:  # noqa: BLE001
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            results_summary.append(
                {
                    "row_index": idx,
                    "intake_mode": intake.get("intake_mode", "unknown"),
                    "content_type": intake.get("content_type", ""),
                    "keyword": intake.get("keyword", ""),
                    "location": intake.get("location", ""),
                    "site_description": intake.get("site_description", ""),
                    "status": "ERROR",
                    "media_status": "DEFERRED_TO_LATER_STAGE" if defer_media else ("MEDIA_ONLY_PHASE" if media_only else "ERROR"),
                    "stages_requested": [start_stage, end_stage],
                    "halted_stage": None,
                    "validation_summary": {
                        "total_fields_executed": 0,
                        "passed_fields": 0,
                        "failed_fields": 0,
                        "hard_fail_fields": 0,
                    },
                    "masterpiece_score": None,
                    "masterpiece_tier": None,
                    "elapsed_ms": elapsed_ms,
                    "error": str(exc),
                }
            )
            if assembler is not None:
                row_deliverables.append(
                    {
                        "row_index": idx,
                        "status": "ERROR",
                        "content_type": intake.get("content_type", ""),
                        "keyword": intake.get("keyword", ""),
                        "error": str(exc),
                    }
                )
            output_table.append(
                _build_export_row(None, active_fields, intake=intake, error=str(exc))
            )

    row_count = len(selected_rows)
    batch_status = "PASS" if (row_count > 0 and passed_count == row_count) else "PARTIAL"

    exported_csv = write_csv_text(output_table, include_bom=True)
    exported_xlsx_bytes = write_xlsx_workbook(output_table, sheet_name=sheet_name)
    exported_xlsx_base64 = base64.b64encode(exported_xlsx_bytes).decode("ascii")

    batch_out: dict[str, Any] = {
        "status": batch_status,
        "row_count": row_count,
        "passed_row_count": passed_count,
        "failed_row_count": row_count - passed_count,
        "truncated_row_count": max(0, len(parsed_rows) - row_count),
        "active_field_count": len(active_fields),
        "column_count": len(headers),
        "columns": headers,
        "defer_media": defer_media,
        "media_only": media_only,
        "media_status": (
            "DEFERRED_TO_LATER_STAGE" if defer_media
            else ("MEDIA_ONLY_PHASE" if media_only else "INLINE_WITH_PIPELINE")
        ),
        "compile_deliverables_per_row": bool(compile_deliverables_per_row),
        "cross_row_interlinking_graph": cross_row_graph,
        "resultsSummary": results_summary,
        "exported_csv": exported_csv,
        "exported_xlsx_base64": exported_xlsx_base64,
    }
    if compile_deliverables_per_row:
        batch_out["row_deliverables"] = row_deliverables
    if upload_gcs:
        batch_out["gcs_upload"] = upload_excel_batch_to_gcs(
            batch_out,
            bucket_name=gcs_bucket,
            prefix=gcs_prefix,
        )
    else:
        batch_out["gcs_upload"] = {
            "status": "skipped",
            "reason": "upload_gcs not requested",
        }
    return batch_out


# ---------------------------------------------------------------------------
# Cross-Row Hub-and-Spoke Interlinking Graph (v3.8)
# ---------------------------------------------------------------------------
_PILLAR_ARCHETYPES: frozenset[str] = frozenset(
    {"main_service_page", "landing_page_sales"}
)


def _slugify_keyword(raw: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (raw or "").strip().lower()).strip("-")
    return s[:72] or "page"


def build_cross_row_sibling_link_index(
    parsed_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Build a connected, subject-independent hub-and-spoke `cross_row_interlinking_graph`
    from a list of parsed multi-row Excel intake dicts (or raw row dicts).

    Guarantees `orphan_slugs == []` whenever `len(nodes) >= 2`:
      - Every `pillar` (`main_service_page`, `landing_page_sales`) links to its cluster
        spokes (`informational_blog`, `technical_deep_dive`) and sibling pillars.
      - Every `cluster_spoke` links back to all pillars (and to adjacent spokes if no
        pillar exists in the batch).
    """
    runner = _get_stage_runner()
    nodes: list[dict[str, Any]] = []
    seen_slugs: dict[str, int] = {}

    for idx, raw_row in enumerate(parsed_rows or [], start=1):
        row = (
            raw_row
            if isinstance(raw_row, dict) and "content_type" in raw_row and "keyword" in raw_row
            else runner.parse_excel_intake_row(raw_row)
        )
        arch = str(row.get("content_type") or row.get("archetype_id") or "landing_page_sales").strip()
        kw = str(row.get("keyword") or row.get("primary_keyword") or f"page-{idx}").strip()
        explicit_slug = (
            row.get("target_url_slug")
            or (row.get("initial_inputs") or {}).get("target_url_slug")
            or (row.get("initial_inputs") or {}).get("slug")
            or ""
        )
        base_slug = _slugify_keyword(str(explicit_slug) if explicit_slug else kw)
        if base_slug in seen_slugs:
            seen_slugs[base_slug] += 1
            slug = f"{base_slug}-{seen_slugs[base_slug]}"
        else:
            seen_slugs[base_slug] = 1
            slug = base_slug

        hub_role = "pillar" if arch in _PILLAR_ARCHETYPES else "cluster_spoke"
        nodes.append(
            {
                "row_index": idx,
                "slug": slug,
                "href": f"/{slug}",
                "primary_keyword": kw,
                "archetype_id": arch,
                "hub_role": hub_role,
            }
        )

    pillar_nodes = [n for n in nodes if n["hub_role"] == "pillar"]
    spoke_nodes = [n for n in nodes if n["hub_role"] == "cluster_spoke"]
    pillar_slugs = [n["slug"] for n in pillar_nodes]
    spoke_slugs = [n["slug"] for n in spoke_nodes]

    directed_edges: list[dict[str, str]] = []
    seen_edges: set[tuple[str, str]] = set()

    def _add_edge(src: dict[str, Any], dst: dict[str, Any], relation: str) -> None:
        key = (src["slug"], dst["slug"])
        if src["slug"] == dst["slug"] or key in seen_edges:
            return
        seen_edges.add(key)
        directed_edges.append(
            {
                "source_slug": src["slug"],
                "target_slug": dst["slug"],
                "target_href": dst["href"],
                "anchor_text_hint": dst["primary_keyword"],
                "link_relation": relation,
            }
        )

    if len(nodes) >= 2:
        if pillar_nodes and spoke_nodes:
            # Bidirectional hub <-> spoke
            for p in pillar_nodes:
                for s in spoke_nodes:
                    _add_edge(p, s, "pillar_to_spoke")
                    _add_edge(s, p, "spoke_to_pillar")
            # Cross-link sibling pillars
            for i in range(len(pillar_nodes)):
                nxt = pillar_nodes[(i + 1) % len(pillar_nodes)]
                _add_edge(pillar_nodes[i], nxt, "pillar_to_pillar")
        else:
            # Ring-connect homogeneous batches so zero pages are orphaned
            for i in range(len(nodes)):
                nxt = nodes[(i + 1) % len(nodes)]
                _add_edge(nodes[i], nxt, "sibling_cross_link")

    inbound_counts = {n["slug"]: 0 for n in nodes}
    outbound_counts = {n["slug"]: 0 for n in nodes}
    for e in directed_edges:
        outbound_counts[e["source_slug"]] = outbound_counts.get(e["source_slug"], 0) + 1
        inbound_counts[e["target_slug"]] = inbound_counts.get(e["target_slug"], 0) + 1

    orphan_slugs = (
        [
            n["slug"]
            for n in nodes
            if inbound_counts.get(n["slug"], 0) == 0
            or outbound_counts.get(n["slug"], 0) == 0
        ]
        if len(nodes) >= 2
        else []
    )

    return {
        "node_count": len(nodes),
        "edge_count": len(directed_edges),
        "nodes": nodes,
        "directed_edges": directed_edges,
        "pillar_slugs": pillar_slugs,
        "spoke_slugs": spoke_slugs,
        "orphan_slugs": orphan_slugs,
    }


# ---------------------------------------------------------------------------
# Timeout-Safe Wave Planner & Checkpointed Wave Row Executor (v3.5)
# ---------------------------------------------------------------------------
def build_timeout_safe_wave_plan(
    archetype_id: str = "landing_page_sales",
    max_llm_cols_per_wave: int = 4,
    *,
    bundle: dict[str, Any] | None = None,
    defer_media: bool = False,
    media_only: bool = False,
    fill_all_columns: bool = False,
) -> list[dict[str, Any]]:
    """
    Build a deterministic, topologically ordered, Cloud-Run-timeout-safe sub-wave plan
    for any Enterprise Waterfall v3 archetype (or any custom webpage kind when `fill_all_columns=True`).

    Supports two-phase execution:
      - `defer_media=True`: omits Stage L5 (media/voice/video) for fast content-first generation.
      - `media_only=True`: plans ONLY Stage L5 (derived later from finalized L4 page content + L1-905 style DNA).
    """
    if defer_media and media_only:
        raise ValueError("Cannot set both defer_media=True and media_only=True.")
    runner = _get_stage_runner()
    if bundle is None:
        bundle = runner.load_enterprise_bundle()
    templates = bundle.get("templates") or {}
    if fill_all_columns:
        archetype_id = runner.normalize_content_type_alias(archetype_id)
    elif archetype_id not in templates:
        raise ValueError(
            f"Unsupported archetype_id '{archetype_id}'. Supported: {sorted(templates.keys())}"
        )
    chunk_limit = max(1, int(max_llm_cols_per_wave))

    waves_out: list[dict[str, Any]] = []
    wave_idx = 0

    stage_levels = [5] if media_only else ([s for s in range(1, 8) if s != 5] if defer_media else list(range(1, 8)))
    for stage_level in stage_levels:
        raw_fields = runner.get_template_stage_fields(
            archetype_id, stage_level, bundle, fill_all_columns=bool(fill_all_columns)
        )
        if not raw_fields:
            continue
        _ordered, stage_topo_waves = runner.topological_sort_stage(raw_fields)
        by_id = {f["field_id"]: f for f in raw_fields}

        for topo_i, topo_ids in enumerate(stage_topo_waves, start=1):
            det_ids: list[str] = []
            llm_ids: list[str] = []
            for fid in topo_ids:
                fdef = by_id[fid]
                fmode = str(fdef.get("field_mode") or "")
                cap_tier = str((fdef.get("execution_config") or {}).get("capability_tier") or "")
                if fmode == "deterministic_tool" or cap_tier == "deterministic_tool_tier":
                    det_ids.append(fid)
                else:
                    llm_ids.append(fid)

            # Pack deterministic tools together in their own fast wave (or first)
            if det_ids:
                wave_idx += 1
                waves_out.append(
                    {
                        "wave_index": wave_idx,
                        "wave_id": f"L{stage_level}-W{wave_idx:02d}",
                        "stage_level": stage_level,
                        "topo_wave": topo_i,
                        "execution_kind": "deterministic_tool",
                        "field_ids": det_ids,
                        "column_count": len(det_ids),
                        "llm_column_count": 0,
                        "estimated_max_seconds": 5,
                    }
                )

            # Split LLM columns into chunks of <= max_llm_cols_per_wave
            for start in range(0, len(llm_ids), chunk_limit):
                chunk = llm_ids[start : start + chunk_limit]
                wave_idx += 1
                waves_out.append(
                    {
                        "wave_index": wave_idx,
                        "wave_id": f"L{stage_level}-W{wave_idx:02d}",
                        "stage_level": stage_level,
                        "topo_wave": topo_i,
                        "execution_kind": "llm",
                        "field_ids": chunk,
                        "column_count": len(chunk),
                        "llm_column_count": len(chunk),
                        "estimated_max_seconds": min(180, max(30, len(chunk) * 35)),
                    }
                )

    return waves_out


def run_row_via_waves(
    row_input: Any,
    *,
    dry_run: bool = True,
    max_llm_cols_per_wave: int = 4,
    analysis_date: str | None = None,
    executor: Callable[[dict[str, Any], dict[str, Any], str, dict[str, Any]], Any] | None = None,
    state: dict[str, Any] | None = None,
    strict_hard_fail: bool = True,
    max_workers: int | None = None,
    max_repair_attempts: int = 2,
    use_batching: bool = True,
    batch_size: int = 6,
    use_council_deliberation: bool = True,
    use_adaptive_routing: bool = True,
    skip_completed: bool = True,
    defer_media: bool = False,
    media_only: bool = False,
    fill_all_columns: bool = False,
) -> dict[str, Any]:
    """
    Execute a single intake row wave-by-wave using `build_timeout_safe_wave_plan(...)`.
    Accepts a dict, list, or single-cell Col-A string parsed via `parse_excel_intake_row`.
    Returns `{status, archetype_id, keyword, wave_count, wave_reports, validation_summary,
    masterpiece_score, fields, field_metadata, state}`.
    """
    runner = _get_stage_runner()
    bundle = runner.load_enterprise_bundle()
    intake = runner.parse_excel_intake_row(row_input)
    archetype_id = intake["content_type"]

    if state is None:
        is_single_col = intake.get("intake_mode") == "single_first_column_excel"
        row_excel_brief = intake["excel_base_brief"] if is_single_col else None
        row_excel_multi: dict[str, Any] | None = None
        if not is_single_col:
            row_excel_multi = {
                "L1-903": intake["site_description"],
                "L1-901": archetype_id,
                "L1-001": intake["keyword"],
                "L1-904": intake["page_topics_and_outcome"],
                "L1-002": intake["location"],
                "source_text": intake["source_text"],
            }
            site_url = (intake.get("initial_inputs") or {}).get("site_base_url")
            if site_url:
                row_excel_multi["L1-007"] = site_url
        state = runner.init_pipeline_state(
            content_type=archetype_id,
            keyword=intake["keyword"],
            location=intake["location"],
            analysis_date=analysis_date,
            initial_inputs=intake.get("initial_inputs") or None,
            topic=intake["topic"],
            desired_outcome=intake["desired_outcome"],
            source_text=intake["source_text"],
            site_description=intake["site_description"],
            excel_base_brief=row_excel_brief,
            excel_row=row_excel_multi,
            webpage_kind=str(intake.get("webpage_kind") or ""),
            fill_all_columns=bool(fill_all_columns),
        )

    state["defer_media"] = bool(defer_media)
    state["media_only"] = bool(media_only)
    state["fill_all_columns"] = bool(fill_all_columns)
    plan = build_timeout_safe_wave_plan(
        archetype_id,
        max_llm_cols_per_wave=max_llm_cols_per_wave,
        bundle=bundle,
        defer_media=defer_media,
        media_only=media_only,
        fill_all_columns=bool(fill_all_columns),
    )
    wave_reports: list[dict[str, Any]] = []
    halted_wave: str | None = None

    for wave in plan:
        res = runner.run_stage(
            int(wave["stage_level"]),
            state,
            content_type=archetype_id,
            dry_run=dry_run,
            executor=executor,
            strict_hard_fail=strict_hard_fail,
            max_workers=max_workers,
            max_repair_attempts=max_repair_attempts,
            use_batching=use_batching,
            batch_size=batch_size,
            use_council_deliberation=use_council_deliberation,
            use_adaptive_routing=use_adaptive_routing,
            field_ids=wave["field_ids"],
            skip_completed=skip_completed,
            fill_all_columns=bool(fill_all_columns),
        )
        rep = dict(res.get("stage_report") or {})
        rep["wave_id"] = wave["wave_id"]
        rep["wave_index"] = wave["wave_index"]
        rep["execution_kind"] = wave["execution_kind"]
        rep["field_ids"] = wave["field_ids"]
        wave_reports.append(rep)
        if strict_hard_fail and int(rep.get("hard_fail_count") or 0) > 0:
            halted_wave = wave["wave_id"]
            break

    summary = state.get("validation_summary") or {}
    overall_status = (
        "HARD_FAIL"
        if int(summary.get("hard_fail_fields") or 0) > 0
        else ("FAIL" if int(summary.get("failed_fields") or 0) > 0 else "PASS")
    )

    result_obj: dict[str, Any] = {
        "orchestrator": "excel_batch_runner.run_row_via_waves",
        "status": overall_status,
        "dry_run": dry_run,
        "archetype_id": archetype_id,
        "content_type": archetype_id,
        "keyword": state.get("keyword", intake["keyword"]),
        "location": state.get("location", intake["location"]),
        "wave_count": len(wave_reports),
        "planned_wave_count": len(plan),
        "halted_wave": halted_wave,
        "wave_reports": wave_reports,
        "validation_summary": summary,
        "fields": state.get("fields", {}),
        "field_metadata": state.get("field_metadata", {}),
        "state": state,
    }
    scorer = runner._get_masterpiece_scorer()
    if scorer is not None:
        result_obj["masterpiece_score"] = scorer.score_pipeline_output(result_obj)
    return result_obj


# ---------------------------------------------------------------------------
# GCS Batch Artifact Uploader (stdlib urllib + GCP metadata token)
# ---------------------------------------------------------------------------
def _safe_gcs_slug(raw: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", (raw or "").strip().lower()).strip("-")
    return slug[:64] or "row"


def default_excel_batch_gcs_prefix(batch_result: dict[str, Any]) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    row_count = int(batch_result.get("row_count") or 0)
    return f"excel-batches/v3-{ts}-rows{row_count}"


def _build_batch_gcs_files(
    batch_result: dict[str, Any],
) -> list[tuple[str, bytes, str]]:
    """Build [(filename, payload_bytes, content_type)] for 63-col .xlsx, .csv, and batch_manifest.json."""
    col_count = int(batch_result.get("column_count") or 63)
    xlsx_b64 = str(batch_result.get("exported_xlsx_base64") or "")
    xlsx_bytes = base64.b64decode(xlsx_b64) if xlsx_b64 else b""
    csv_bytes = str(batch_result.get("exported_csv") or "").encode("utf-8")

    core_files: list[tuple[str, bytes, str]] = [
        (
            f"waterfall_v3_batch_{col_count}col.xlsx",
            xlsx_bytes,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
        (
            f"waterfall_v3_batch_{col_count}col.csv",
            csv_bytes,
            "text/csv; charset=utf-8",
        ),
    ]
    manifest_obj = {
        "batch_runner_version": BATCH_RUNNER_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": batch_result.get("status"),
        "row_count": batch_result.get("row_count", 0),
        "passed_row_count": batch_result.get("passed_row_count", 0),
        "failed_row_count": batch_result.get("failed_row_count", 0),
        "truncated_row_count": batch_result.get("truncated_row_count", 0),
        "active_field_count": batch_result.get("active_field_count", 0),
        "column_count": col_count,
        "columns": batch_result.get("columns", []),
        "compile_deliverables_per_row": bool(
            batch_result.get("compile_deliverables_per_row", False)
        ),
        "resultsSummary": batch_result.get("resultsSummary", []),
        "files": [
            {
                "name": name,
                "bytes": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "content_type": ct,
            }
            for name, payload, ct in core_files
        ],
    }
    manifest_bytes = json.dumps(manifest_obj, ensure_ascii=False, indent=2).encode(
        "utf-8"
    )
    return core_files + [("batch_manifest.json", manifest_bytes, "application/json")]


def _fetch_gcs_access_token(timeout: float = 2.0) -> str:
    """Acquire an OAuth2 access token from `assemble_masterpiece_deliverable` or GCP metadata server."""
    try:
        assembler = _get_deliverable_assembler()
        fetch_fn = getattr(assembler, "_fetch_metadata_token", None)
        if callable(fetch_fn):
            return str(fetch_fn(timeout=timeout))
    except FileNotFoundError:
        pass
    req = urllib.request.Request(
        METADATA_TOKEN_URL, headers={"Metadata-Flavor": "Google"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        data = json.loads(resp.read().decode("utf-8"))
    token = data.get("access_token")
    if not token:
        raise RuntimeError("metadata server returned no access_token")
    return str(token)


def upload_excel_batch_to_gcs(
    batch_result: dict[str, Any],
    bucket_name: str | None = None,
    prefix: str | None = None,
    dry_run: bool | None = None,
) -> dict[str, Any]:
    """
    Upload the exported 63-column `.xlsx`, `.csv`, and `batch_manifest.json` (plus any
    per-row compiled deliverable bundles when `compile_deliverables_per_row=True`) to GCS
    via the JSON API using the GCP metadata-server access token.

    Never raises and never logs/returns tokens: off-GCP or when `GCS_UPLOAD_DRY_RUN=1`,
    returns a clean `dry_run` plan listing every target `gs://` object.
    """
    bucket = (
        bucket_name or os.getenv("GCS_ASSETS_BUCKET") or DEFAULT_GCS_BUCKET
    ).strip()
    pfx = (
        prefix if prefix is not None else default_excel_batch_gcs_prefix(batch_result)
    ).strip("/")
    files = _build_batch_gcs_files(batch_result)
    plan = [
        {
            "name": name,
            "object": f"{pfx}/{name}" if pfx else name,
            "gs_uri": f"gs://{bucket}/{pfx + '/' if pfx else ''}{name}",
            "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "content_type": ct,
        }
        for name, payload, ct in files
    ]

    if dry_run is None:
        dry_run = os.getenv("GCS_UPLOAD_DRY_RUN", "").strip().lower() in (
            "1",
            "true",
            "yes",
        )

    def _upload_compiled_rows(eff_dry_run: bool | None) -> list[dict[str, Any]]:
        compiled_rows = batch_result.get("row_deliverables")
        if not isinstance(compiled_rows, list) or not compiled_rows:
            return []
        try:
            assembler = _get_deliverable_assembler()
            upload_fn = getattr(assembler, "upload_deliverable_bundle_to_gcs", None)
        except Exception:  # noqa: BLE001
            return []
        if not callable(upload_fn):
            return []
        row_uploads: list[dict[str, Any]] = []
        for rd in compiled_rows:
            if not isinstance(rd, dict) or rd.get("status") != "PASS":
                continue
            deliv = rd.get("deliverables") or {}
            compiled_bundle = {
                "masterpiece_page_md": deliv.get("masterpiece_page_md", ""),
                "masterpiece_page_ssr_html": deliv.get("masterpiece_page_ssr_html", ""),
                "media_and_voice_production_pack": deliv.get(
                    "media_and_voice_production_pack", {}
                ),
                "agentic_commerce_and_paid_pack": deliv.get(
                    "agentic_commerce_and_paid_pack", {}
                ),
                "summary": rd.get("summary", {}),
            }
            r_idx = int(rd.get("row_index") or 0)
            r_slug = _safe_gcs_slug(str(rd.get("slug") or rd.get("keyword") or f"row-{r_idx}"))
            r_pfx = f"{pfx}/rows/row-{r_idx:02d}-{r_slug}" if pfx else f"rows/row-{r_idx:02d}-{r_slug}"
            row_uploads.append(
                {
                    "row_index": r_idx,
                    "slug": rd.get("slug", ""),
                    **upload_fn(
                        compiled_bundle,
                        bucket_name=bucket,
                        prefix=r_pfx,
                        dry_run=eff_dry_run,
                    ),
                }
            )
        return row_uploads

    if dry_run:
        out_dry: dict[str, Any] = {
            "status": "dry_run",
            "reason": "GCS_UPLOAD_DRY_RUN requested",
            "bucket": bucket,
            "prefix": pfx,
            "objects": plan,
        }
        row_up = _upload_compiled_rows(eff_dry_run=True)
        if row_up:
            out_dry["row_gcs_uploads"] = row_up
        return out_dry

    try:
        token = _fetch_gcs_access_token()
    except Exception as exc:  # noqa: BLE001
        out_no_gcp: dict[str, Any] = {
            "status": "dry_run",
            "reason": f"GCP metadata server unavailable ({type(exc).__name__}); not running in GCP",
            "bucket": bucket,
            "prefix": pfx,
            "objects": plan,
        }
        row_up = _upload_compiled_rows(eff_dry_run=True)
        if row_up:
            out_no_gcp["row_gcs_uploads"] = row_up
        return out_no_gcp

    results: list[dict[str, Any]] = []
    for (_name, payload, ct), meta in zip(files, plan):
        url = GCS_UPLOAD_URL.format(
            bucket=urllib.parse.quote(bucket, safe=""),
            name=urllib.parse.quote(meta["object"], safe=""),
        )
        req = urllib.request.Request(
            url,
            data=payload,
            method="POST",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": ct,
                "Content-Length": str(len(payload)),
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
                results.append(
                    {**meta, "status": "uploaded", "http_status": resp.status}
                )
        except urllib.error.HTTPError as exc:
            results.append(
                {**meta, "status": "error", "http_status": exc.code, "error": exc.reason}
            )
        except Exception as exc:  # noqa: BLE001
            results.append(
                {**meta, "status": "error", "error": f"{type(exc).__name__}: {exc}"}
            )

    ok = all(r["status"] == "uploaded" for r in results)
    out_live: dict[str, Any] = {
        "status": "uploaded" if ok else "partial_failure",
        "bucket": bucket,
        "prefix": pfx,
        "objects": results,
    }
    row_up = _upload_compiled_rows(eff_dry_run=False)
    if row_up:
        out_live["row_gcs_uploads"] = row_up
    return out_live


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Stdlib-only Multi-Row Excel (.xlsx / .csv) Batch Runner for Enterprise Waterfall v3"
    )
    parser.add_argument("--input-xlsx", default=None, help="Path to input .xlsx workbook.")
    parser.add_argument("--input-csv", default=None, help="Path to input .csv file.")
    parser.add_argument("--output-xlsx", default=None, help="Path to write 63-column (60 active + 3 summary) .xlsx output.")
    parser.add_argument("--output-csv", default=None, help="Path to write 63-column UTF-8-SIG .csv output.")
    parser.add_argument("--output-json", default=None, help="Path to write batch summary JSON.")
    parser.add_argument("--dry-run", action="store_true", help="Execute deterministic dry-run mode.")
    parser.add_argument("--start-stage", type=int, default=1, choices=range(1, 8))
    parser.add_argument("--end-stage", type=int, default=7, choices=range(1, 8))
    parser.add_argument("--max-rows", type=int, default=25)
    parser.add_argument("--date", dest="analysis_date", default=None)
    parser.add_argument(
        "--compile-deliverables",
        action="store_true",
        help="Compile Markdown/SSR HTML/Media/Commerce/Manifest summaries per row.",
    )
    parser.add_argument(
        "--upload-gcs",
        action="store_true",
        help="Upload exported 63-column .xlsx, .csv, and batch_manifest.json to GCS.",
    )
    parser.add_argument("--gcs-bucket", default=None, help="Target GCS bucket name.")
    parser.add_argument("--gcs-prefix", default=None, help="Target GCS object prefix.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    csv_text: str | None = None
    xlsx_base64: str | None = None
    if args.input_xlsx:
        xlsx_base64 = base64.b64encode(Path(args.input_xlsx).read_bytes()).decode("ascii")
    elif args.input_csv:
        csv_text = Path(args.input_csv).read_text(encoding="utf-8-sig")
    else:
        print("ERROR: Provide --input-xlsx or --input-csv.", file=sys.stderr)
        return 2

    result = run_excel_batch(
        csv_text=csv_text,
        xlsx_base64=xlsx_base64,
        dry_run=args.dry_run,
        start_stage=args.start_stage,
        end_stage=args.end_stage,
        max_rows=args.max_rows,
        analysis_date=args.analysis_date,
        compile_deliverables_per_row=args.compile_deliverables,
        upload_gcs=args.upload_gcs,
        gcs_bucket=args.gcs_bucket,
        gcs_prefix=args.gcs_prefix,
    )

    if args.output_xlsx:
        out_x = Path(args.output_xlsx)
        out_x.parent.mkdir(parents=True, exist_ok=True)
        out_x.write_bytes(base64.b64decode(result["exported_xlsx_base64"]))
    if args.output_csv:
        out_c = Path(args.output_csv)
        out_c.parent.mkdir(parents=True, exist_ok=True)
        out_c.write_text(result["exported_csv"], encoding="utf-8")
    if args.output_json:
        out_j = Path(args.output_json)
        out_j.parent.mkdir(parents=True, exist_ok=True)
        out_j.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    print(
        f"[Excel Batch Runner] status={result['status']} | rows={result['row_count']} "
        f"(pass={result['passed_row_count']}, fail={result['failed_row_count']}) | "
        f"cols={result['column_count']} ({result['active_field_count']} active + 3 summary)"
    )
    for item in result["resultsSummary"]:
        print(
            f"  Row {item['row_index']}: mode={item['intake_mode']} | type={item['content_type']} | "
            f"keyword='{item['keyword']}' | status={item['status']} | "
            f"score={item['masterpiece_score']} ({item['masterpiece_tier']}) | {item['elapsed_ms']}ms"
        )
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
