# TASK-139: Harden Search Silo log analysis against numeric overflow and non-finite JSON values

- **Status**: DONE
- **Phase**: VALIDATED (Committed locally on `master`)
- **Priority**: HIGH
- **Created**: 2026-12-30T10:05:00Z
- **Completed**: 2026-12-30T11:12:00Z
- **Skill**: orchestrator-loop

## Goal
Prevent `search-silo/search_silo/log_analysis.py` from raising `OverflowError` when parsing JSON log lines containing non-finite numeric values (e.g. `NaN`, `Infinity`, `-Infinity` via Python's permissive `json.loads`) or arbitrarily large integers/timestamps. `_to_int` must treat non-finite or overflow values as invalid/default, `_parse_time` must guard `float(value)` conversion, and `parse_line()` / `analyse()` must classify such lines as `None` / `unparsed` instead of crashing while preserving valid numeric statuses, byte counts, and timestamps.

## Gap found (probes 2026-12-30T02:40Z–10:05Z)
- `_to_int(value: Any, default: int | None = 0)` (lines 44–48) catches only `(TypeError, ValueError)`; `int(float('inf'))` raises `OverflowError: cannot convert float infinity to integer`.
- `_parse_time(value: Any)` (lines 51–61): `ts = float(value)` (line 55) executes **outside** the `try` block (lines 58–61); `_parse_time(10**400)` raises `OverflowError: int too large to convert to float`.
- Direct `parse_line(json.dumps({"path": "/", "status": float("inf")}))` → `OverflowError` (Python's `json.loads` accepts `Infinity`/`NaN` by default).
- Expected post-fix behavior: `_to_int(float('inf'), None) is None`, `_to_int(float('nan'), 0) == 0`, `_to_int(10**400, None) is None`, `_parse_time(10**400) is None`, `_parse_time(float('nan')) is None`, malformed JSON lines return `None` and are counted as `unparsed` by `analyse()`; valid lines with finite status/bytes/epoch timestamps parse unchanged.

## Steps
1. `search-silo/search_silo/log_analysis.py`:
   - `_to_int`: reject `bool` and non-finite floats (e.g. `isinstance(value, bool)` → default; if `isinstance(value, float)` and not `math.isfinite(value)` → default), and catch `(TypeError, ValueError, OverflowError)` around `int(value)`.
   - `_parse_time`: move `ts = float(value)` inside the `try` block catching `(OverflowError, OSError, ValueError)`; optionally reject non-finite floats (`math.isfinite`) before `datetime.fromtimestamp`.
2. Add `search-silo/tests/test_log_analysis_numeric_nonfinite.py` with regression tests:
   - `_to_int(float('inf'), None)` and `_to_int(float('-inf'), None)` return `None`; `_to_int(float('nan'), 0)` returns `0`; `_to_int(10**400, None)` returns `None`; `_to_int("200", None)` returns `200`; `_to_int(True, None)` returns `None` (or documented bool handling).
   - `_parse_time(10**400)`, `_parse_time(float('nan'))`, `_parse_time(float('inf'))`, `_parse_time(float('-inf'))` return `None`; valid epoch seconds/milliseconds and ISO/CLF strings still parse.
   - `parse_line('{"path":"/","status":Infinity}')`, `parse_line('{"path":"/","status":NaN}')`, `parse_line('{"path":"/","status":200,"bytes":Infinity}')`, `parse_line('{"path":"/","status":200,"time":' + '9'*400 + '}')` return without raising (invalid status/bytes lines return `None` or clamp safely; valid time with huge invalid value still records with `time=None` or returns `None` — document chosen semantics).
   - `analyse([...])` containing these lines does not crash and counts unparseable lines as `unparsed`.

## Non-goals
- No changes to valid log parsing semantics, bot classification, log file ingestion, HTTP/endpoint auth, waterfall runtime, contracts, OAuth/vault, studio UI, API routes, billing, deploy, or paid probes.

## Verification
- Pre/post probes via `python -` with `$env:PYTHONPATH='search-silo'`.
- New tests: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_log_analysis_numeric_nonfinite.py" -v`
- Targeted regressions: `Push-Location search-silo/tests; $env:PYTHONPATH='..'; python -m unittest test_log_analysis test_log_analysis_malformed_request_target test_log_analysis_numeric_nonfinite -v`
- Full Search Silo suite: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`
- Full waterfall gate, contracts, and spec validators.
- Read-only billing / Cloud Run re-check (`gcloud`).

## Done Criteria
- [ ] `_to_int` and `_parse_time` tolerate non-finite floats, `bool`, and overflow integers without raising.
- [ ] `parse_line()`/`analyse()` handle JSON lines with `Infinity`/`NaN`/huge integers as invalid/unparsed without crashing.
- [ ] Valid numeric statuses, byte counts, and timestamps parse unchanged.
- [ ] New, targeted, full Search Silo, waterfall, contract, and spec checks pass.
- [ ] Docs (`CURRENT_STATUS.md`, task file) updated with evidence and deployment blocker.
- [ ] Live deployment / live revision verified or exact billing blocker recorded.
