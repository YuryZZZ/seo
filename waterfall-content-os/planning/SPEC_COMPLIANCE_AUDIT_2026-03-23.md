# Spec Compliance Audit

Date: 2026-03-23

Source spec:
- `C:\Users\yuryz\Downloads\README.md`

Current status:
- compliant for the core v1 contract described in the spec

Validated areas:
- field-based waterfall engine with `192` generated fields
- durable LangGraph execution
- PostgreSQL-first control plane and runtime separation
- grouped field execution packs with shared system instructions and structured outputs
- spreadsheet-style AG Grid field control plane
- dependency graph with:
  - field-to-field edges
  - field-to-model edges
  - field-to-validation edges
  - waterfall level grouping
- model registry UI
- validation registry UI
- job monitor UI
- experiment lab UI with:
  - experiment creation
  - field or execution-group target selection
  - variant creation
  - dataset launch
  - variant comparison
  - winner promotion
- media profiles UI
- compile / manifest view
- reusable validation engine
- full library integrity checks
- route tests
- generated-library tests
- CI smoke validation

Important implementation notes:
- media-related fields were upgraded from generic prompt shells to production-grade contracts with:
  - explicit creative objectives
  - constraints
  - style/detail requirements
  - exclusion / negative prompt logic
  - stronger model assignment for media planning and prompt packs
- field update normalization now converts list/json/number/boolean edits before versioned persistence
- smoke runner now retries transient DB bootstrap failures to avoid false negatives
- experiments now support richer variant controls:
  - `max_tokens`
  - `validation_rule_ids`
  - `hard_fail_rule_ids`
  - execution-group targets via leader-field resolution

Latest validation:
- `pnpm build`: pass
- `pnpm test`: pass (`19` tests)
- `pnpm smoke:ci`: pass

Primary files enforcing this compliance state:
- `C:\Users\yuryz\Documents\GitHub\Portals\seo\readme\waterfall-content-os\waterfall-content-os\apps\api\src\routes\fields.ts`
- `C:\Users\yuryz\Documents\GitHub\Portals\seo\readme\waterfall-content-os\waterfall-content-os\apps\admin-ui\src\screens\FieldLibrary.tsx`
- `C:\Users\yuryz\Documents\GitHub\Portals\seo\readme\waterfall-content-os\waterfall-content-os\apps\admin-ui\src\screens\DependencyGraph.tsx`
- `C:\Users\yuryz\Documents\GitHub\Portals\seo\readme\waterfall-content-os\waterfall-content-os\apps\admin-ui\src\screens\Experiments.tsx`
- `C:\Users\yuryz\Documents\GitHub\Portals\seo\readme\waterfall-content-os\waterfall-content-os\infra\scripts\smoke_ci.mjs`
- `C:\Users\yuryz\Documents\GitHub\Portals\seo\readme\waterfall-content-os\waterfall-content-os\scripts\generate_local_service_library.py`
- `C:\Users\yuryz\Documents\GitHub\Portals\seo\readme\waterfall-content-os\waterfall-content-os\data\imports\complete_waterfall_field_library.json`

Residual non-blocking note:
- admin UI bundle remains large because AG Grid and React Flow are both shipped in the control plane. The build is clean and chunked, but bundle size is still operationally heavy rather than minimal.
