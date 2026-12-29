# Field Library Full Map

Expanded local-service field library now includes **192 fields** across 7 levels and 5 templates.

## Level 1

| Field ID | Field Name | Section | Output | Execution Group | Dependencies |
|---|---|---|---|---|---|
| `L1-001` | `keyword` | `Core` | `string` | `-` | - |
| `L1-002` | `location` | `GEO` | `string` | `-` | - |
| `L1-003` | `service_data_json` | `Inputs` | `json` | `-` | - |
| `L1-004` | `persona_profile` | `Inputs` | `string` | `-` | - |
| `L1-005` | `audience_profile` | `Inputs` | `string` | `-` | - |
| `L1-006` | `brand_voice` | `Inputs` | `string` | `-` | - |
| `L1-007` | `site_base_url` | `Inputs` | `string` | `-` | - |
| `L1-008` | `primary_offer` | `Inputs` | `string` | `-` | - |
| `L1-009` | `service_category` | `Inputs` | `string` | `-` | - |
| `L1-010` | `price_positioning` | `Inputs` | `string` | `-` | - |
| `L1-011` | `service_radius` | `Inputs` | `string` | `-` | - |
| `L1-012` | `compliance_requirements` | `Inputs` | `markdown` | `-` | - |
| `L1-013` | `review_highlights` | `Inputs` | `markdown` | `-` | - |
| `L1-014` | `seasonality_notes` | `Inputs` | `markdown` | `-` | - |
| `L1-015` | `offer_constraints` | `Inputs` | `markdown` | `-` | - |
| `L1-016` | `competitor_examples` | `Inputs` | `markdown` | `-` | - |

## Level 2

| Field ID | Field Name | Section | Output | Execution Group | Dependencies |
|---|---|---|---|---|---|
| `L2-101` | `search_intent` | `Strategy` | `json` | `-` | L1-001, L1-002 |
| `L2-102` | `service_entity_summary` | `Strategy` | `json` | `-` | L1-003, L1-008, L1-009 |
| `L2-103` | `competitor_gaps` | `Strategy` | `list` | `strategy_support_pack` | L1-001, L1-002, L1-016 |
| `L2-104` | `audience_pain_points` | `Strategy` | `list` | `strategy_support_pack` | L1-005, L1-003 |
| `L2-105` | `local_proof_points` | `Strategy` | `list` | `strategy_support_pack` | L1-002, L1-013, L1-003 |
| `L2-106` | `faq_candidates` | `Strategy` | `list` | `strategy_support_pack` | L1-001, L1-005, L1-003 |
| `L2-107` | `internal_link_targets` | `Strategy` | `list` | `-` | L1-007, L1-009, L1-011 |
| `L2-108` | `offer_differentiators` | `Strategy` | `list` | `strategy_support_pack` | L1-008, L1-003, L1-013 |
| `L2-109` | `objection_map` | `Strategy` | `json` | `-` | L1-005, L1-010, L1-015 |
| `L2-110` | `buying_stage_map` | `Strategy` | `json` | `-` | L1-005, L1-001 |
| `L2-111` | `service_area_insights` | `Strategy` | `json` | `-` | L1-002, L1-011, L1-014 |
| `L2-112` | `pricing_expectations` | `Strategy` | `json` | `-` | L1-010, L1-003, L1-015 |
| `L2-113` | `urgency_triggers` | `Strategy` | `list` | `strategy_support_pack` | L1-001, L1-005, L1-014 |
| `L2-114` | `trust_signal_inventory` | `Strategy` | `list` | `strategy_support_pack` | L1-013, L1-012, L1-003 |
| `L2-115` | `semantic_keyword_clusters` | `Strategy` | `list` | `-` | L1-001, L1-009, L1-002 |
| `L2-116` | `question_clusters` | `Strategy` | `list` | `-` | L2-106, L1-001 |
| `L2-117` | `feature_benefit_map` | `Strategy` | `json` | `-` | L1-003, L1-005 |
| `L2-118` | `risk_reversal_options` | `Strategy` | `list` | `-` | L1-015, L1-010, L1-013 |
| `L2-119` | `conversion_barriers` | `Strategy` | `list` | `-` | L1-005, L1-010, L1-015 |
| `L2-120` | `entity_relationships` | `Strategy` | `json` | `-` | L1-003, L1-009, L1-008 |
| `L2-121` | `local_serp_features` | `Strategy` | `list` | `strategy_support_pack` | L1-001, L1-002 |
| `L2-122` | `competitive_message_map` | `Strategy` | `json` | `-` | L1-016, L1-008, L1-006 |
| `L2-123` | `compliance_topics` | `Strategy` | `list` | `strategy_support_pack` | L1-012, L1-009 |
| `L2-124` | `review_sentiment_summary` | `Strategy` | `json` | `-` | L1-013, L1-005 |
| `L2-125` | `voice_guardrails` | `Strategy` | `list` | `strategy_support_pack` | L1-006, L1-004 |
| `L2-126` | `proof_gap_analysis` | `Strategy` | `json` | `-` | L2-105, L1-013 |
| `L2-127` | `media_needs_map` | `Strategy` | `json` | `-` | L1-003, L1-002, L1-013 |
| `L2-128` | `repurposing_opportunities` | `Strategy` | `list` | `strategy_support_pack` | L1-003, L1-005, L1-001 |

