# Handoff to Antigravity: column contracts (2026-12-27)

Read this after `docs/tasks/CLAUDE_AUDIT_v4_1.md`. It supersedes the "port the patched spec" section there.

## What changed

Every one of the 60 columns now has a contract: the exact upstream fields it reads, a strict
output schema, and a defined `INSUFFICIENT_INPUT` result when a required input is missing.
No column receives a whole upstream output any more.

| File | What it is |
|---|---|
| `full_enterprise_waterfall_v4_7_contracts.json` | the v4.7 patched spec with all 60 contracts merged in |
| `waterfall-contracts/CONTRACT_FORMAT.md` | the 11 rules |
| `waterfall-contracts/contracts/L1.json` ... `L7.json` | the contracts (source of truth) |
| `waterfall-contracts/scripts/validate_contracts.py` | contract validator |
| `waterfall-contracts/scripts/apply_contracts_to_spec.py` | merges contracts into a spec copy |
| `waterfall-contracts/harness/` | prompt builder, schema validator, leak check, judge, evaluator, rhythm score |
| `waterfall-contracts/docs/SPEC_CHANGES_NEEDED.md` | open decisions for Yury |

## Your tasks, in order

1. Do not regenerate the spec from `export_full_v3_spec_json.py` until it is ported: the exporter
   would overwrite the contracts. Port the contract shape into the exporter and
   `build_enterprise_waterfall_v2.py` so that a fresh export passes BOTH:
   - `python scripts/claude_validate_waterfall_spec.py <export.json>`  (27 checks)
   - `python waterfall-contracts/scripts/validate_contracts.py --spec <export.json> --contracts waterfall-contracts/contracts --brief waterfall-contracts/spec/BRIEF_FIELDS.md`  (60 columns)
2. Runtime: build each prompt from the column's `input_contract.reads` only (see
   `waterfall-contracts/harness/prompt.py` for the reference behaviour), validate every output
   against `output_contract.json_schema`, and stop a column without calling a model when a
   required read is missing or its upstream column returned `INSUFFICIENT_INPUT`.
3. Runtime gates that must be code, not prompt text:
   - L6-502 never sets a ready or published status; only a person fills `human_review`.
   - L4-909 is computed by `waterfall-contracts/harness/rhythm.py`, not by a model.
   - L1-000 copies `first_party_evidence`, the brief path, checksum and `site_url` in code.
4. Do not apply anything in `SPEC_CHANGES_NEEDED.md` until Yury has decided each row.
5. Do not deploy the ported runtime until Yury has reviewed it.
6. Append a section "Antigravity result" to this file: what you ported, the two validator
   outputs on your fresh export, and anything you could not do.

## Known limits

- All checks so far are structural. No real model run and no real research brief has been used.
- Three independent reviews (`waterfall-contracts/docs/REVIEW_*.md`) list open design defects;
  `FIXES_L1_L2.md` and `FIXES_L5.md` record what was fixed.
