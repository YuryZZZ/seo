# Service Boundaries

## admin-ui
Owns presentation only.
- Reads config and runtime state through API.
- Does not write to the database directly.
- Launches jobs, experiments, and edits fields through API.

## api
Owns CRUD, orchestration entry points, and governance.
- Validates writes.
- Creates jobs.
- Seeds Level-1 runtime context.
- Exposes graph view and experiment endpoints.
- Should eventually own temporal versioning for field_library.

## engine
Owns workflow execution.
- Reads field_library and runtime_context.
- Builds execution order from depends_on.
- Calls model providers.
- Runs validation.
- Persists outputs.
- Emits job_events.

## media-worker
Owns async media execution and polling.
- Processes media_asset_values or media_generation_jobs.
- Polls video jobs.
- Finalizes URLs and metadata.

## experiment-runner
Owns experiment execution and starter scorecards.
- Claims queued `experiment_runs`.
- Produces comparable output payloads and validation summaries.
- Updates aggregate experiment variant metrics.
- Finalizes experiment status when no queued runs remain.

## packages/db
Owns schema.sql, seeds.sql, DB helpers, and initialization scripts.

## packages/validators
Owns field-level validation logic.

## packages/field-compiler
Owns config normalization and topological sort.