## Level 3

| Field ID | Field Name | Section | Output | Execution Group | Dependencies |
|---|---|---|---|---|---|
| `L3-201` | `content_outline` | `Planning` | `json` | `-` | L2-101, L2-102, L2-104, L2-105 |
| `L3-202` | `onpage_seo_brief` | `Planning` | `json` | `-` | L2-101, L2-115, L2-107 |
| `L3-203` | `schema_blueprint` | `Planning` | `json` | `planning_core_pack` | L2-102, L2-120, L2-105 |
| `L3-204` | `conversion_brief` | `Planning` | `json` | `planning_core_pack` | L2-109, L2-118, L2-105 |
| `L3-205` | `heading_plan` | `Planning` | `json` | `planning_core_pack` | L3-201, L2-115 |
| `L3-206` | `section_word_budgets` | `Planning` | `json` | `planning_core_pack` | L3-201 |
| `L3-207` | `faq_plan` | `Planning` | `json` | `-` | L2-106, L2-116, L2-109 |
| `L3-208` | `internal_link_plan` | `Planning` | `json` | `planning_support_pack` | L2-107, L3-202 |
| `L3-209` | `trust_module_plan` | `Planning` | `json` | `planning_support_pack` | L2-105, L2-126 |
| `L3-210` | `media_plan` | `Planning` | `json` | `planning_support_pack` | L2-127, L3-201 |
| `L3-211` | `cta_plan` | `Planning` | `json` | `-` | L3-204, L2-110 |
| `L3-212` | `proof_plan` | `Planning` | `json` | `planning_support_pack` | L2-114, L2-105 |
| `L3-213` | `comparison_plan` | `Planning` | `json` | `planning_support_pack` | L2-103, L2-122 |
| `L3-214` | `service_process_plan` | `Planning` | `json` | `planning_support_pack` | L2-102, L2-104 |
| `L3-215` | `pricing_plan` | `Planning` | `json` | `planning_support_pack` | L2-112, L2-119 |
| `L3-216` | `local_angle_plan` | `Planning` | `json` | `planning_support_pack` | L2-111, L2-121 |
| `L3-217` | `audience_segment_plan` | `Planning` | `json` | `planning_support_pack` | L1-005, L2-110 |
| `L3-218` | `voice_application_plan` | `Planning` | `json` | `planning_support_pack` | L1-006, L2-125 |
| `L3-219` | `lead_capture_plan` | `Planning` | `json` | `-` | L3-211, L3-204 |
| `L3-220` | `schema_field_map` | `Planning` | `json` | `-` | L3-203, L1-003 |
| `L3-221` | `review_quote_plan` | `Planning` | `json` | `planning_support_pack` | L2-124, L1-013 |
| `L3-222` | `service_area_plan` | `Planning` | `json` | `planning_support_pack` | L1-002, L1-011, L3-216 |
| `L3-223` | `repurposing_plan` | `Planning` | `json` | `-` | L2-128, L3-201 |
| `L3-224` | `qa_checklist` | `Planning` | `list` | `-` | L3-201, L3-203, L3-204 |
| `L3-225` | `publish_controls` | `Planning` | `json` | `-` | L3-202, L3-218 |
| `L3-226` | `conversion_test_hypotheses` | `Planning` | `list` | `-` | L3-204, L3-211 |
| `L3-227` | `video_shot_plan` | `Planning` | `json` | `-` | L3-210, L2-105 |
| `L3-228` | `image_shot_plan` | `Planning` | `json` | `-` | L3-210, L3-222 |

