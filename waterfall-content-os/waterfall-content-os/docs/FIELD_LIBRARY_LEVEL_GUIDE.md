# Field Library Level Guide

## Level meanings

- `L1`: operator-provided inputs and source facts
- `L2`: strategy normalization and research synthesis
- `L3`: planning, orchestration, and publish controls
- `L4`: page outputs, metadata, schema, and reusable content modules
- `L5`: media, social, ads, and distribution assets
- `L6`: QA, handoff, release, and deployment controls
- `L7`: expansion, experiments, localization, and reporting packs

## Current counts

- `Level 1`: 16 fields
- `Level 2`: 28 fields
- `Level 3`: 28 fields
- `Level 4`: 56 fields
- `Level 5`: 32 fields
- `Level 6`: 20 fields
- `Level 7`: 12 fields

## Grouped execution packs

- `strategy_support_pack`: competitor_gaps, audience_pain_points, local_proof_points, faq_candidates, offer_differentiators, urgency_triggers, trust_signal_inventory, local_serp_features, compliance_topics, voice_guardrails, repurposing_opportunities
- `meta_pack`: meta_title, meta_description, slug, breadcrumb_label
- `social_meta_pack`: og_title, og_description, x_title, x_description
- `cta_pack`: call_to_action, primary_cta_label, secondary_cta_label, emergency_callout_banner
- `distribution_copy_pack`: email_subject_lines, email_preview_lines, ad_headline_options, ad_description_options
- `audit_release_pack`: quality_report, publish_manifest, seo_risk_report
- `planning_core_pack`: schema_blueprint, conversion_brief, heading_plan, section_word_budgets
- `planning_support_pack`: internal_link_plan, trust_module_plan, media_plan, proof_plan, comparison_plan, service_process_plan, pricing_plan, local_angle_plan, audience_segment_plan, voice_application_plan, review_quote_plan, service_area_plan
- `publish_primary_sections_pack`: hero_intro, problem_summary_section, service_process_section, trust_proof_section, pricing_section, emergency_section, service_area_section, why_choose_us_section, objections_section, sidebar_summary
- `publish_secondary_sections_pack`: review_quote_block, faq_intro, closing_section, usp_strip, benefits_grid, service_checklist, comparison_table_markdown, local_case_study, booking_steps, guarantee_block, compliance_block, technical_detail_block, customer_fit_section, not_a_fit_section, time_to_complete_section, aftercare_section, availability_block, phone_script_snippet, email_capture_offer, map_embed_note, appointment_expectations, financing_options_block, maintenance_plan_block, brand_story_block, author_bio_block, disclaimer_block
- `hero_headline_pack`: hero_subheadline, hero_headline
- `media_prompt_pack`: hero_image_prompts, supporting_image_prompts, video_prompts
- `distribution_support_pack`: gmb_post_copy, review_request_copy, quote_card_copy, remarketing_copy, referral_program_copy, lead_magnet_copy, comparison_ad_copy, seasonal_campaign_copy
- `asset_brief_pack`: faq_social_cards, carousel_slide_copy, infographic_brief, webinar_outline
- `audit_validation_pack`: factual_risk_report, link_gap_report, schema_validation_report, brand_voice_report, conversion_readiness_report, local_relevance_report, accessibility_report
- `audit_delivery_pack`: cms_field_map, internal_link_bundle, asset_production_queue, approval_matrix
- `expansion_strategy_pack`: service_variant_pack, neighborhood_variant_pack, city_variant_pack, landing_page_cluster_plan, blog_support_plan, faq_support_plan, review_generation_plan, seasonal_refresh_plan, sales_enablement_pack

Use `pnpm db:import-full-field-library` then `pnpm db:validate-field-library` to load and verify the generated contract.
