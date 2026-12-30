# TASK-220 — Root `src/` Non-API Malformed-URL Hardening Wave 3 (Final 6 Modules)

- **Wave**: 17 (`neon-2`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `src/automation/field_automators/field_004_automator.py`
  - `src/automators/section_d/canonical_url_automator.py`
  - `src/automators/section_d/canonicalization_automator.py`
  - `src/automators/section_d/robots_txt_automator.py`
  - `src/leonardo/utils.py`
  - `src/validation_leonardo.py`
  - `tests/test_src_core_malformed_url_hardening_wave3.py`

## Summary
- Hardened the final 6 non-API `src/` modules (`field_004_automator`, `canonical_url_automator`, `canonicalization_automator`, `robots_txt_automator`, `leonardo/utils`, `validation_leonardo`) against malformed IPv6, out-of-range/non-numeric ports, control chars (`<32`/`127`), blank inputs, and non-strings.
- Added 85 new tests + AST structural guard in `tests/test_src_core_malformed_url_hardening_wave3.py` confirming `0` unguarded `urlparse`/`urlsplit` calls across all 6 Wave 3 modules.

## Verification Evidence
- `python -m pytest tests/test_src_core_malformed_url_hardening_wave3.py tests/test_field_automators_001_005.py tests/test_automators.py tests/test_robots_txt.py tests/test_leonardo_models.py -q`
  - Exit `0`: **`144 passed in 3.09s`** (`0 failed`, `0 skipped`, `0 warnings`).