## Level 4

| Field ID | Field Name | Section | Output | Execution Group | Dependencies |
|---|---|---|---|---|---|
| `L4-301` | `meta_title` | `Publish` | `string` | `meta_pack` | L1-001, L1-002, L3-202 |
| `L4-302` | `meta_description` | `Publish` | `string` | `meta_pack` | L1-001, L1-002, L3-204, L2-105 |
| `L4-303` | `slug` | `Publish` | `string` | `meta_pack` | L1-001, L1-002 |
| `L4-304` | `body_content` | `Publish` | `html` | `-` | L3-201, L3-205, L3-206, L3-212, L3-215, L3-222, L3-218 |
| `L4-305` | `faq_section` | `Publish` | `markdown` | `-` | L3-207, L4-304 |
| `L4-306` | `call_to_action` | `Publish` | `string` | `cta_pack` | L3-211, L3-204 |
| `L4-307` | `schema_markup` | `Publish` | `json` | `-` | L3-203, L3-220 |
| `L4-308` | `hero_intro` | `Publish` | `markdown` | `publish_primary_sections_pack` | L3-201, L3-218 |
| `L4-309` | `problem_summary_section` | `Publish` | `markdown` | `publish_primary_sections_pack` | L3-201, L2-104 |
| `L4-310` | `service_process_section` | `Publish` | `markdown` | `publish_primary_sections_pack` | L3-214, L3-201 |
| `L4-311` | `trust_proof_section` | `Publish` | `markdown` | `publish_primary_sections_pack` | L3-212, L2-105 |
| `L4-312` | `pricing_section` | `Publish` | `markdown` | `publish_primary_sections_pack` | L3-215, L2-112 |
| `L4-313` | `emergency_section` | `Publish` | `markdown` | `publish_primary_sections_pack` | L2-113, L3-201 |
| `L4-314` | `service_area_section` | `Publish` | `markdown` | `publish_primary_sections_pack` | L3-222, L1-002, L1-011 |
| `L4-315` | `why_choose_us_section` | `Publish` | `markdown` | `publish_primary_sections_pack` | L2-108, L3-209 |
| `L4-316` | `objections_section` | `Publish` | `markdown` | `publish_primary_sections_pack` | L2-109, L2-118 |
| `L4-317` | `review_quote_block` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L3-221, L1-013 |
| `L4-318` | `faq_intro` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L3-207, L3-218 |
| `L4-319` | `closing_section` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L3-211, L3-219 |
| `L4-320` | `sidebar_summary` | `Publish` | `markdown` | `publish_primary_sections_pack` | L2-102, L2-105 |
| `L4-321` | `hero_subheadline` | `Publish` | `string` | `hero_headline_pack` | L4-308, L3-218 |
| `L4-322` | `primary_cta_label` | `Publish` | `string` | `cta_pack` | L3-211 |
| `L4-323` | `secondary_cta_label` | `Publish` | `string` | `cta_pack` | L3-211 |
| `L4-324` | `usp_strip` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L2-108, L2-114 |
| `L4-325` | `benefits_grid` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L2-117 |
| `L4-326` | `service_checklist` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L3-214, L3-224 |
| `L4-327` | `comparison_table_markdown` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L3-213, L2-122 |
| `L4-328` | `local_case_study` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L3-222, L3-221 |
| `L4-329` | `booking_steps` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L3-219, L3-214 |
| `L4-330` | `guarantee_block` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L2-118, L2-114 |
| `L4-331` | `compliance_block` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L2-123, L1-012 |
| `L4-332` | `technical_detail_block` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L2-102, L3-214 |
| `L4-333` | `customer_fit_section` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L3-217, L2-102 |
| `L4-334` | `not_a_fit_section` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L3-217, L1-015 |
| `L4-335` | `time_to_complete_section` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L3-215, L3-214 |
| `L4-336` | `aftercare_section` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L3-214, L2-118 |
| `L4-337` | `availability_block` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L3-222, L2-113 |
| `L4-338` | `phone_script_snippet` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L3-211, L2-104 |
| `L4-339` | `email_capture_offer` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L3-219, L3-204 |
| `L4-340` | `breadcrumb_label` | `Publish` | `string` | `meta_pack` | L1-008, L1-009 |
| `L4-341` | `og_title` | `Publish` | `string` | `social_meta_pack` | L4-301 |
| `L4-342` | `og_description` | `Publish` | `string` | `social_meta_pack` | L4-302 |
| `L4-343` | `x_title` | `Publish` | `string` | `social_meta_pack` | L4-301 |
| `L4-344` | `x_description` | `Publish` | `string` | `social_meta_pack` | L4-302 |
| `L4-345` | `hero_headline` | `Publish` | `string` | `hero_headline_pack` | L4-301, L4-308 |
| `L4-346` | `faq_schema_source` | `Publish` | `json` | `-` | L3-207, L4-305 |
| `L4-347` | `review_schema_source` | `Publish` | `json` | `-` | L3-221, L4-317 |
| `L4-348` | `service_schema_source` | `Publish` | `json` | `-` | L3-220, L2-102 |
| `L4-349` | `map_embed_note` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L1-007, L3-222 |
| `L4-350` | `appointment_expectations` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L3-214, L3-215 |
| `L4-351` | `emergency_callout_banner` | `Publish` | `string` | `cta_pack` | L2-113, L3-211 |
| `L4-352` | `financing_options_block` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L2-112, L2-119 |
| `L4-353` | `maintenance_plan_block` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L2-102, L3-223 |
| `L4-354` | `brand_story_block` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L1-004, L1-006 |
| `L4-355` | `author_bio_block` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L1-004, L1-006 |
| `L4-356` | `disclaimer_block` | `Publish` | `markdown` | `publish_secondary_sections_pack` | L1-012, L1-015 |

