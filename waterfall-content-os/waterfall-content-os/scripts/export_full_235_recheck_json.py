#!/usr/bin/env python3
"""
Backward-compatibility wrapper delegating to `export_full_v3_spec_json.py`.

Enterprise Waterfall v3.0 retired the 176 duplicate legacy v1 columns and consolidated
the pipeline into a clean 60-column spec (`full_v3_clean_60col_production_spec.json`).
This script preserves `build_full_recheck_bundle()` and `excel_col_letter()` for any
legacy callers while emitting the v3.0 clean spec.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
EDIR = ROOT / "data" / "imports" / "enterprise_v2"
sys.path.insert(0, str(SCRIPT_DIR))

import export_full_v3_spec_json as v3_exporter  # noqa: E402

excel_col_letter = v3_exporter.excel_col_letter


def build_full_recheck_bundle() -> dict[str, Any]:
    return v3_exporter.build_full_v3_spec()


def main() -> int:
    return v3_exporter.main()


if __name__ == "__main__":
    raise SystemExit(main())
