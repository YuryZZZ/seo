# Field Automations

This repository is built around **field automations**.

A field automation is one executable unit with:
- dependencies (`depends_on`)
- instructions (`si_*`)
- dynamic prompt (`dp_template`)
- model/provider settings (`provider_id`, `model_id`, `temperature`, `max_tokens`)
- validations (`validation_rule_ids`, `hard_fail_rule_ids`)
- output contract (`output_type`)

## Categories

### Level 1 — Inputs
Manual or API-provided values.
Examples:
- keyword
- location
- service_data_json
- persona_bio
- audience_profile

### Level 2 — Derived research/strategy
Generated from Level 1 context.
Examples:
- search_intent
- semantic_entities
- serp_snapshot
- competitor_gaps
- audience_pain_points

### Level 3 — Planning
Structural and strategic plans.
Examples:
- content_outline
- bluf_strategy
- faq_strategy
- cta_strategy
- media_plan

### Level 4 — Main generation
Primary content outputs.
Examples:
- seo_title
- meta_description
- bluf_section
- body_content
- faq_content
- cta_content

### Level 5 — Packaging and audit
Enhancement, schema, links, prompts, audits.
Examples:
- schema_markup
- image_prompts
- internal_links_applied
- quality_audit

## Full automation requirement
To reach the fully mature system, every field/group should eventually have:
- system objective
- must-do list
- must-not-do list
- decision rules
- model/provider choice
- modality
- temperature
- max tokens
- retry policy
- validation rules
- output type

## Current repo status
This starter repo includes the framework for **all field automations** and seeds a small subset.
Use the JSON importer to load the larger waterfall field library.
