# Evaluation Policy Matrix

Each generated field now carries a reusable evaluation policy for prompt and output quality checks.

| Field ID | Field Name | Policy ID | Min Pass Score | Rubric |
|---|---|---|---:|---|
| `L1-001` | `keyword` | `eval_keyword` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L1-002` | `location` | `eval_location` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L1-003` | `service_data_json` | `eval_service_data_json` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L1-004` | `persona_profile` | `eval_persona_profile` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L1-005` | `audience_profile` | `eval_audience_profile` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L1-006` | `brand_voice` | `eval_brand_voice` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L1-007` | `site_base_url` | `eval_site_base_url` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L1-008` | `primary_offer` | `eval_primary_offer` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L1-009` | `service_category` | `eval_service_category` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L1-010` | `price_positioning` | `eval_price_positioning` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L1-011` | `service_radius` | `eval_service_radius` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L1-012` | `compliance_requirements` | `eval_compliance_requirements` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L1-013` | `review_highlights` | `eval_review_highlights` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L1-014` | `seasonality_notes` | `eval_seasonality_notes` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L1-015` | `offer_constraints` | `eval_offer_constraints` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L1-016` | `competitor_examples` | `eval_competitor_examples` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L2-101` | `search_intent` | `eval_search_intent` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L2-102` | `service_entity_summary` | `eval_service_entity_summary` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L2-103` | `competitor_gaps` | `eval_competitor_gaps` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L2-104` | `audience_pain_points` | `eval_audience_pain_points` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L2-105` | `local_proof_points` | `eval_local_proof_points` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L2-106` | `faq_candidates` | `eval_faq_candidates` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L2-107` | `internal_link_targets` | `eval_internal_link_targets` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L2-108` | `offer_differentiators` | `eval_offer_differentiators` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L2-109` | `objection_map` | `eval_objection_map` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L2-110` | `buying_stage_map` | `eval_buying_stage_map` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L2-111` | `service_area_insights` | `eval_service_area_insights` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L2-112` | `pricing_expectations` | `eval_pricing_expectations` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L2-113` | `urgency_triggers` | `eval_urgency_triggers` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L2-114` | `trust_signal_inventory` | `eval_trust_signal_inventory` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L2-115` | `semantic_keyword_clusters` | `eval_semantic_keyword_clusters` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L2-116` | `question_clusters` | `eval_question_clusters` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L2-117` | `feature_benefit_map` | `eval_feature_benefit_map` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L2-118` | `risk_reversal_options` | `eval_risk_reversal_options` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L2-119` | `conversion_barriers` | `eval_conversion_barriers` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L2-120` | `entity_relationships` | `eval_entity_relationships` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L2-121` | `local_serp_features` | `eval_local_serp_features` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L2-122` | `competitive_message_map` | `eval_competitive_message_map` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L2-123` | `compliance_topics` | `eval_compliance_topics` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L2-124` | `review_sentiment_summary` | `eval_review_sentiment_summary` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L2-125` | `voice_guardrails` | `eval_voice_guardrails` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L2-126` | `proof_gap_analysis` | `eval_proof_gap_analysis` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L2-127` | `media_needs_map` | `eval_media_needs_map` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L2-128` | `repurposing_opportunities` | `eval_repurposing_opportunities` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L3-201` | `content_outline` | `eval_content_outline` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-202` | `onpage_seo_brief` | `eval_onpage_seo_brief` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-203` | `schema_blueprint` | `eval_schema_blueprint` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-204` | `conversion_brief` | `eval_conversion_brief` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-205` | `heading_plan` | `eval_heading_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-206` | `section_word_budgets` | `eval_section_word_budgets` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-207` | `faq_plan` | `eval_faq_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-208` | `internal_link_plan` | `eval_internal_link_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-209` | `trust_module_plan` | `eval_trust_module_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-210` | `media_plan` | `eval_media_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-211` | `cta_plan` | `eval_cta_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-212` | `proof_plan` | `eval_proof_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-213` | `comparison_plan` | `eval_comparison_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-214` | `service_process_plan` | `eval_service_process_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-215` | `pricing_plan` | `eval_pricing_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-216` | `local_angle_plan` | `eval_local_angle_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-217` | `audience_segment_plan` | `eval_audience_segment_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-218` | `voice_application_plan` | `eval_voice_application_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-219` | `lead_capture_plan` | `eval_lead_capture_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-220` | `schema_field_map` | `eval_schema_field_map` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-221` | `review_quote_plan` | `eval_review_quote_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-222` | `service_area_plan` | `eval_service_area_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-223` | `repurposing_plan` | `eval_repurposing_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-224` | `qa_checklist` | `eval_qa_checklist` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L3-225` | `publish_controls` | `eval_publish_controls` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-226` | `conversion_test_hypotheses` | `eval_conversion_test_hypotheses` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L3-227` | `video_shot_plan` | `eval_video_shot_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L3-228` | `image_shot_plan` | `eval_image_shot_plan` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L4-301` | `meta_title` | `eval_meta_title` | 0.72 | contract_fidelity, context_grounding, downstream_utility, brevity_and_clarity |
| `L4-302` | `meta_description` | `eval_meta_description` | 0.72 | contract_fidelity, context_grounding, downstream_utility, brevity_and_clarity |
| `L4-303` | `slug` | `eval_slug` | 0.72 | contract_fidelity, context_grounding, downstream_utility, brevity_and_clarity |
| `L4-304` | `body_content` | `eval_body_content` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-305` | `faq_section` | `eval_faq_section` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-306` | `call_to_action` | `eval_call_to_action` | 0.72 | contract_fidelity, context_grounding, downstream_utility |
| `L4-307` | `schema_markup` | `eval_schema_markup` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L4-308` | `hero_intro` | `eval_hero_intro` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-309` | `problem_summary_section` | `eval_problem_summary_section` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-310` | `service_process_section` | `eval_service_process_section` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-311` | `trust_proof_section` | `eval_trust_proof_section` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-312` | `pricing_section` | `eval_pricing_section` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-313` | `emergency_section` | `eval_emergency_section` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-314` | `service_area_section` | `eval_service_area_section` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-315` | `why_choose_us_section` | `eval_why_choose_us_section` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-316` | `objections_section` | `eval_objections_section` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-317` | `review_quote_block` | `eval_review_quote_block` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-318` | `faq_intro` | `eval_faq_intro` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-319` | `closing_section` | `eval_closing_section` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-320` | `sidebar_summary` | `eval_sidebar_summary` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-321` | `hero_subheadline` | `eval_hero_subheadline` | 0.72 | contract_fidelity, context_grounding, downstream_utility, brevity_and_clarity |
| `L4-322` | `primary_cta_label` | `eval_primary_cta_label` | 0.72 | contract_fidelity, context_grounding, downstream_utility, brevity_and_clarity |
| `L4-323` | `secondary_cta_label` | `eval_secondary_cta_label` | 0.72 | contract_fidelity, context_grounding, downstream_utility, brevity_and_clarity |
| `L4-324` | `usp_strip` | `eval_usp_strip` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-325` | `benefits_grid` | `eval_benefits_grid` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-326` | `service_checklist` | `eval_service_checklist` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-327` | `comparison_table_markdown` | `eval_comparison_table_markdown` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-328` | `local_case_study` | `eval_local_case_study` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-329` | `booking_steps` | `eval_booking_steps` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-330` | `guarantee_block` | `eval_guarantee_block` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-331` | `compliance_block` | `eval_compliance_block` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-332` | `technical_detail_block` | `eval_technical_detail_block` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-333` | `customer_fit_section` | `eval_customer_fit_section` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-334` | `not_a_fit_section` | `eval_not_a_fit_section` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-335` | `time_to_complete_section` | `eval_time_to_complete_section` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-336` | `aftercare_section` | `eval_aftercare_section` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-337` | `availability_block` | `eval_availability_block` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-338` | `phone_script_snippet` | `eval_phone_script_snippet` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-339` | `email_capture_offer` | `eval_email_capture_offer` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-340` | `breadcrumb_label` | `eval_breadcrumb_label` | 0.72 | contract_fidelity, context_grounding, downstream_utility, brevity_and_clarity |
| `L4-341` | `og_title` | `eval_og_title` | 0.72 | contract_fidelity, context_grounding, downstream_utility, brevity_and_clarity |
| `L4-342` | `og_description` | `eval_og_description` | 0.72 | contract_fidelity, context_grounding, downstream_utility, brevity_and_clarity |
| `L4-343` | `x_title` | `eval_x_title` | 0.72 | contract_fidelity, context_grounding, downstream_utility, brevity_and_clarity |
| `L4-344` | `x_description` | `eval_x_description` | 0.72 | contract_fidelity, context_grounding, downstream_utility, brevity_and_clarity |
| `L4-345` | `hero_headline` | `eval_hero_headline` | 0.72 | contract_fidelity, context_grounding, downstream_utility, brevity_and_clarity |
| `L4-346` | `faq_schema_source` | `eval_faq_schema_source` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L4-347` | `review_schema_source` | `eval_review_schema_source` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L4-348` | `service_schema_source` | `eval_service_schema_source` | 0.72 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L4-349` | `map_embed_note` | `eval_map_embed_note` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-350` | `appointment_expectations` | `eval_appointment_expectations` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-351` | `emergency_callout_banner` | `eval_emergency_callout_banner` | 0.72 | contract_fidelity, context_grounding, downstream_utility, brevity_and_clarity |
| `L4-352` | `financing_options_block` | `eval_financing_options_block` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-353` | `maintenance_plan_block` | `eval_maintenance_plan_block` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-354` | `brand_story_block` | `eval_brand_story_block` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-355` | `author_bio_block` | `eval_author_bio_block` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L4-356` | `disclaimer_block` | `eval_disclaimer_block` | 0.72 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L5-401` | `hero_image_prompts` | `eval_hero_image_prompts` | 0.68 | contract_fidelity, context_grounding, downstream_utility |
| `L5-402` | `supporting_image_prompts` | `eval_supporting_image_prompts` | 0.68 | contract_fidelity, context_grounding, downstream_utility |
| `L5-403` | `hero_image_alt` | `eval_hero_image_alt` | 0.68 | contract_fidelity, context_grounding, downstream_utility |
| `L5-404` | `social_excerpt` | `eval_social_excerpt` | 0.68 | contract_fidelity, context_grounding, downstream_utility |
| `L5-405` | `video_prompts` | `eval_video_prompts` | 0.68 | contract_fidelity, context_grounding, downstream_utility |
| `L5-406` | `image_prompt_pack_json` | `eval_image_prompt_pack_json` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L5-407` | `social_caption_pack` | `eval_social_caption_pack` | 0.68 | contract_fidelity, context_grounding, downstream_utility |
| `L5-408` | `short_video_script` | `eval_short_video_script` | 0.68 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L5-409` | `reel_hook_lines` | `eval_reel_hook_lines` | 0.68 | contract_fidelity, context_grounding, downstream_utility |
| `L5-410` | `thumbnail_text_options` | `eval_thumbnail_text_options` | 0.68 | contract_fidelity, context_grounding, downstream_utility |
| `L5-411` | `email_subject_lines` | `eval_email_subject_lines` | 0.68 | contract_fidelity, context_grounding, downstream_utility |
| `L5-412` | `email_preview_lines` | `eval_email_preview_lines` | 0.68 | contract_fidelity, context_grounding, downstream_utility |
| `L5-413` | `ad_headline_options` | `eval_ad_headline_options` | 0.68 | contract_fidelity, context_grounding, downstream_utility |
| `L5-414` | `ad_description_options` | `eval_ad_description_options` | 0.68 | contract_fidelity, context_grounding, downstream_utility |
| `L5-415` | `gmb_post_copy` | `eval_gmb_post_copy` | 0.68 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L5-416` | `review_request_copy` | `eval_review_request_copy` | 0.68 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L5-417` | `sms_followup_copy` | `eval_sms_followup_copy` | 0.68 | contract_fidelity, context_grounding, downstream_utility, brevity_and_clarity |
| `L5-418` | `push_notification_copy` | `eval_push_notification_copy` | 0.68 | contract_fidelity, context_grounding, downstream_utility, brevity_and_clarity |
| `L5-419` | `faq_social_cards` | `eval_faq_social_cards` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L5-420` | `quote_card_copy` | `eval_quote_card_copy` | 0.68 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L5-421` | `carousel_slide_copy` | `eval_carousel_slide_copy` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L5-422` | `infographic_brief` | `eval_infographic_brief` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L5-423` | `podcast_snippet_angles` | `eval_podcast_snippet_angles` | 0.68 | contract_fidelity, context_grounding, downstream_utility |
| `L5-424` | `webinar_outline` | `eval_webinar_outline` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L5-425` | `newsletter_blurb` | `eval_newsletter_blurb` | 0.68 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L5-426` | `remarketing_copy` | `eval_remarketing_copy` | 0.68 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L5-427` | `referral_program_copy` | `eval_referral_program_copy` | 0.68 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L5-428` | `lead_magnet_copy` | `eval_lead_magnet_copy` | 0.68 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L5-429` | `comparison_ad_copy` | `eval_comparison_ad_copy` | 0.68 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L5-430` | `seasonal_campaign_copy` | `eval_seasonal_campaign_copy` | 0.68 | contract_fidelity, context_grounding, downstream_utility, publish_readiness |
| `L5-431` | `image_asset_manifest` | `eval_image_asset_manifest` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L5-432` | `video_asset_manifest` | `eval_video_asset_manifest` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L6-501` | `quality_report` | `eval_quality_report` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity, risk_specificity |
| `L6-502` | `publish_manifest` | `eval_publish_manifest` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity, risk_specificity |
| `L6-503` | `seo_risk_report` | `eval_seo_risk_report` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity, risk_specificity |
| `L6-504` | `factual_risk_report` | `eval_factual_risk_report` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity, risk_specificity |
| `L6-505` | `link_gap_report` | `eval_link_gap_report` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity, risk_specificity |
| `L6-506` | `schema_validation_report` | `eval_schema_validation_report` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity, risk_specificity |
| `L6-507` | `brand_voice_report` | `eval_brand_voice_report` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity, risk_specificity |
| `L6-508` | `conversion_readiness_report` | `eval_conversion_readiness_report` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity, risk_specificity |
| `L6-509` | `local_relevance_report` | `eval_local_relevance_report` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity, risk_specificity |
| `L6-510` | `accessibility_report` | `eval_accessibility_report` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity, risk_specificity |
| `L6-511` | `editor_handoff_notes` | `eval_editor_handoff_notes` | 0.68 | contract_fidelity, context_grounding, downstream_utility, publish_readiness, risk_specificity |
| `L6-512` | `qa_signoff_checklist` | `eval_qa_signoff_checklist` | 0.68 | contract_fidelity, context_grounding, downstream_utility, risk_specificity |
| `L6-513` | `cms_field_map` | `eval_cms_field_map` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity, risk_specificity |
| `L6-514` | `internal_link_bundle` | `eval_internal_link_bundle` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity, risk_specificity |
| `L6-515` | `asset_production_queue` | `eval_asset_production_queue` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity, risk_specificity |
| `L6-516` | `experiment_seed_pack` | `eval_experiment_seed_pack` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity, risk_specificity |
| `L6-517` | `revision_backlog` | `eval_revision_backlog` | 0.68 | contract_fidelity, context_grounding, downstream_utility, risk_specificity |
| `L6-518` | `approval_matrix` | `eval_approval_matrix` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity, risk_specificity |
| `L6-519` | `release_notes` | `eval_release_notes` | 0.68 | contract_fidelity, context_grounding, downstream_utility, publish_readiness, risk_specificity |
| `L6-520` | `deployment_checklist` | `eval_deployment_checklist` | 0.68 | contract_fidelity, context_grounding, downstream_utility, risk_specificity |
| `L7-601` | `service_variant_pack` | `eval_service_variant_pack` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L7-602` | `neighborhood_variant_pack` | `eval_neighborhood_variant_pack` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L7-603` | `city_variant_pack` | `eval_city_variant_pack` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L7-604` | `landing_page_cluster_plan` | `eval_landing_page_cluster_plan` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L7-605` | `blog_support_plan` | `eval_blog_support_plan` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L7-606` | `faq_support_plan` | `eval_faq_support_plan` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L7-607` | `review_generation_plan` | `eval_review_generation_plan` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L7-608` | `seasonal_refresh_plan` | `eval_seasonal_refresh_plan` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L7-609` | `experiment_backlog` | `eval_experiment_backlog` | 0.68 | contract_fidelity, context_grounding, downstream_utility |
| `L7-610` | `localization_pack` | `eval_localization_pack` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L7-611` | `sales_enablement_pack` | `eval_sales_enablement_pack` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
| `L7-612` | `reporting_snapshot` | `eval_reporting_snapshot` | 0.68 | contract_fidelity, context_grounding, downstream_utility, schema_validity |
