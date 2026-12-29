# Experiment Workflow

1. User selects a base field.
2. UI creates an `experiments` row.
3. UI creates one or more `experiment_variants` rows with overrides.
4. API enqueues experiment runs.
5. Experiment runner executes the same input dataset for each variant.
6. Outputs are scored and stored in `experiment_runs`.
7. UI compares latency, cost, validation pass rate, and judge score.
8. Winning variant may be promoted into the active field_library row.