## Level 5

| Field ID | Field Name | Section | Output | Execution Group | Dependencies |
|---|---|---|---|---|---|
| `L5-401` | `hero_image_prompts` | `Media` | `list` | `media_prompt_pack` | L3-228, L4-308, L1-002 |
| `L5-402` | `supporting_image_prompts` | `Media` | `list` | `media_prompt_pack` | L3-228, L4-304 |
| `L5-403` | `hero_image_alt` | `Media` | `string` | `-` | L5-401, L1-002 |
| `L5-404` | `social_excerpt` | `Media` | `string` | `-` | L4-304, L4-302 |
| `L5-405` | `video_prompts` | `Media` | `list` | `media_prompt_pack` | L3-227, L4-304 |
| `L5-406` | `image_prompt_pack_json` | `Media` | `json` | `-` | L5-401, L5-402 |
| `L5-407` | `social_caption_pack` | `Media` | `list` | `-` | L5-404, L4-304 |
| `L5-408` | `short_video_script` | `Media` | `markdown` | `-` | L3-227, L5-404 |
| `L5-409` | `reel_hook_lines` | `Media` | `list` | `-` | L5-404, L2-113 |
| `L5-410` | `thumbnail_text_options` | `Media` | `list` | `-` | L4-301, L3-227 |
| `L5-411` | `email_subject_lines` | `Media` | `list` | `distribution_copy_pack` | L4-301, L4-306 |
| `L5-412` | `email_preview_lines` | `Media` | `list` | `distribution_copy_pack` | L4-302, L5-404 |
| `L5-413` | `ad_headline_options` | `Media` | `list` | `distribution_copy_pack` | L4-301, L2-108 |
| `L5-414` | `ad_description_options` | `Media` | `list` | `distribution_copy_pack` | L4-302, L2-105 |
| `L5-415` | `gmb_post_copy` | `Media` | `markdown` | `distribution_support_pack` | L5-404, L1-002, L4-306 |
| `L5-416` | `review_request_copy` | `Media` | `markdown` | `distribution_support_pack` | L4-317, L1-006 |
| `L5-417` | `sms_followup_copy` | `Media` | `string` | `-` | L4-306, L5-404 |
| `L5-418` | `push_notification_copy` | `Media` | `string` | `-` | L4-306, L2-113 |
| `L5-419` | `faq_social_cards` | `Media` | `json` | `asset_brief_pack` | L3-207, L5-404 |
| `L5-420` | `quote_card_copy` | `Media` | `markdown` | `distribution_support_pack` | L4-317, L5-404 |
| `L5-421` | `carousel_slide_copy` | `Media` | `json` | `asset_brief_pack` | L4-304, L5-407 |
| `L5-422` | `infographic_brief` | `Media` | `json` | `asset_brief_pack` | L2-117, L3-215 |
| `L5-423` | `podcast_snippet_angles` | `Media` | `list` | `-` | L4-304, L4-354 |
| `L5-424` | `webinar_outline` | `Media` | `json` | `asset_brief_pack` | L4-304, L3-207 |
| `L5-425` | `newsletter_blurb` | `Media` | `markdown` | `-` | L4-304, L5-404 |
| `L5-426` | `remarketing_copy` | `Media` | `markdown` | `distribution_support_pack` | L2-119, L4-306 |
| `L5-427` | `referral_program_copy` | `Media` | `markdown` | `distribution_support_pack` | L2-105, L1-013 |
| `L5-428` | `lead_magnet_copy` | `Media` | `markdown` | `distribution_support_pack` | L3-219, L2-116 |
| `L5-429` | `comparison_ad_copy` | `Media` | `markdown` | `distribution_support_pack` | L3-213, L2-108 |
| `L5-430` | `seasonal_campaign_copy` | `Media` | `markdown` | `distribution_support_pack` | L1-014, L5-404 |
| `L5-431` | `image_asset_manifest` | `Media` | `json` | `-` | L5-406, L5-403 |
| `L5-432` | `video_asset_manifest` | `Media` | `json` | `-` | L5-405, L5-408 |

