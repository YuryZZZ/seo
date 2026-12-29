#!/usr/bin/env python3
"""Root-level CLI delegate to waterfall-content-os/waterfall-content-os/scripts/patch_and_validate_waterfall_v4_8_17_spec.py."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

TARGET = (
    Path(__file__).resolve().parents[1]
    / "waterfall-content-os"
    / "waterfall-content-os"
    / "scripts"
    / "patch_and_validate_waterfall_v4_8_17_spec.py"
)
spec = importlib.util.spec_from_file_location("patch_and_validate_waterfall_v4_8_17_spec", str(TARGET))
assert spec is not None and spec.loader is not None
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)

apply_v4_8_17_patches = mod.apply_v4_8_17_patches
validate_v4_8_17_spec = mod.validate_v4_8_17_spec
sync_stage_contracts_v4_8_17 = mod.sync_stage_contracts_v4_8_17
main = mod.main

if __name__ == "__main__":
    raise SystemExit(main())
