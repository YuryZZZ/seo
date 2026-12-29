# Column contract format (v1.0)

Goal: every column produces a fully structured output, and every column
receives only the upstream fields it needs. Nothing here may name a site,
brand, industry, country or product: the framework is project independent.
All such knowledge arrives as data through `reads`.

## File layout

One file per stage: `contracts/L1.json`, `contracts/L2.json`, ...

```json
{
  "stage": "L2",
  "contract_version": "1.0",
  "columns": [ <column contract>, ... ]
}
```

Columns appear in the same stage order as the production spec
(`full_enterprise_waterfall_v4_8_audit_clean.json` at the repository root),
and every column of that stage must be present. Do not add or remove columns.

## Hybrid production prompt layers (owner decision, 2026-12-29)

This contract layer is the **input/output gating layer**, not the live prompt
text. The production runtime keeps two deliberately distinct layers:

- **Runtime prompts** come from
  `waterfall-content-os/waterfall-content-os/data/imports/enterprise_v2/field_library_v2.json`
  (rich field-library `system_instruction` / `dynamic_prompt`) plus the
  Langfuse `.evolved` prompt read path when a prompt is production-labelled.
- **Contracts** come from the production spec
  (`full_v3_clean_60col_production_spec.json` /
  `full_enterprise_waterfall_v4_8_audit_clean.json`), which carries the
  `input_contract` and `output_contract` for all 60 active columns. Required
  external `research_brief` / `user_input` reads gate live columns before a
  model call.

All 60 active prompts differ between the two layers; that split is intentional.
Do not equalize the prompt layers or perform the deferred strict
contract-shaped prompt/output migration without a new owner decision.
Five-agent prompt approval is advisory, not a generation gate.

## Column contract

```json
{
  "field_id": "L2-101",
  "field_name": "search_intent",
  "purpose": "One sentence: what this column decides or produces.",
  "reads": [
    {"ref": "L1-001.value", "required": true,  "why": "the keyword to classify"},
    {"ref": "L1-905.inferred_subject_vertical", "required": false, "why": "..."}
  ],
  "output_schema": {
    "type": "object",
    "additionalProperties": false,
    "required": ["status", "missing", "..."],
    "properties": {
      "status":  {"type": "string", "enum": ["OK", "INSUFFICIENT_INPUT"]},
      "missing": {"type": "array", "items": {"type": "string"}},
      "...": {}
    }
  },
  "on_missing_input": "What to return when a required read is absent or empty.",
  "system_instruction": {
    "role": "One sentence role, no industry or brand.",
    "rules": ["short imperative rule", "..."],
    "output_rule": "Return one JSON object matching output_schema and nothing else."
  },
  "dynamic_prompt": "Keyword: {{L1-001.value}}\nVertical: {{L1-905.inferred_subject_vertical}}"
}
```

## Hard rules

The validator mechanically enforces rules 1–7 and 9–11. Rule 8 is a semantic
review obligation: no automated check can prove that a prompt asks for no fact
outside its reads. The production runtime also enforces required external
research/user-input reads before a model call; see
`docs/tasks/CLAUDE_CONTRACTS_HANDOFF.md` for the hybrid-runtime decision.

1. `reads[].ref` is `<root>.<field>` with exactly one dot-separated field
   after the root (nested paths such as `L1-905.a.b` are allowed, but a bare
   root such as `L1-905` is forbidden). Roots allowed:
   - a `field_id` listed in that column's `depends_on` in the spec,
   - `research_brief` (the search-silo brief; use only the field paths in `spec/BRIEF_FIELDS.md`),
   - `user_input` (only for column `L1-000`).
2. Every referenced upstream field must exist in the upstream column's
   `output_schema.properties` (or nested properties).
3. A column of `output_type: string|markdown|text` in the spec gets the
   output shape `{status, missing, value}` where `value` is the string.
   Downstream columns read it as `<field_id>.value`.
4. A column of `output_type: json` keeps every key listed in the spec's
   `json_schema.required` (same names) and may add keys. Generic keys
   `summary` and `items` may be kept, but `items` must define
   `items.items.properties` with named fields, `required`, and
   `additionalProperties: false`.
5. Every object schema, at every depth, sets `additionalProperties: false`
   and lists `required`.
6. Every `output_schema` requires `status` and `missing` exactly as shown.
   When a required read is absent or empty the column returns
   `status: "INSUFFICIENT_INPUT"`, lists the missing refs in `missing`, and
   fills other required fields with empty values of the right type. It never
   invents data.
7. The set of `{{...}}` tokens in `dynamic_prompt` equals the set of
   `reads[].ref` exactly. No other tokens. `system_instruction` contains no
   `{{...}}` tokens at all.
8. No fact may be asked for that is not derivable from `reads`. Numbers,
   competitor names, rankings, volumes and questions come only from
   `research_brief` fields. Claims about the business come only from
   `L1-000` fields (via the columns that pass them on).
9. Read as few fields as the task needs. Each `reads` entry needs a `why`.
10. No model names, vendor names, site names, brand names, industries,
    countries or cities anywhere in a contract.
11. `research_brief.missing_data` is always read with `required: false`: an
    empty list means the brief is complete, and must not block the column.
    The column inspects its content to decide whether a needed input is absent.