## Level 6

| Field ID | Field Name | Section | Output | Execution Group | Dependencies |
|---|---|---|---|---|---|
| `L6-501` | `quality_report` | `Audit` | `json` | `audit_release_pack` | L4-304, L4-301, L4-302, L4-307 |
| `L6-502` | `publish_manifest` | `Audit` | `json` | `audit_release_pack` | L4-303, L4-301, L4-302, L4-307, L5-401 |
| `L6-503` | `seo_risk_report` | `Audit` | `json` | `audit_release_pack` | L3-202, L4-304, L4-301 |
| `L6-504` | `factual_risk_report` | `Audit` | `json` | `audit_validation_pack` | L1-003, L4-304, L4-356 |
| `L6-505` | `link_gap_report` | `Audit` | `json` | `audit_validation_pack` | L3-208, L2-107, L4-304 |
| `L6-506` | `schema_validation_report` | `Audit` | `json` | `audit_validation_pack` | L4-307, L3-203 |
| `L6-507` | `brand_voice_report` | `Audit` | `json` | `audit_validation_pack` | L1-006, L4-304, L5-407 |
| `L6-508` | `conversion_readiness_report` | `Audit` | `json` | `audit_validation_pack` | L3-204, L4-306, L4-329 |
| `L6-509` | `local_relevance_report` | `Audit` | `json` | `audit_validation_pack` | L3-222, L4-304, L1-002 |
| `L6-510` | `accessibility_report` | `Audit` | `json` | `audit_validation_pack` | L5-403, L4-304, L4-305 |
| `L6-511` | `editor_handoff_notes` | `Audit` | `markdown` | `-` | L6-501, L3-224, L3-225 |
| `L6-512` | `qa_signoff_checklist` | `Audit` | `list` | `-` | L6-501, L3-224 |
| `L6-513` | `cms_field_map` | `Audit` | `json` | `audit_delivery_pack` | L6-502, L4-304, L4-301, L4-302 |
| `L6-514` | `internal_link_bundle` | `Audit` | `json` | `audit_delivery_pack` | L3-208, L2-107, L4-304 |
| `L6-515` | `asset_production_queue` | `Audit` | `json` | `audit_delivery_pack` | L5-431, L5-432 |
| `L6-516` | `experiment_seed_pack` | `Audit` | `json` | `-` | L3-226, L3-211, L4-301 |
| `L6-517` | `revision_backlog` | `Audit` | `list` | `-` | L6-501, L6-503, L6-504 |
| `L6-518` | `approval_matrix` | `Audit` | `json` | `audit_delivery_pack` | L6-501, L3-225, L1-012 |
| `L6-519` | `release_notes` | `Audit` | `markdown` | `-` | L6-502, L6-501 |
| `L6-520` | `deployment_checklist` | `Audit` | `list` | `-` | L6-502, L6-513, L6-515 |

