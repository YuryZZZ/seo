# waterfall-contracts

Column contracts for the content pipeline: each column names the exact upstream
fields it reads and has a strict output schema. Project independent.

- `CONTRACT_FORMAT.md`  the rules
- `contracts/L*.json`   one file per stage
- `spec/BRIEF_FIELDS.md` research-brief fields contracts may read
- `scripts/validate_contracts.py`  checks contracts against the spec
- `harness/`            builds each prompt from only the fields read, validates output
- `cases/`              test cases (files marked SYNTHETIC are for plumbing only)

Run from this folder:

    python scripts/validate_contracts.py --spec ../full_enterprise_waterfall_v4_7_audit_patched.json --contracts contracts --brief spec/BRIEF_FIELDS.md
    python scripts/apply_contracts_to_spec.py ../full_enterprise_waterfall_v4_7_audit_patched.json contracts ../full_enterprise_waterfall_v4_7_contracts.json
    python -m unittest discover -s tests
