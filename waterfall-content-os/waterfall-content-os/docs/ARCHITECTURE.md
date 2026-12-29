# Architecture

## Control plane
Managed primarily by `apps/admin-ui` and `apps/api`.

Tables:
- provider_registry
- model_registry
- validation_rules_registry
- field_library
- content_type_templates
- media_image_profiles
- media_video_profiles

## Runtime plane
Managed primarily by `apps/engine` and `apps/media-worker`.

Tables:
- jobs
- field_values
- runtime_context
- media_generation_jobs
- job_events
- experiments
- experiment_variants
- experiment_runs

## Execution model
1. Job is created through API.
2. API seeds Level-1 runtime context.
3. Engine loads active field library.
4. Compiler topologically sorts nodes.
5. Engine executes nodes when dependencies exist in runtime context.
6. Each output is validated and persisted.
7. Media nodes may produce prompts or async generation jobs.
8. Media worker resolves async jobs and updates outputs.
9. Experiment runner consumes queued `experiment_runs`, writes scorecards, and closes experiment status when the queue drains.
