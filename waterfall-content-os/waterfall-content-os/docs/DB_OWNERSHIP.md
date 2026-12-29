# DB Ownership by Service

## api
Read/write:
- field_library
- validation_rules_registry
- model_registry
- provider_registry
- content_type_templates
- experiments
- experiment_variants
- jobs
- runtime_context (Level-1 seeding)

## engine
Read:
- field_library
- validation_rules_registry
- model_registry
- content_type_templates
- runtime_context
Write:
- field_values
- runtime_context
- jobs
- job_events
- media_generation_jobs (if async media step is part of field execution)

## media-worker
Read:
- media_generation_jobs
- field_values
- media_image_profiles
- media_video_profiles
Write:
- media_generation_jobs
- field_values
- runtime_context (if a generated media URL should become a field dependency)

## admin-ui
No direct DB ownership. Goes through API.
