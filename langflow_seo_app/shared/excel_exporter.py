"""Pure-stdlib 63-column OOXML .xlsx and .csv exporter/reader (60 active + 3 summary columns)."""
from __future__ import annotations

import csv
import io
import json
import zipfile
from typing import Any
from xml.sax.saxutils import escape as xml_esc
import xml.etree.ElementTree as ET

from .column_registry import ACTIVE_FIELD_ORDER


def _col_letter(idx_0: int) -> str:
    n = idx_0 + 1
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _cell_text(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val
    return json.dumps(val, ensure_ascii=False)


def build_63col_row(fields: dict[str, Any], *, html_audit_score: float | int, publish_status: str, pipeline_status: str) -> tuple[list[str], list[str]]:
    """Return (headers_63, row_63) for the 60 active columns plus 3 summary columns."""
    headers = list(ACTIVE_FIELD_ORDER) + ["html_audit_score", "publish_status", "pipeline_status"]
    values = [_cell_text(fields.get(fid)) for fid in ACTIVE_FIELD_ORDER] + [
        str(html_audit_score),
        str(publish_status),
        str(pipeline_status),
    ]
    return headers, values


def export_csv_bytes(headers: list[str], rows: list[list[str]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    for r in rows:
        w.writerow(r)
    return buf.getvalue().encode("utf-8-sig")


def export_xlsx_bytes(headers: list[str], rows: list[list[str]]) -> bytes:
    """Write a minimal valid OOXML .xlsx workbook using stdlib zipfile only."""
    all_rows = [headers] + rows
    sheet_rows_xml: list[str] = []
    for r_idx, row in enumerate(all_rows, start=1):
        cells: list[str] = []
        for c_idx, raw in enumerate(row):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            # Excel cell character limit hygiene only for XML safety (strip invalid control chars)
            safe = "".join(ch for ch in str(raw) if ch in ("\t", "\n", "\r") or ord(ch) >= 32)
            cells.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{xml_esc(safe)}</t></is></c>')
        sheet_rows_xml.append(f'<row r="{r_idx}">{"".join(cells)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData></worksheet>'
    )
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="SEO_63col" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types.encode("utf-8"))
        zf.writestr("_rels/.rels", root_rels.encode("utf-8"))
        zf.writestr("xl/workbook.xml", wb_xml.encode("utf-8"))
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels.encode("utf-8"))
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml.encode("utf-8"))
    return out.getvalue()


def read_xlsx_rows(xlsx_bytes: bytes) -> list[list[str]]:
    """Read inlineStr worksheet rows from an OOXML .xlsx byte payload (stdlib only)."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
        data = zf.read("xl/worksheets/sheet1.xml")
    root = ET.fromstring(data)
    rows: list[list[str]] = []
    for row_el in root.findall(".//m:sheetData/m:row", ns):
        vals: list[str] = []
        for c_el in row_el.findall("m:c", ns):
            t_el = c_el.find("m:is/m:t", ns)
            vals.append(t_el.text if (t_el is not None and t_el.text is not None) else "")
        rows.append(vals)
    return rows