## Level 7

| Field ID | Field Name | Section | Output | Execution Group | Dependencies |
|---|---|---|---|---|---|
| `L7-601` | `service_variant_pack` | `Expansion` | `json` | `expansion_strategy_pack` | L4-304, L1-009, L3-223 |
| `L7-602` | `neighborhood_variant_pack` | `Expansion` | `json` | `expansion_strategy_pack` | L4-304, L1-002, L3-222 |
| `L7-603` | `city_variant_pack` | `Expansion` | `json` | `expansion_strategy_pack` | L4-304, L1-011, L3-222 |
| `L7-604` | `landing_page_cluster_plan` | `Expansion` | `json` | `expansion_strategy_pack` | L2-115, L3-223 |
| `L7-605` | `blog_support_plan` | `Expansion` | `json` | `expansion_strategy_pack` | L2-116, L2-128 |
| `L7-606` | `faq_support_plan` | `Expansion` | `json` | `expansion_strategy_pack` | L3-207, L2-116 |
| `L7-607` | `review_generation_plan` | `Expansion` | `json` | `expansion_strategy_pack` | L5-416, L1-013 |
| `L7-608` | `seasonal_refresh_plan` | `Expansion` | `json` | `expansion_strategy_pack` | L1-014, L5-430 |
| `L7-609` | `experiment_backlog` | `Expansion` | `list` | `-` | L6-516, L3-226 |
| `L7-610` | `localization_pack` | `Expansion` | `json` | `-` | L7-603, L7-602 |
| `L7-611` | `sales_enablement_pack` | `Expansion` | `json` | `expansion_strategy_pack` | L4-304, L4-327, L4-306 |
| `L7-612` | `reporting_snapshot` | `Expansion` | `json` | `-` | L6-501, L6-502, L6-516 |
