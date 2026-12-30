# waterfall-contracts

Column contracts for the content pipeline: each column names the exact upstream
fields it reads and has a strict output schema. Project independent.

- `CONTRACT_FORMAT.md`  the rules
- `contracts/L*.json`   one file per stage
- `spec/BRIEF_FIELDS.md` research-brief fields contracts may read
- `scripts/validate_contracts.py`  checks contracts against the spec
- `scripts/contract_report.py`     coverage, data-flow, and lint warning report (with `--fail-on` CI gate)
- `harness/`            builds each prompt from only the fields read, validates output
- `cases/`              test cases (files marked SYNTHETIC are for plumbing only)

## Commands (run from `waterfall-contracts/`)

Validate all 60 column contracts against the production spec:

    python scripts/validate_contracts.py --spec ../waterfall-content-os/waterfall-content-os/data/imports/enterprise_v2/full_v3_clean_60col_production_spec.json --contracts contracts --brief spec/BRIEF_FIELDS.md

Generate the contract coverage and lint warning report (`--spec` auto-discovers the repo spec when omitted; `--fail-on` exits `1` if any listed warning code has count > 0):

    python scripts/contract_report.py --contracts contracts --fail-on W2,W6 --json
    python scripts/contract_report.py --spec ../waterfall-content-os/waterfall-content-os/data/imports/enterprise_v2/full_v3_clean_60col_production_spec.json --contracts contracts --brief spec/BRIEF_FIELDS.md --fail-on W2,W6 --json

Run the offline 60-column echo harness (zero LLM / API calls; validates prompt plumbing and schemas across L1–L7):

    python -m harness.evaluate --contracts contracts --cases cases/sample_synthetic_case.json --echo

Apply contracts to a spec and run the full unit test suite:

    python scripts/apply_contracts_to_spec.py ../full_enterprise_waterfall_v4_8_audit_clean.json contracts ../full_enterprise_waterfall_v4_8_contracts.json
    python -m unittest discover -s tests
