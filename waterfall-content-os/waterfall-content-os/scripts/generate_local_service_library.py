from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMPORT_PATH = ROOT / "data" / "imports" / "complete_waterfall_field_library.json"
IMPORT_README = ROOT / "data" / "imports" / "README.md"
FIXTURES_README = ROOT / "data" / "fixtures" / "README.md"
EXPORTS_README = ROOT / "data" / "exports" / "README.md"
FULL_MAP_PATH = ROOT / "docs" / "FIELD_LIBRARY_FULL_MAP.md"
TEMPLATE_CATALOG_PATH = ROOT / "docs" / "TEMPLATE_CATALOG.md"
LEVEL_GUIDE_PATH = ROOT / "docs" / "FIELD_LIBRARY_LEVEL_GUIDE.md"
INVENTORY_PATH = ROOT / "data" / "exports" / "field_library_inventory.json"
EXECUTION_GROUP_CATALOG_PATH = ROOT / "docs" / "EXECUTION_GROUP_CATALOG.md"
EXECUTION_GROUP_INVENTORY_PATH = ROOT / "data" / "exports" / "execution_group_inventory.json"
TEMPLATE_FAMILY_MATRIX_PATH = ROOT / "docs" / "TEMPLATE_FAMILY_MATRIX.md"
TEMPLATE_FAMILY_INVENTORY_PATH = ROOT / "data" / "exports" / "template_family_inventory.json"
MODEL_POLICY_MATRIX_PATH = ROOT / "docs" / "MODEL_POLICY_MATRIX.md"
MODEL_POLICY_INVENTORY_PATH = ROOT / "data" / "exports" / "model_policy_inventory.json"
EVALUATION_POLICY_MATRIX_PATH = ROOT / "docs" / "EVALUATION_POLICY_MATRIX.md"
EVALUATION_POLICY_INVENTORY_PATH = ROOT / "data" / "exports" / "evaluation_policy_inventory.json"
SEEDS_PATH = ROOT / "packages" / "db" / "seeds.sql"
SAMPLE_JOB_PATH = ROOT / "examples" / "sample_job.json"
FULL_JOB_PATH = ROOT / "examples" / "full_local_service_job.json"
FIXTURE_JOB_PATH = ROOT / "data" / "fixtures" / "full_local_service_job.json"


def label(name: str) -> str:
    return name.replace("_", " ").strip()


def tidy(title: str) -> str:
    return title.replace("Json", "JSON").replace("Seo", "SEO").replace("Faq", "FAQ").replace("Cms", "CMS")


IMAGE_MEDIA_FIELDS = {
    "hero_image_prompts", "supporting_image_prompts", "hero_image_alt", "image_prompt_pack_json",
    "image_asset_manifest", "thumbnail_text_options", "faq_social_cards", "carousel_slide_copy",
    "infographic_brief",
}
VIDEO_MEDIA_FIELDS = {
    "video_shot_plan", "video_prompts", "short_video_script", "video_asset_manifest",
    "reel_hook_lines", "podcast_snippet_angles", "webinar_outline",
}
MEDIA_PLAN_FIELDS = {"image_shot_plan", "video_shot_plan", "image_prompt_pack_json", "image_asset_manifest", "video_asset_manifest", "asset_production_queue"}
ALL_MEDIA_FIELDS = IMAGE_MEDIA_FIELDS | VIDEO_MEDIA_FIELDS | {
    "image_shot_plan", "social_excerpt", "social_caption_pack", "email_subject_lines", "email_preview_lines",
    "ad_headline_options", "ad_description_options", "gmb_post_copy", "review_request_copy",
    "sms_followup_copy", "push_notification_copy", "quote_card_copy", "newsletter_blurb",
    "remarketing_copy", "referral_program_copy", "lead_magnet_copy", "comparison_ad_copy",
    "seasonal_campaign_copy", "asset_production_queue",
}


LEVEL_SPECS = {
    1: [
        ("keyword", "Core", "input", "string"),
        ("location", "GEO", "input", "string"),
        ("service_data_json", "Inputs", "input", "json"),
        ("persona_profile", "Inputs", "input", "string"),
        ("audience_profile", "Inputs", "input", "string"),
        ("brand_voice", "Inputs", "input", "string"),
        ("site_base_url", "Inputs", "input", "string"),
        ("primary_offer", "Inputs", "input", "string"),
        ("service_category", "Inputs", "input", "string"),
        ("price_positioning", "Inputs", "input", "string"),
        ("service_radius", "Inputs", "input", "string"),
        ("compliance_requirements", "Inputs", "input", "markdown"),
        ("review_highlights", "Inputs", "input", "markdown"),
        ("seasonality_notes", "Inputs", "input", "markdown"),
        ("offer_constraints", "Inputs", "input", "markdown"),
        ("competitor_examples", "Inputs", "input", "markdown"),
    ],
    2: [
        ("search_intent", "Strategy", "derived", "json", ["keyword", "location"]),
        ("service_entity_summary", "Strategy", "derived", "json", ["service_data_json", "primary_offer", "service_category"]),
        ("competitor_gaps", "Strategy", "derived", "list", ["keyword", "location", "competitor_examples"]),
        ("audience_pain_points", "Strategy", "derived", "list", ["audience_profile", "service_data_json"]),
        ("local_proof_points", "Strategy", "derived", "list", ["location", "review_highlights", "service_data_json"]),
        ("faq_candidates", "Strategy", "derived", "list", ["keyword", "audience_profile", "service_data_json"]),
        ("internal_link_targets", "Strategy", "derived", "list", ["site_base_url", "service_category", "service_radius"]),
        ("offer_differentiators", "Strategy", "derived", "list", ["primary_offer", "service_data_json", "review_highlights"]),
        ("objection_map", "Strategy", "derived", "json", ["audience_profile", "price_positioning", "offer_constraints"]),
        ("buying_stage_map", "Strategy", "derived", "json", ["audience_profile", "keyword"]),
        ("service_area_insights", "Strategy", "derived", "json", ["location", "service_radius", "seasonality_notes"]),
        ("pricing_expectations", "Strategy", "derived", "json", ["price_positioning", "service_data_json", "offer_constraints"]),
        ("urgency_triggers", "Strategy", "derived", "list", ["keyword", "audience_profile", "seasonality_notes"]),
        ("trust_signal_inventory", "Strategy", "derived", "list", ["review_highlights", "compliance_requirements", "service_data_json"]),
        ("semantic_keyword_clusters", "Strategy", "derived", "list", ["keyword", "service_category", "location"]),
        ("question_clusters", "Strategy", "derived", "list", ["faq_candidates", "keyword"]),
        ("feature_benefit_map", "Strategy", "derived", "json", ["service_data_json", "audience_profile"]),
        ("risk_reversal_options", "Strategy", "derived", "list", ["offer_constraints", "price_positioning", "review_highlights"]),
        ("conversion_barriers", "Strategy", "derived", "list", ["audience_profile", "price_positioning", "offer_constraints"]),
        ("entity_relationships", "Strategy", "derived", "json", ["service_data_json", "service_category", "primary_offer"]),
        ("local_serp_features", "Strategy", "derived", "list", ["keyword", "location"]),
        ("competitive_message_map", "Strategy", "derived", "json", ["competitor_examples", "primary_offer", "brand_voice"]),
        ("compliance_topics", "Strategy", "derived", "list", ["compliance_requirements", "service_category"]),
        ("review_sentiment_summary", "Strategy", "derived", "json", ["review_highlights", "audience_profile"]),
        ("voice_guardrails", "Strategy", "derived", "list", ["brand_voice", "persona_profile"]),
        ("proof_gap_analysis", "Strategy", "derived", "json", ["local_proof_points", "review_highlights"]),
        ("media_needs_map", "Strategy", "derived", "json", ["service_data_json", "location", "review_highlights"]),
        ("repurposing_opportunities", "Strategy", "derived", "list", ["service_data_json", "audience_profile", "keyword"]),
    ],
    3: [
        ("content_outline", "Planning", "derived", "json", ["search_intent", "service_entity_summary", "audience_pain_points", "local_proof_points"]),
        ("onpage_seo_brief", "Planning", "derived", "json", ["search_intent", "semantic_keyword_clusters", "internal_link_targets"]),
        ("schema_blueprint", "Planning", "derived", "json", ["service_entity_summary", "entity_relationships", "local_proof_points"]),
        ("conversion_brief", "Planning", "derived", "json", ["objection_map", "risk_reversal_options", "local_proof_points"]),
        ("heading_plan", "Planning", "derived", "json", ["content_outline", "semantic_keyword_clusters"]),
        ("section_word_budgets", "Planning", "derived", "json", ["content_outline"]),
        ("faq_plan", "Planning", "derived", "json", ["faq_candidates", "question_clusters", "objection_map"]),
        ("internal_link_plan", "Planning", "derived", "json", ["internal_link_targets", "onpage_seo_brief"]),
        ("trust_module_plan", "Planning", "derived", "json", ["local_proof_points", "proof_gap_analysis"]),
        ("media_plan", "Planning", "derived", "json", ["media_needs_map", "content_outline"]),
        ("cta_plan", "Planning", "derived", "json", ["conversion_brief", "buying_stage_map"]),
        ("proof_plan", "Planning", "derived", "json", ["trust_signal_inventory", "local_proof_points"]),
        ("comparison_plan", "Planning", "derived", "json", ["competitor_gaps", "competitive_message_map"]),
        ("service_process_plan", "Planning", "derived", "json", ["service_entity_summary", "audience_pain_points"]),
        ("pricing_plan", "Planning", "derived", "json", ["pricing_expectations", "conversion_barriers"]),
        ("local_angle_plan", "Planning", "derived", "json", ["service_area_insights", "local_serp_features"]),
        ("audience_segment_plan", "Planning", "derived", "json", ["audience_profile", "buying_stage_map"]),
        ("voice_application_plan", "Planning", "derived", "json", ["brand_voice", "voice_guardrails"]),
        ("lead_capture_plan", "Planning", "derived", "json", ["cta_plan", "conversion_brief"]),
        ("schema_field_map", "Planning", "derived", "json", ["schema_blueprint", "service_data_json"]),
        ("review_quote_plan", "Planning", "derived", "json", ["review_sentiment_summary", "review_highlights"]),
        ("service_area_plan", "Planning", "derived", "json", ["location", "service_radius", "local_angle_plan"]),
        ("repurposing_plan", "Planning", "derived", "json", ["repurposing_opportunities", "content_outline"]),
        ("qa_checklist", "Planning", "derived", "list", ["content_outline", "schema_blueprint", "conversion_brief"]),
        ("publish_controls", "Planning", "derived", "json", ["onpage_seo_brief", "voice_application_plan"]),
        ("conversion_test_hypotheses", "Planning", "derived", "list", ["conversion_brief", "cta_plan"]),
        ("video_shot_plan", "Planning", "derived", "json", ["media_plan", "local_proof_points"]),
        ("image_shot_plan", "Planning", "derived", "json", ["media_plan", "service_area_plan"]),
    ],
}
LEVEL_SPECS.update({
    4: [
        ("meta_title", "Publish", "derived", "string", ["keyword", "location", "onpage_seo_brief"]),
        ("meta_description", "Publish", "derived", "string", ["keyword", "location", "conversion_brief", "local_proof_points"]),
        ("slug", "Publish", "derived", "string", ["keyword", "location"]),
        ("body_content", "Publish", "derived", "html", ["content_outline", "heading_plan", "section_word_budgets", "proof_plan", "pricing_plan", "service_area_plan", "voice_application_plan"]),
        ("faq_section", "Publish", "derived", "markdown", ["faq_plan", "body_content"]),
        ("call_to_action", "Publish", "derived", "string", ["cta_plan", "conversion_brief"]),
        ("schema_markup", "Publish", "derived", "json", ["schema_blueprint", "schema_field_map"]),
        ("hero_intro", "Publish", "derived", "markdown", ["content_outline", "voice_application_plan"]),
        ("problem_summary_section", "Publish", "derived", "markdown", ["content_outline", "audience_pain_points"]),
        ("service_process_section", "Publish", "derived", "markdown", ["service_process_plan", "content_outline"]),
        ("trust_proof_section", "Publish", "derived", "markdown", ["proof_plan", "local_proof_points"]),
        ("pricing_section", "Publish", "derived", "markdown", ["pricing_plan", "pricing_expectations"]),
        ("emergency_section", "Publish", "derived", "markdown", ["urgency_triggers", "content_outline"]),
        ("service_area_section", "Publish", "derived", "markdown", ["service_area_plan", "location", "service_radius"]),
        ("why_choose_us_section", "Publish", "derived", "markdown", ["offer_differentiators", "trust_module_plan"]),
        ("objections_section", "Publish", "derived", "markdown", ["objection_map", "risk_reversal_options"]),
        ("review_quote_block", "Publish", "derived", "markdown", ["review_quote_plan", "review_highlights"]),
        ("faq_intro", "Publish", "derived", "markdown", ["faq_plan", "voice_application_plan"]),
        ("closing_section", "Publish", "derived", "markdown", ["cta_plan", "lead_capture_plan"]),
        ("sidebar_summary", "Publish", "derived", "markdown", ["service_entity_summary", "local_proof_points"]),
        ("hero_subheadline", "Publish", "derived", "string", ["hero_intro", "voice_application_plan"]),
        ("primary_cta_label", "Publish", "derived", "string", ["cta_plan"]),
        ("secondary_cta_label", "Publish", "derived", "string", ["cta_plan"]),
        ("usp_strip", "Publish", "derived", "markdown", ["offer_differentiators", "trust_signal_inventory"]),
        ("benefits_grid", "Publish", "derived", "markdown", ["feature_benefit_map"]),
        ("service_checklist", "Publish", "derived", "markdown", ["service_process_plan", "qa_checklist"]),
        ("comparison_table_markdown", "Publish", "derived", "markdown", ["comparison_plan", "competitive_message_map"]),
        ("local_case_study", "Publish", "derived", "markdown", ["service_area_plan", "review_quote_plan"]),
        ("booking_steps", "Publish", "derived", "markdown", ["lead_capture_plan", "service_process_plan"]),
        ("guarantee_block", "Publish", "derived", "markdown", ["risk_reversal_options", "trust_signal_inventory"]),
        ("compliance_block", "Publish", "derived", "markdown", ["compliance_topics", "compliance_requirements"]),
        ("technical_detail_block", "Publish", "derived", "markdown", ["service_entity_summary", "service_process_plan"]),
        ("customer_fit_section", "Publish", "derived", "markdown", ["audience_segment_plan", "service_entity_summary"]),
        ("not_a_fit_section", "Publish", "derived", "markdown", ["audience_segment_plan", "offer_constraints"]),
        ("time_to_complete_section", "Publish", "derived", "markdown", ["pricing_plan", "service_process_plan"]),
        ("aftercare_section", "Publish", "derived", "markdown", ["service_process_plan", "risk_reversal_options"]),
        ("availability_block", "Publish", "derived", "markdown", ["service_area_plan", "urgency_triggers"]),
        ("phone_script_snippet", "Publish", "derived", "markdown", ["cta_plan", "audience_pain_points"]),
        ("email_capture_offer", "Publish", "derived", "markdown", ["lead_capture_plan", "conversion_brief"]),
        ("breadcrumb_label", "Publish", "derived", "string", ["primary_offer", "service_category"]),
        ("og_title", "Publish", "derived", "string", ["meta_title"]),
        ("og_description", "Publish", "derived", "string", ["meta_description"]),
        ("x_title", "Publish", "derived", "string", ["meta_title"]),
        ("x_description", "Publish", "derived", "string", ["meta_description"]),
        ("hero_headline", "Publish", "derived", "string", ["meta_title", "hero_intro"]),
        ("faq_schema_source", "Publish", "derived", "json", ["faq_plan", "faq_section"]),
        ("review_schema_source", "Publish", "derived", "json", ["review_quote_plan", "review_quote_block"]),
        ("service_schema_source", "Publish", "derived", "json", ["schema_field_map", "service_entity_summary"]),
        ("map_embed_note", "Publish", "derived", "markdown", ["site_base_url", "service_area_plan"]),
        ("appointment_expectations", "Publish", "derived", "markdown", ["service_process_plan", "pricing_plan"]),
        ("emergency_callout_banner", "Publish", "derived", "string", ["urgency_triggers", "cta_plan"]),
        ("financing_options_block", "Publish", "derived", "markdown", ["pricing_expectations", "conversion_barriers"]),
        ("maintenance_plan_block", "Publish", "derived", "markdown", ["service_entity_summary", "repurposing_plan"]),
        ("brand_story_block", "Publish", "derived", "markdown", ["persona_profile", "brand_voice"]),
        ("author_bio_block", "Publish", "derived", "markdown", ["persona_profile", "brand_voice"]),
        ("disclaimer_block", "Publish", "derived", "markdown", ["compliance_requirements", "offer_constraints"]),
    ],
    5: [
        ("hero_image_prompts", "Media", "derived", "list", ["image_shot_plan", "hero_intro", "location"]),
        ("supporting_image_prompts", "Media", "derived", "list", ["image_shot_plan", "body_content"]),
        ("hero_image_alt", "Media", "derived", "string", ["hero_image_prompts", "location"]),
        ("social_excerpt", "Media", "derived", "string", ["body_content", "meta_description"]),
        ("video_prompts", "Media", "derived", "list", ["video_shot_plan", "body_content"]),
        ("image_prompt_pack_json", "Media", "derived", "json", ["hero_image_prompts", "supporting_image_prompts"]),
        ("social_caption_pack", "Media", "derived", "list", ["social_excerpt", "body_content"]),
        ("short_video_script", "Media", "derived", "markdown", ["video_shot_plan", "social_excerpt"]),
        ("reel_hook_lines", "Media", "derived", "list", ["social_excerpt", "urgency_triggers"]),
        ("thumbnail_text_options", "Media", "derived", "list", ["meta_title", "video_shot_plan"]),
        ("email_subject_lines", "Media", "derived", "list", ["meta_title", "call_to_action"]),
        ("email_preview_lines", "Media", "derived", "list", ["meta_description", "social_excerpt"]),
        ("ad_headline_options", "Media", "derived", "list", ["meta_title", "offer_differentiators"]),
        ("ad_description_options", "Media", "derived", "list", ["meta_description", "local_proof_points"]),
        ("gmb_post_copy", "Media", "derived", "markdown", ["social_excerpt", "location", "call_to_action"]),
        ("review_request_copy", "Media", "derived", "markdown", ["review_quote_block", "brand_voice"]),
        ("sms_followup_copy", "Media", "derived", "string", ["call_to_action", "social_excerpt"]),
        ("push_notification_copy", "Media", "derived", "string", ["call_to_action", "urgency_triggers"]),
        ("faq_social_cards", "Media", "derived", "json", ["faq_plan", "social_excerpt"]),
        ("quote_card_copy", "Media", "derived", "markdown", ["review_quote_block", "social_excerpt"]),
        ("carousel_slide_copy", "Media", "derived", "json", ["body_content", "social_caption_pack"]),
        ("infographic_brief", "Media", "derived", "json", ["feature_benefit_map", "pricing_plan"]),
        ("podcast_snippet_angles", "Media", "derived", "list", ["body_content", "brand_story_block"]),
        ("webinar_outline", "Media", "derived", "json", ["body_content", "faq_plan"]),
        ("newsletter_blurb", "Media", "derived", "markdown", ["body_content", "social_excerpt"]),
        ("remarketing_copy", "Media", "derived", "markdown", ["conversion_barriers", "call_to_action"]),
        ("referral_program_copy", "Media", "derived", "markdown", ["local_proof_points", "review_highlights"]),
        ("lead_magnet_copy", "Media", "derived", "markdown", ["lead_capture_plan", "question_clusters"]),
        ("comparison_ad_copy", "Media", "derived", "markdown", ["comparison_plan", "offer_differentiators"]),
        ("seasonal_campaign_copy", "Media", "derived", "markdown", ["seasonality_notes", "social_excerpt"]),
        ("image_asset_manifest", "Media", "derived", "json", ["image_prompt_pack_json", "hero_image_alt"]),
        ("video_asset_manifest", "Media", "derived", "json", ["video_prompts", "short_video_script"]),
    ],
    6: [
        ("quality_report", "Audit", "derived", "json", ["body_content", "meta_title", "meta_description", "schema_markup"]),
        ("publish_manifest", "Audit", "derived", "json", ["slug", "meta_title", "meta_description", "schema_markup", "hero_image_prompts"]),
        ("seo_risk_report", "Audit", "derived", "json", ["onpage_seo_brief", "body_content", "meta_title"]),
        ("factual_risk_report", "Audit", "derived", "json", ["service_data_json", "body_content", "disclaimer_block"]),
        ("link_gap_report", "Audit", "derived", "json", ["internal_link_plan", "internal_link_targets", "body_content"]),
        ("schema_validation_report", "Audit", "derived", "json", ["schema_markup", "schema_blueprint"]),
        ("brand_voice_report", "Audit", "derived", "json", ["brand_voice", "body_content", "social_caption_pack"]),
        ("conversion_readiness_report", "Audit", "derived", "json", ["conversion_brief", "call_to_action", "booking_steps"]),
        ("local_relevance_report", "Audit", "derived", "json", ["service_area_plan", "body_content", "location"]),
        ("accessibility_report", "Audit", "derived", "json", ["hero_image_alt", "body_content", "faq_section"]),
        ("editor_handoff_notes", "Audit", "derived", "markdown", ["quality_report", "qa_checklist", "publish_controls"]),
        ("qa_signoff_checklist", "Audit", "derived", "list", ["quality_report", "qa_checklist"]),
        ("cms_field_map", "Audit", "derived", "json", ["publish_manifest", "body_content", "meta_title", "meta_description"]),
        ("internal_link_bundle", "Audit", "derived", "json", ["internal_link_plan", "internal_link_targets", "body_content"]),
        ("asset_production_queue", "Audit", "derived", "json", ["image_asset_manifest", "video_asset_manifest"]),
        ("experiment_seed_pack", "Audit", "derived", "json", ["conversion_test_hypotheses", "cta_plan", "meta_title"]),
        ("revision_backlog", "Audit", "derived", "list", ["quality_report", "seo_risk_report", "factual_risk_report"]),
        ("approval_matrix", "Audit", "derived", "json", ["quality_report", "publish_controls", "compliance_requirements"]),
        ("release_notes", "Audit", "derived", "markdown", ["publish_manifest", "quality_report"]),
        ("deployment_checklist", "Audit", "derived", "list", ["publish_manifest", "cms_field_map", "asset_production_queue"]),
    ],
    7: [
        ("service_variant_pack", "Expansion", "derived", "json", ["body_content", "service_category", "repurposing_plan"]),
        ("neighborhood_variant_pack", "Expansion", "derived", "json", ["body_content", "location", "service_area_plan"]),
        ("city_variant_pack", "Expansion", "derived", "json", ["body_content", "service_radius", "service_area_plan"]),
        ("landing_page_cluster_plan", "Expansion", "derived", "json", ["semantic_keyword_clusters", "repurposing_plan"]),
        ("blog_support_plan", "Expansion", "derived", "json", ["question_clusters", "repurposing_opportunities"]),
        ("faq_support_plan", "Expansion", "derived", "json", ["faq_plan", "question_clusters"]),
        ("review_generation_plan", "Expansion", "derived", "json", ["review_request_copy", "review_highlights"]),
        ("seasonal_refresh_plan", "Expansion", "derived", "json", ["seasonality_notes", "seasonal_campaign_copy"]),
        ("experiment_backlog", "Expansion", "derived", "list", ["experiment_seed_pack", "conversion_test_hypotheses"]),
        ("localization_pack", "Expansion", "derived", "json", ["city_variant_pack", "neighborhood_variant_pack"]),
        ("sales_enablement_pack", "Expansion", "derived", "json", ["body_content", "comparison_table_markdown", "call_to_action"]),
        ("reporting_snapshot", "Expansion", "derived", "json", ["quality_report", "publish_manifest", "experiment_seed_pack"]),
    ],
})

LEVEL_START = {1: 1, 2: 101, 3: 201, 4: 301, 5: 401, 6: 501, 7: 601}
ALL_FIELDS = []
NAME_TO_ID = {}
for level, specs in LEVEL_SPECS.items():
    for idx, spec in enumerate(specs):
        field_id = f"L{level}-{LEVEL_START[level] + idx:03d}"
        NAME_TO_ID[spec[0]] = field_id
        ALL_FIELDS.append({"level": level, "spec": spec, "field_id": field_id})


def prompt_for(name: str, output_type: str, deps: list[str]) -> str:
    context = "\n".join(f"- {dep}: {{{{ {dep} }}}}" for dep in deps) or "- no dependencies"
    title = tidy(label(name).title())
    if name == "image_shot_plan":
        return (
            "Return a JSON object image shot plan for the local-service page.\n"
            "Include hero_scene, supporting_scenes, subject_details, environment_details, composition_rules, lighting_rules, branding_rules, and negative_prompt_logic.\n"
            "Every scene must be plausible for the service, location, and proof points.\n"
            "Context:\n"
            f"{context}"
        )
    if name == "video_shot_plan":
        return (
            "Return a JSON object video shot plan for a short local-service promo.\n"
            "Include opening_shot, mid_sequence, closing_shot, camera_direction, motion_rules, service_proof_cues, text_overlay_rules, and negative_prompt_logic.\n"
            "Keep shots physically filmable and consistent with the service context.\n"
            "Context:\n"
            f"{context}"
        )
    if name in {"hero_image_prompts", "supporting_image_prompts"}:
        return (
            f"Return a JSON array of production-ready {label(name)}.\n"
            "Each item must include the main subject, environment, composition, lens/camera angle, lighting, style cues, and a negative prompt clause.\n"
            "Avoid generic stock-photo phrasing and make every prompt specific to the local service context.\n"
            "Context:\n"
            f"{context}"
        )
    if name == "video_prompts":
        return (
            "Return a JSON array of production-ready video prompts.\n"
            "Each prompt must specify scene objective, subject, environment, camera motion, pacing, brand tone, and negative prompt logic.\n"
            "Context:\n"
            f"{context}"
        )
    if name == "image_prompt_pack_json":
        return (
            "Return a JSON object with keys hero_prompts, supporting_prompts, style_rules, negative_prompt_rules, text_handling_rules, and fallback_variants.\n"
            "This object must be directly usable as an image-generation prompt pack.\n"
            "Context:\n"
            f"{context}"
        )
    if name == "image_asset_manifest":
        return (
            "Return a JSON object image asset manifest with keys assets, alt_text_requirements, usage_slots, generation_notes, and quality_checks.\n"
            "Each asset must map to a page slot and prompt source.\n"
            "Context:\n"
            f"{context}"
        )
    if name == "video_asset_manifest":
        return (
            "Return a JSON object video asset manifest with keys assets, runtime_targets, usage_slots, edit_notes, and quality_checks.\n"
            "Each asset must map to a prompt source and publish slot.\n"
            "Context:\n"
            f"{context}"
        )
    if name == "asset_production_queue":
        return (
            "Return a JSON object production queue with keys image_jobs, video_jobs, blockers, dependencies, and release_order.\n"
            "Every queued item must be concrete, operational, and traceable to an asset manifest.\n"
            "Context:\n"
            f"{context}"
        )
    if name == "hero_image_alt":
        return (
            "Write concise, descriptive alt text for the hero image.\n"
            "Mention the service context and location naturally, avoid keyword stuffing, and keep it accessibility-ready.\n"
            "Context:\n"
            f"{context}"
        )
    if name == "short_video_script":
        return (
            "Return markdown for a short video script with hook, proof beat, service promise, and CTA.\n"
            "Make it match the shot plan and avoid generic influencer language.\n"
            "Context:\n"
            f"{context}"
        )
    if name == "thumbnail_text_options":
        return (
            "Return a JSON array of thumbnail text options.\n"
            "Each option must be 2-5 words, high-clarity, and visually usable on a service video thumbnail.\n"
            "Context:\n"
            f"{context}"
        )
    if name == "search_intent":
        return 'Classify "{{ keyword }}" intent for "{{ location }}". Return a JSON object with keys intent and why. Allowed intents: informational, transactional, commercial, local_service.\nContext:\n' + context
    if name == "meta_title":
        return f"Write the final meta title for {title}. Keep it under 60 characters.\nContext:\n{context}"
    if name == "meta_description":
        return f"Write the final meta description for {title}. Keep it under 160 characters.\nContext:\n{context}"
    if name == "slug":
        return f"Return only the slug for {title}. Use lowercase letters, numbers, and hyphens.\nContext:\n{context}"
    if name == "body_content":
        return f"Output full HTML for {title}. Build a local service page with more than 3000 words.\nContext:\n{context}"
    if name == "schema_markup":
        return f"Return a JSON object for final schema markup (JSON-LD) for {title}.\nContext:\n{context}"
    if name == "quality_report":
        return f"Return a JSON object quality report for {title} with release recommendation, strengths, and risks.\nContext:\n{context}"
    if name == "publish_manifest":
        return f"Return a JSON object publish manifest for {title} with slug, publish_ready, and assets.\nContext:\n{context}"
    if output_type == "json":
        return f"Return a JSON object for {title}. Use only the context below.\nContext:\n{context}"
    if output_type == "list":
        return f"Return a JSON array for {title}. Include at least 5 items and use only the context below.\nContext:\n{context}"
    if output_type == "html":
        return f"Output full HTML for {title} using only the context below.\nContext:\n{context}"
    if output_type == "markdown":
        return f"Return markdown for {title} using only the context below.\nContext:\n{context}"
    return f"Return plain text for {title} using only the context below.\nContext:\n{context}"


MICROCOPY_FIELDS = {
    "meta_title", "meta_description", "slug", "breadcrumb_label", "og_title", "og_description",
    "x_title", "x_description", "hero_headline", "hero_subheadline", "primary_cta_label",
    "secondary_cta_label", "emergency_callout_banner", "sms_followup_copy", "push_notification_copy",
}

LONGFORM_FIELDS = {
    "body_content", "faq_section", "hero_intro", "problem_summary_section", "service_process_section",
    "trust_proof_section", "pricing_section", "service_area_section", "why_choose_us_section",
    "objections_section", "closing_section",
}

HIGH_REASONING_SECTIONS = {"Strategy", "Planning", "Audit", "Expansion"}


def execution_profile_for(name: str, section: str, output_type: str, mode: str, level: int) -> dict:
    if mode == "input":
        return {
            "provider_id": None,
            "model_id": None,
            "modality": "text",
            "temperature": 0.0,
            "max_tokens": 100,
        }
    if name in MEDIA_PLAN_FIELDS:
        return {
            "provider_id": "openai",
            "model_id": "gpt-5",
            "modality": "text",
            "temperature": 0.15,
            "max_tokens": 1800,
        }
    if section == "Media" or name in ALL_MEDIA_FIELDS:
        return {
            "provider_id": "openai",
            "model_id": "gpt-4o",
            "modality": "text",
            "temperature": 0.25,
            "max_tokens": 1400,
        }
    if name in LONGFORM_FIELDS or output_type == "html":
        return {
            "provider_id": "openai",
            "model_id": "gpt-4o",
            "modality": "text",
            "temperature": 0.35,
            "max_tokens": 3600 if name == "body_content" else 1800,
        }
    if section in HIGH_REASONING_SECTIONS and output_type == "json":
        return {
            "provider_id": "openai",
            "model_id": "gpt-5",
            "modality": "text",
            "temperature": 0.1,
            "max_tokens": 1800,
        }
    if name in MICROCOPY_FIELDS or output_type == "list" or level >= 5:
        return {
            "provider_id": "openai",
            "model_id": "gpt-4o-mini",
            "modality": "text",
            "temperature": 0.2,
            "max_tokens": 900,
        }
    return {
        "provider_id": "openai",
        "model_id": "gpt-4o",
        "modality": "text",
        "temperature": 0.2,
        "max_tokens": 1400,
    }


def quality_requirements_for(name: str, output_type: str, section: str) -> list[str]:
    requirements = [
        "Use only supplied inputs and upstream field outputs.",
        "Stay aligned to the local-service conversion goal.",
    ]
    if section == "Media" or name in ALL_MEDIA_FIELDS:
        requirements.extend([
            "Make creative direction concrete enough for immediate production use.",
            "Specify subject, environment, composition, style, and exclusion logic where applicable.",
            "Keep outputs brand-safe, locality-aware, and consistent with service proof.",
        ])
    if output_type == "json":
        requirements.append("Return a valid structured object with stable keys.")
    if output_type == "list":
        requirements.append("Keep list items distinct, deduplicated, and downstream-usable.")
    if output_type in {"markdown", "html"}:
        requirements.append("Keep the writing publishable without placeholder language.")
    if name in MICROCOPY_FIELDS:
        requirements.append("Keep microcopy concise and channel-ready.")
    if section == "Audit":
        requirements.append("Surface concrete risks or state none explicitly.")
    return requirements


def failure_conditions_for(name: str, output_type: str) -> list[str]:
    failures = [
        "Invents facts not grounded in the provided context.",
        "Violates the declared output type contract.",
    ]
    if name in ALL_MEDIA_FIELDS or name in MEDIA_PLAN_FIELDS:
        failures.extend([
            "Omits key production details such as subject, scene, style, or exclusions.",
            "Uses generic stock imagery language without service-specific cues.",
        ])
    if output_type == "json":
        failures.append("Returns non-JSON or malformed JSON.")
    if output_type == "list":
        failures.append("Returns prose instead of a clean JSON array.")
    if name == "slug":
        failures.append("Returns characters outside lowercase letters, numbers, and hyphens.")
    if name == "meta_title":
        failures.append("Exceeds the metadata length constraint.")
    return failures


def system_contract_for(name: str, output_type: str, section: str) -> dict:
    objective = f"Produce {label(name)} for the local-service publishing system."
    must_do = [f"Use the contract for {label(name)}.", "Respect all upstream context and constraints."]
    must_not_do = ["Do not invent dependencies that are not in context.", "Do not change the output type contract."]
    if section == "Media" or name in ALL_MEDIA_FIELDS:
        objective = f"Produce production-ready {label(name)} for the local-service media system."
        must_do.extend([
            "Translate the upstream strategy into concrete creative direction.",
            "Carry forward brand safety, style rules, and negative prompt logic.",
        ])
        must_not_do.extend([
            "Do not return vague stock-photo language.",
            "Do not omit composition, environment, or exclusion details when the format requires them.",
        ])
    return {
        "objective": objective,
        "must_do": must_do,
        "must_not_do": must_not_do,
    }


def model_fallback_chain_for(model_id: str | None) -> list[str]:
    if model_id == "gpt-5":
        return ["gpt-4o", "gpt-4o-mini"]
    if model_id == "gpt-4o":
        return ["gpt-4o-mini"]
    if model_id == "gpt-4o-mini":
        return ["gpt-4o"]
    return []


def evaluation_policy_for(name: str, output_type: str, section: str, level: int) -> dict:
    rubric = ["contract_fidelity", "context_grounding", "downstream_utility"]
    if output_type in {"html", "markdown"}:
        rubric.append("publish_readiness")
    if output_type == "json":
        rubric.append("schema_validity")
    if name in MICROCOPY_FIELDS:
        rubric.append("brevity_and_clarity")
    if section == "Audit":
        rubric.append("risk_specificity")
    return {
        "policy_id": f"eval_{name}",
        "score_weights": {
            "contract_fidelity": 0.35,
            "context_grounding": 0.25,
            "downstream_utility": 0.2,
            "publish_readiness": 0.1 if output_type in {"html", "markdown"} else 0.0,
            "schema_validity": 0.1 if output_type == "json" else 0.0,
            "brevity_and_clarity": 0.1 if name in MICROCOPY_FIELDS else 0.0,
            "risk_specificity": 0.1 if section == "Audit" else 0.0,
        },
        "rubric": rubric,
        "minimum_pass_score": 0.72 if level <= 4 else 0.68,
    }


def build_field(entry: dict) -> dict:
    name, section, mode, output_type, *rest = entry["spec"]
    deps = rest[0] if rest else []
    execution_profile = execution_profile_for(name, section, output_type, mode, entry["level"])
    contract = system_contract_for(name, output_type, section)
    rules = []
    if mode == "input" and name in {"keyword", "location"}:
        rules = ["val_non_empty"]
    if output_type == "json":
        rules = ["val_json"] if name != "search_intent" else ["val_json", "val_intent_enum"]
    if output_type == "list":
        rules = ["val_list_min_3"]
    if name == "meta_title":
        rules = ["val_max_chars_60"]
    if name == "meta_description":
        rules = ["val_max_chars_160"]
    if name == "slug":
        rules = ["val_slug_pattern"]
    if name == "body_content":
        rules = ["val_html_valid", "val_min_3000"]
    if name in {"hero_image_prompts", "supporting_image_prompts", "video_prompts", "thumbnail_text_options"}:
        rules = ["val_list_min_3"]
    return {
        "field_id": entry["field_id"],
        "field_name": name,
        "section": section,
        "field_mode": mode,
        "waterfall_level": entry["level"],
        "depends_on": [NAME_TO_ID[d] for d in deps],
        "execution_policy": "manual_override_allowed" if mode == "input" else "run_once",
        "system_instruction": {
            "objective": contract["objective"],
            "must_do": contract["must_do"],
            "must_not_do": contract["must_not_do"],
            "quality_requirements": quality_requirements_for(name, output_type, section),
            "failure_conditions": failure_conditions_for(name, output_type),
            "decision_rules": {
                "model_fallback_chain": model_fallback_chain_for(execution_profile["model_id"]),
                "evaluation_policy": evaluation_policy_for(name, output_type, section, entry["level"]),
            },
        },
        "dynamic_prompt": f"{{{{ {name} }}}}" if mode == "input" else prompt_for(name, output_type, deps),
        "execution_config": execution_profile,
        "validation_rule_ids": rules,
        "output_type": output_type,
    }


FIELDS = [build_field(entry) for entry in ALL_FIELDS]
ID_TO_NAME = {field["field_id"]: field["field_name"] for field in FIELDS}
ALL_IDS = [field["field_id"] for field in FIELDS]
MEDIA_NAMES = ALL_MEDIA_FIELDS | MEDIA_PLAN_FIELDS
REPURPOSE_NAMES = {"faq_section", "review_quote_block", "phone_script_snippet", "email_capture_offer", "social_excerpt", "social_caption_pack", "short_video_script", "email_subject_lines", "email_preview_lines", "ad_headline_options", "ad_description_options", "gmb_post_copy", "review_request_copy", "sms_followup_copy", "push_notification_copy", "faq_social_cards", "quote_card_copy", "carousel_slide_copy", "newsletter_blurb", "remarketing_copy", "referral_program_copy", "lead_magnet_copy", "comparison_ad_copy", "seasonal_campaign_copy", "experiment_seed_pack", "service_variant_pack", "neighborhood_variant_pack", "city_variant_pack", "landing_page_cluster_plan", "blog_support_plan", "faq_support_plan", "review_generation_plan", "seasonal_refresh_plan", "experiment_backlog", "localization_pack", "sales_enablement_pack", "reporting_snapshot"}
AUDIT_NAMES = {field["field_name"] for field in FIELDS if field["waterfall_level"] >= 6}
TEMPLATES = {
    "local_service": {
        "template_name": "Local Service Full Stack",
        "description": "Full local service operating system with all strategy, publish, media, audit, and expansion fields.",
        "entity_type": "service_page",
        "field_ids": ALL_IDS,
    },
    "local_service_publish_core": {
        "template_name": "Local Service Publish Core",
        "description": "Core publishing chain for page generation, metadata, schema, and release controls.",
        "entity_type": "service_page",
        "field_ids": [field["field_id"] for field in FIELDS if field["waterfall_level"] <= 4 or field["field_name"] in {"quality_report", "publish_manifest", "cms_field_map", "deployment_checklist"}],
    },
    "local_service_media_pack": {
        "template_name": "Local Service Media Pack",
        "description": "Media, distribution, and creative asset pack fed by the local service page chain.",
        "entity_type": "service_page_media",
        "field_ids": [field["field_id"] for field in FIELDS if field["waterfall_level"] <= 3 or field["field_name"] in MEDIA_NAMES | {"meta_title", "meta_description", "body_content", "call_to_action"}],
    },
    "local_service_repurpose_pack": {
        "template_name": "Local Service Repurpose Pack",
        "description": "Repurposing, support content, distribution, and experiment seed package.",
        "entity_type": "service_page_repurpose",
        "field_ids": [field["field_id"] for field in FIELDS if field["waterfall_level"] <= 3 or field["field_name"] in REPURPOSE_NAMES | {"meta_title", "meta_description", "body_content", "call_to_action"}],
    },
    "local_service_audit_pack": {
        "template_name": "Local Service Audit Pack",
        "description": "Review, QA, deployment, and expansion control package for completed page outputs.",
        "entity_type": "service_page_audit",
        "field_ids": [field["field_id"] for field in FIELDS if field["field_name"] in AUDIT_NAMES | {"meta_title", "meta_description", "slug", "body_content", "schema_markup", "hero_image_prompts", "supporting_image_prompts", "social_excerpt", "video_prompts"}],
    },
}

CITY_PAGE_EXCLUDES = {
    "podcast_snippet_angles", "webinar_outline", "newsletter_blurb", "comparison_ad_copy",
    "seasonal_campaign_copy", "referral_program_copy", "lead_magnet_copy", "faq_support_plan",
    "blog_support_plan", "review_generation_plan", "seasonal_refresh_plan", "experiment_backlog",
    "localization_pack", "sales_enablement_pack", "reporting_snapshot", "service_variant_pack",
    "neighborhood_variant_pack", "city_variant_pack", "landing_page_cluster_plan", "review_request_copy",
    "push_notification_copy", "remarketing_copy", "comparison_table_markdown", "comparison_plan",
}

EMERGENCY_PAGE_EXCLUDES = {
    "comparison_table_markdown", "comparison_plan", "podcast_snippet_angles", "webinar_outline",
    "newsletter_blurb", "lead_magnet_copy", "referral_program_copy", "comparison_ad_copy",
    "seasonal_campaign_copy", "blog_support_plan", "faq_support_plan", "review_generation_plan",
    "seasonal_refresh_plan", "experiment_backlog", "localization_pack", "sales_enablement_pack",
    "reporting_snapshot", "service_variant_pack", "neighborhood_variant_pack", "city_variant_pack",
    "landing_page_cluster_plan", "brand_story_block", "author_bio_block", "maintenance_plan_block",
    "financing_options_block", "newsletter_blurb", "podcast_snippet_angles", "review_request_copy",
}

COMPARISON_PAGE_EXCLUDES = {
    "emergency_callout_banner", "emergency_section", "podcast_snippet_angles", "webinar_outline",
    "newsletter_blurb", "lead_magnet_copy", "referral_program_copy", "seasonal_campaign_copy",
    "push_notification_copy", "sms_followup_copy", "faq_support_plan", "review_generation_plan",
    "seasonal_refresh_plan", "experiment_backlog", "localization_pack", "reporting_snapshot",
    "service_variant_pack", "neighborhood_variant_pack", "city_variant_pack", "landing_page_cluster_plan",
    "blog_support_plan", "review_request_copy", "phone_script_snippet", "maintenance_plan_block",
}

FAQ_HUB_EXCLUDES = {
    "comparison_table_markdown", "comparison_plan", "pricing_section", "financing_options_block",
    "maintenance_plan_block", "brand_story_block", "author_bio_block", "podcast_snippet_angles",
    "webinar_outline", "newsletter_blurb", "referral_program_copy", "comparison_ad_copy",
    "seasonal_campaign_copy", "review_request_copy", "sms_followup_copy", "push_notification_copy",
    "remarketing_copy", "service_variant_pack", "neighborhood_variant_pack", "city_variant_pack",
    "landing_page_cluster_plan", "blog_support_plan", "review_generation_plan", "seasonal_refresh_plan",
    "experiment_backlog", "localization_pack", "sales_enablement_pack", "reporting_snapshot",
    "video_asset_manifest", "image_asset_manifest", "asset_production_queue", "deployment_checklist",
}

REVIEW_PAGE_EXCLUDES = {
    "comparison_table_markdown", "comparison_plan", "podcast_snippet_angles", "webinar_outline",
    "newsletter_blurb", "comparison_ad_copy", "seasonal_campaign_copy", "lead_magnet_copy",
    "faq_support_plan", "blog_support_plan", "seasonal_refresh_plan", "experiment_backlog",
    "localization_pack", "sales_enablement_pack", "reporting_snapshot", "service_variant_pack",
    "neighborhood_variant_pack", "city_variant_pack", "landing_page_cluster_plan", "pricing_plan",
    "pricing_section", "financing_options_block", "maintenance_plan_block", "internal_link_bundle",
    "schema_validation_report", "service_schema_source", "video_asset_manifest", "webinar_outline",
    "podcast_snippet_angles", "comparison_ad_copy",
}

TEMPLATES.update({
    "local_service_city_page": {
        "template_name": "Local Service City Page",
        "description": "High-depth city page family with publish, local relevance, media, QA, and grouped execution packs.",
        "entity_type": "service_city_page",
        "field_ids": [field["field_id"] for field in FIELDS if field["field_name"] not in CITY_PAGE_EXCLUDES],
    },
    "local_service_emergency_page": {
        "template_name": "Local Service Emergency Page",
        "description": "High-depth emergency landing page family tuned for urgent conversion paths and fast release.",
        "entity_type": "service_emergency_page",
        "field_ids": [field["field_id"] for field in FIELDS if field["field_name"] not in EMERGENCY_PAGE_EXCLUDES],
    },
    "local_service_comparison_page": {
        "template_name": "Local Service Comparison Page",
        "description": "High-depth competitor and alternative comparison page family using the same grouped-flow contract.",
        "entity_type": "service_comparison_page",
        "field_ids": [field["field_id"] for field in FIELDS if field["field_name"] not in COMPARISON_PAGE_EXCLUDES],
    },
    "local_service_faq_hub": {
        "template_name": "Local Service FAQ Hub",
        "description": "High-depth FAQ and objection-handling hub family with publish, schema, and audit controls.",
        "entity_type": "service_faq_hub",
        "field_ids": [field["field_id"] for field in FIELDS if field["field_name"] not in FAQ_HUB_EXCLUDES],
    },
    "local_service_review_page": {
        "template_name": "Local Service Review Page",
        "description": "High-depth review and proof-led page family for trust-first local-service publishing.",
        "entity_type": "service_review_page",
        "field_ids": [field["field_id"] for field in FIELDS if field["field_name"] not in REVIEW_PAGE_EXCLUDES],
    },
})

EXECUTION_GROUPS = {
    "strategy_support_pack": {
        "leader": "competitor_gaps",
        "members": [
            "competitor_gaps",
            "audience_pain_points",
            "local_proof_points",
            "faq_candidates",
            "offer_differentiators",
            "urgency_triggers",
            "trust_signal_inventory",
            "local_serp_features",
            "compliance_topics",
            "voice_guardrails",
            "repurposing_opportunities",
        ],
        "shared_objective": "Generate compact strategy-support outputs in one pass from the available source inputs and research context.",
        "shared_must_do": [
            "Return one value for every requested field key.",
            "Keep each list focused and practically reusable by downstream fields.",
            "Base every item only on the supplied context and prior outputs.",
        ],
        "shared_must_not_do": [
            "Do not skip keys.",
            "Do not add extra top-level keys.",
            "Do not invent evidence outside the provided inputs.",
        ],
    },
    "meta_pack": {
        "leader": "meta_title",
        "members": ["meta_title", "meta_description", "slug", "breadcrumb_label"],
        "shared_objective": "Generate the core metadata pack for publishing in one structured response.",
        "shared_must_do": [
            "Keep title and description publish-ready.",
            "Keep the slug clean and URL-safe.",
            "Keep the breadcrumb concise and aligned to the offer.",
        ],
        "shared_must_not_do": [
            "Do not exceed metadata constraints.",
            "Do not return prose outside the JSON object.",
        ],
    },
    "social_meta_pack": {
        "leader": "og_title",
        "members": ["og_title", "og_description", "x_title", "x_description"],
        "shared_objective": "Generate social metadata variants from the finalized page metadata.",
        "shared_must_do": [
            "Keep social titles and descriptions aligned with the publish metadata.",
            "Return concise channel-ready variants.",
        ],
        "shared_must_not_do": [
            "Do not create conflicting channel messages.",
            "Do not add extra commentary.",
        ],
    },
    "cta_pack": {
        "leader": "call_to_action",
        "members": ["call_to_action", "primary_cta_label", "secondary_cta_label", "emergency_callout_banner"],
        "shared_objective": "Generate the primary call-to-action microcopy pack in one pass.",
        "shared_must_do": [
            "Keep the CTA set consistent and action-oriented.",
            "Match urgency where supported by the context.",
        ],
        "shared_must_not_do": [
            "Do not use vague filler language.",
            "Do not create conflicting CTA intent.",
        ],
    },
    "distribution_copy_pack": {
        "leader": "email_subject_lines",
        "members": ["email_subject_lines", "email_preview_lines", "ad_headline_options", "ad_description_options"],
        "shared_objective": "Generate short-form distribution copy variants in one structured response.",
        "shared_must_do": [
            "Keep channel copy distinct but strategically aligned.",
            "Provide reusable, concise options for each field.",
        ],
        "shared_must_not_do": [
            "Do not repeat the same line across every field.",
            "Do not drift away from the page positioning.",
        ],
    },
    "audit_release_pack": {
        "leader": "quality_report",
        "members": ["quality_report", "publish_manifest", "seo_risk_report"],
        "shared_objective": "Assess release readiness and package the core release outputs together.",
        "shared_must_do": [
            "Keep audit findings tied to the generated page outputs.",
            "Make release readiness explicit.",
        ],
        "shared_must_not_do": [
            "Do not omit required audit keys.",
            "Do not return free-form text outside the object schema.",
        ],
    },
    "planning_core_pack": {
        "leader": "schema_blueprint",
        "members": ["schema_blueprint", "conversion_brief", "heading_plan", "section_word_budgets"],
        "shared_objective": "Generate the core planning support pack in one structured response.",
        "shared_must_do": [
            "Keep each planning output downstream-usable.",
            "Preserve the distinct role of each planning field.",
        ],
        "shared_must_not_do": [
            "Do not merge planning keys together.",
            "Do not skip any required field output.",
        ],
    },
    "planning_support_pack": {
        "leader": "internal_link_plan",
        "members": ["internal_link_plan", "trust_module_plan", "media_plan", "proof_plan", "comparison_plan", "service_process_plan", "pricing_plan", "local_angle_plan", "audience_segment_plan", "voice_application_plan", "review_quote_plan", "service_area_plan"],
        "shared_objective": "Generate the planning support pack for downstream page section production in one pass.",
        "shared_must_do": [
            "Keep each planning object practical and implementable.",
            "Use prior outputs consistently across the whole pack.",
        ],
        "shared_must_not_do": [
            "Do not collapse outputs into a single generic plan.",
            "Do not invent missing evidence.",
        ],
    },
    "publish_primary_sections_pack": {
        "leader": "hero_intro",
        "members": ["hero_intro", "problem_summary_section", "service_process_section", "trust_proof_section", "pricing_section", "emergency_section", "service_area_section", "why_choose_us_section", "objections_section", "sidebar_summary"],
        "shared_objective": "Generate the primary publish sections together so the page voice and structure stay consistent.",
        "shared_must_do": [
            "Keep each section distinct but tonally aligned.",
            "Write each output as ready-to-use section copy.",
        ],
        "shared_must_not_do": [
            "Do not duplicate the same paragraph across sections.",
            "Do not return one combined article block.",
        ],
    },
    "publish_secondary_sections_pack": {
        "leader": "review_quote_block",
        "members": ["review_quote_block", "faq_intro", "closing_section", "usp_strip", "benefits_grid", "service_checklist", "comparison_table_markdown", "local_case_study", "booking_steps", "guarantee_block", "compliance_block", "technical_detail_block", "customer_fit_section", "not_a_fit_section", "time_to_complete_section", "aftercare_section", "availability_block", "phone_script_snippet", "email_capture_offer", "map_embed_note", "appointment_expectations", "financing_options_block", "maintenance_plan_block", "brand_story_block", "author_bio_block", "disclaimer_block"],
        "shared_objective": "Generate the secondary publish-support sections and microcontent as one coordinated pack.",
        "shared_must_do": [
            "Keep each output independently usable.",
            "Align detail level and tone across the full pack.",
        ],
        "shared_must_not_do": [
            "Do not blur section boundaries.",
            "Do not omit operational or compliance context where needed.",
        ],
    },
    "hero_headline_pack": {
        "leader": "hero_subheadline",
        "members": ["hero_subheadline", "hero_headline"],
        "shared_objective": "Generate the hero headline pair together so the top-of-page message is coordinated.",
        "shared_must_do": [
            "Keep the headline and subheadline complementary.",
            "Keep both outputs concise and publishable.",
        ],
        "shared_must_not_do": [
            "Do not repeat the same line twice.",
            "Do not drift away from the hero message.",
        ],
    },
    "media_prompt_pack": {
        "leader": "hero_image_prompts",
        "members": ["hero_image_prompts", "supporting_image_prompts", "video_prompts"],
        "shared_objective": "Generate the primary media prompt pack for image and video production together.",
        "shared_must_do": [
            "Keep prompts visually coherent with the page positioning.",
            "Differentiate hero, supporting, and video outputs appropriately.",
        ],
        "shared_must_not_do": [
            "Do not produce identical prompt sets for every medium.",
            "Do not introduce off-brand imagery.",
        ],
    },
    "distribution_support_pack": {
        "leader": "gmb_post_copy",
        "members": ["gmb_post_copy", "review_request_copy", "quote_card_copy", "remarketing_copy", "referral_program_copy", "lead_magnet_copy", "comparison_ad_copy", "seasonal_campaign_copy"],
        "shared_objective": "Generate the secondary distribution and follow-up copy pack together.",
        "shared_must_do": [
            "Keep the copy reusable across channels while preserving channel context.",
            "Stay aligned to the page offer and trust signals.",
        ],
        "shared_must_not_do": [
            "Do not use one generic message for every channel.",
            "Do not lose the local-service framing.",
        ],
    },
    "asset_brief_pack": {
        "leader": "faq_social_cards",
        "members": ["faq_social_cards", "carousel_slide_copy", "infographic_brief", "webinar_outline"],
        "shared_objective": "Generate multi-format asset briefs together as one structured creative pack.",
        "shared_must_do": [
            "Keep every asset brief tied to the page message.",
            "Return machine-usable structured outputs.",
        ],
        "shared_must_not_do": [
            "Do not output prose outside the structured keys.",
            "Do not collapse distinct asset formats together.",
        ],
    },
    "audit_validation_pack": {
        "leader": "factual_risk_report",
        "members": ["factual_risk_report", "link_gap_report", "schema_validation_report", "brand_voice_report", "conversion_readiness_report", "local_relevance_report", "accessibility_report"],
        "shared_objective": "Generate the validation and audit reports together from the finalized publish outputs.",
        "shared_must_do": [
            "Keep each report tied to its audit area.",
            "Surface concrete risks or explicitly state none.",
        ],
        "shared_must_not_do": [
            "Do not merge all audit concerns into one report.",
            "Do not omit audit keys.",
        ],
    },
    "audit_delivery_pack": {
        "leader": "cms_field_map",
        "members": ["cms_field_map", "internal_link_bundle", "asset_production_queue", "approval_matrix"],
        "shared_objective": "Generate the delivery and handoff package for implementation teams in one response.",
        "shared_must_do": [
            "Keep outputs implementation-oriented.",
            "Preserve the distinction between CMS mapping, links, assets, and approvals.",
        ],
        "shared_must_not_do": [
            "Do not return hand-wavy delivery notes.",
            "Do not mix asset and CMS concerns together.",
        ],
    },
    "expansion_strategy_pack": {
        "leader": "service_variant_pack",
        "members": ["service_variant_pack", "neighborhood_variant_pack", "city_variant_pack", "landing_page_cluster_plan", "blog_support_plan", "faq_support_plan", "review_generation_plan", "seasonal_refresh_plan", "sales_enablement_pack"],
        "shared_objective": "Generate the post-publish expansion strategy pack for variants, support content, and enablement.",
        "shared_must_do": [
            "Keep every expansion output directly reusable.",
            "Preserve distinct scopes for variants, support content, and enablement.",
        ],
        "shared_must_not_do": [
            "Do not blend all expansion outputs into one plan.",
            "Do not ignore locality and service constraints.",
        ],
    },
}


def schema_for_output_type(output_type: str) -> dict:
    if output_type in {"string", "text", "html", "markdown", "url"}:
        return {"type": "string"}
    if output_type == "list":
        return {"type": "array", "items": {"type": "string"}}
    if output_type == "json":
        return {"type": "object", "additionalProperties": True}
    return {"type": "string"}


def build_group_prompt(group_name: str, member_fields: list[dict]) -> str:
    member_keys = ", ".join(field["field_name"] for field in member_fields)
    dependency_names = sorted({ID_TO_NAME[dep_id] for field in member_fields for dep_id in field["depends_on"] if dep_id in ID_TO_NAME})
    context_lines = "\n".join(f"- {name}: {{{{ {name} }}}}" for name in dependency_names) or "- no dependencies"
    requirements = "\n".join(
        f"- {field['field_name']}: return {field['output_type']} for {label(field['field_name'])}"
        for field in member_fields
    )
    return (
        f"Generate the execution group {group_name} as a single JSON object.\n"
        f"Return exactly these keys: {member_keys}.\n"
        "Each key must match its output contract.\n"
        "Field requirements:\n"
        f"{requirements}\n"
        "Context:\n"
        f"{context_lines}"
    )


def apply_execution_groups() -> None:
    by_name = {field["field_name"]: field for field in FIELDS}
    for group_id, config in EXECUTION_GROUPS.items():
        member_fields = [by_name[name] for name in config["members"]]
        member_ids = [field["field_id"] for field in member_fields]
        leader_id = by_name[config["leader"]]["field_id"]
        group_schema = {
            "type": "object",
            "additionalProperties": False,
            "required": [field["field_name"] for field in member_fields],
            "properties": {
                field["field_name"]: schema_for_output_type(field["output_type"])
                for field in member_fields
            },
        }
        shared_prompt = build_group_prompt(group_id, member_fields)
        for field in member_fields:
            field["execution_policy"] = "grouped_structured_output"
            field["system_instruction"]["decision_rules"]["execution_group"] = {
                "group_id": group_id,
                "leader_field_id": leader_id,
                "member_field_ids": member_ids,
                "output_key": field["field_name"],
                "mode": "structured_object",
                "shared_objective": config["shared_objective"],
                "shared_must_do": config["shared_must_do"],
                "shared_must_not_do": config["shared_must_not_do"],
                "shared_prompt_template": shared_prompt,
            }
            field["json_schema"] = group_schema if field["field_id"] == leader_id else None
            if field["field_id"] == leader_id:
                field["execution_config"]["max_tokens"] = max(field["execution_config"]["max_tokens"], max(1600, 220 * len(member_fields)))


apply_execution_groups()

def render_id_array(field_ids: list[str]) -> str:
    lines = []
    for i in range(0, len(field_ids), 8):
        suffix = "," if i + 8 < len(field_ids) else ""
        lines.append("    " + ",".join(f"'{field_id}'" for field_id in field_ids[i : i + 8]) + suffix)
    return "\n".join(lines)


def render_template_sql(template_key: str, config: dict) -> str:
    return (
        "INSERT INTO content_type_templates (\n"
        "  template_key, template_name, description, entity_type, default_runtime_context, default_field_ids, compile_config_json, is_active\n"
        ") VALUES (\n"
        f"  '{template_key}',\n"
        f"  '{config['template_name']}',\n"
        f"  '{config['description']}',\n"
        f"  '{config['entity_type']}',\n"
        "  '{\"site_base_url\":\"https://example.com\"}',\n"
        "  ARRAY[\n"
        f"{render_id_array(config['field_ids'])}\n"
        "  ],\n"
        "  '{\"include_graph\":true,\"emit_manifest\":true}',\n"
        "  true\n"
        ")\n"
        "ON CONFLICT (template_key) DO NOTHING;"
    )


def replace_template_blocks(seeds_text: str) -> str:
    start = seeds_text.index("INSERT INTO content_type_templates (")
    end = seeds_text.index("INSERT INTO field_library (")
    template_sql = "\n\n".join(render_template_sql(template_key, config) for template_key, config in TEMPLATES.items())
    return seeds_text[:start] + template_sql + "\n\n" + seeds_text[end:]


def write_markdown_docs() -> None:
    rows = ["# Field Library Full Map", "", f"Expanded local-service field library now includes **{len(FIELDS)} fields** across 7 levels and 5 templates.", ""]
    for level in sorted(LEVEL_SPECS):
        level_fields = [field for field in FIELDS if field["waterfall_level"] == level]
        rows.extend([f"## Level {level}", "", "| Field ID | Field Name | Section | Output | Execution Group | Dependencies |", "|---|---|---|---|---|---|"])
        for field in level_fields:
            deps = ", ".join(field["depends_on"]) if field["depends_on"] else "-"
            execution_group = field["system_instruction"].get("decision_rules", {}).get("execution_group", {}).get("group_id", "-")
            rows.append(f"| `{field['field_id']}` | `{field['field_name']}` | `{field['section']}` | `{field['output_type']}` | `{execution_group}` | {deps} |")
        rows.append("")
    FULL_MAP_PATH.write_text("\n".join(rows), encoding="utf-8")

    catalog = ["# Template Catalog", "", "| Template Key | Field Count | Purpose |", "|---|---:|---|"]
    for template_key, config in TEMPLATES.items():
        catalog.append(f"| `{template_key}` | {len(config['field_ids'])} | {config['description']} |")
    TEMPLATE_CATALOG_PATH.write_text("\n".join(catalog) + "\n", encoding="utf-8")

    guide = ["# Field Library Level Guide", "", "## Level meanings", "", "- `L1`: operator-provided inputs and source facts", "- `L2`: strategy normalization and research synthesis", "- `L3`: planning, orchestration, and publish controls", "- `L4`: page outputs, metadata, schema, and reusable content modules", "- `L5`: media, social, ads, and distribution assets", "- `L6`: QA, handoff, release, and deployment controls", "- `L7`: expansion, experiments, localization, and reporting packs", "", "## Current counts", ""]
    guide.extend([f"- `Level {level}`: {len([field for field in FIELDS if field['waterfall_level'] == level])} fields" for level in sorted(LEVEL_SPECS)])
    guide.extend([
        "",
        "## Grouped execution packs",
        "",
        *[f"- `{group_id}`: {', '.join(config['members'])}" for group_id, config in EXECUTION_GROUPS.items()],
        "",
        "Use `pnpm db:import-full-field-library` then `pnpm db:validate-field-library` to load and verify the generated contract.",
        ""
    ])
    LEVEL_GUIDE_PATH.write_text("\n".join(guide), encoding="utf-8")

    execution_catalog = [
        "# Execution Group Catalog",
        "",
        f"Grouped execution currently defines **{len(EXECUTION_GROUPS)} execution packs** for shared system instructions and structured multi-field generation.",
        "",
        "| Group ID | Leader | Field Count | Members |",
        "|---|---|---:|---|",
    ]
    for group_id, config in EXECUTION_GROUPS.items():
        execution_catalog.append(
            f"| `{group_id}` | `{config['leader']}` | {len(config['members'])} | {', '.join(f'`{member}`' for member in config['members'])} |"
        )
    EXECUTION_GROUP_CATALOG_PATH.write_text("\n".join(execution_catalog) + "\n", encoding="utf-8")

    template_matrix = [
        "# Template Family Matrix",
        "",
        f"The generator now emits **{len(TEMPLATES)} template families** on top of the shared 192-field grouped execution graph.",
        "",
        "| Template Key | Entity Type | Field Count | Purpose |",
        "|---|---|---:|---|",
    ]
    for template_key, config in TEMPLATES.items():
        template_matrix.append(
            f"| `{template_key}` | `{config['entity_type']}` | {len(config['field_ids'])} | {config['description']} |"
        )
    TEMPLATE_FAMILY_MATRIX_PATH.write_text("\n".join(template_matrix) + "\n", encoding="utf-8")

    model_rows = [
        "# Model Policy Matrix",
        "",
        "Generated field policies now assign model choice, temperature, and token budget by field role.",
        "",
        "| Field ID | Field Name | Section | Model | Temperature | Max Tokens |",
        "|---|---|---|---|---:|---:|",
    ]
    for field in FIELDS:
        config = field["execution_config"]
        model_rows.append(
            f"| `{field['field_id']}` | `{field['field_name']}` | `{field['section']}` | `{config['model_id'] or '-'}` | {config['temperature']} | {config['max_tokens']} |"
        )
    MODEL_POLICY_MATRIX_PATH.write_text("\n".join(model_rows) + "\n", encoding="utf-8")

    evaluation_rows = [
        "# Evaluation Policy Matrix",
        "",
        "Each generated field now carries a reusable evaluation policy for prompt and output quality checks.",
        "",
        "| Field ID | Field Name | Policy ID | Min Pass Score | Rubric |",
        "|---|---|---|---:|---|",
    ]
    for field in FIELDS:
        policy = field["system_instruction"]["decision_rules"]["evaluation_policy"]
        evaluation_rows.append(
            f"| `{field['field_id']}` | `{field['field_name']}` | `{policy['policy_id']}` | {policy['minimum_pass_score']} | {', '.join(policy['rubric'])} |"
        )
    EVALUATION_POLICY_MATRIX_PATH.write_text("\n".join(evaluation_rows) + "\n", encoding="utf-8")


def write_support_files() -> None:
    IMPORT_README.write_text("# Imports\n\n`complete_waterfall_field_library.json` is the generated source file for the expanded local-service library (192 fields).\n\nRegenerate it with:\n\n```powershell\npython scripts/generate_local_service_library.py\n```\n\nThen run:\n\n```powershell\npnpm db:init\npnpm db:seed\npnpm db:import-full-field-library\npnpm db:validate-field-library\n```\n", encoding="utf-8")
    FIXTURES_README.write_text("# Fixtures\n\n`full_local_service_job.json` is the full input fixture aligned to the expanded local-service template.\n", encoding="utf-8")
    EXPORTS_README.write_text("# Exports\n\n`field_library_inventory.json` records the generated field and template counts for reuse by engineers or other LLMs.\n\n`execution_group_inventory.json` records the grouped execution packs, leaders, and member fields.\n\n`template_family_inventory.json` records the expanded template families and their field counts.\n\n`model_policy_inventory.json` records model assignment, temperature, and token policy by field.\n\n`evaluation_policy_inventory.json` records pass-score thresholds and rubrics by field.\n", encoding="utf-8")


def write_examples() -> None:
    job = {
        "content_type": "local_service",
        "keyword": "boiler repair",
        "location": "Kensington, London",
        "service_data_json": {"service_name": "Boiler Repair", "hours": "24/7", "coverage": ["Kensington", "Chelsea", "Westminster"], "guarantees": ["Gas Safe engineer", "Clear pricing approval", "Emergency callout support"], "response_time": "Same day for urgent faults", "contact_number": "0207 123 4567"},
        "persona_profile": "Senior Gas Safe engineer with 15 years of residential boiler repair experience in central London properties.",
        "audience_profile": "Affluent homeowners and property managers who want fast resolution, clear communication, and confidence in workmanship.",
        "brand_voice": "Professional, plainspoken, technically reassuring, and local-first.",
        "site_base_url": "https://example.com",
        "primary_offer": "Emergency and scheduled boiler repair",
        "service_category": "Heating and boiler services",
        "price_positioning": "Mid-premium with upfront diagnostic approval",
        "service_radius": "Central London within a 7-mile radius",
        "compliance_requirements": "- Gas Safe only\n- No unsafe guarantees\n- Keep claims factual",
        "review_highlights": "- Fast response\n- Clear explanations\n- Respectful engineers",
        "seasonality_notes": "- Winter demand spikes\n- Frozen mornings increase emergency calls",
        "offer_constraints": "- No fixed quote before diagnostics\n- Parts availability varies by boiler model",
        "competitor_examples": "- Large franchise with slow response\n- Low-cost independents with weak guarantees",
    }
    text = json.dumps(job, indent=2) + "\n"
    SAMPLE_JOB_PATH.write_text(text, encoding="utf-8")
    FULL_JOB_PATH.write_text(text, encoding="utf-8")
    FIXTURE_JOB_PATH.write_text(text, encoding="utf-8")

def main() -> None:
    IMPORT_PATH.write_text(json.dumps(FIELDS, indent=2) + "\n", encoding="utf-8")
    write_markdown_docs()
    write_support_files()
    write_examples()
    INVENTORY_PATH.write_text(json.dumps({"field_count": len(FIELDS), "template_count": len(TEMPLATES), "level_counts": {f"level_{level}": len([field for field in FIELDS if field['waterfall_level'] == level]) for level in LEVEL_SPECS}, "templates": {key: {"field_count": len(value['field_ids'])} for key, value in TEMPLATES.items()}}, indent=2) + "\n", encoding="utf-8")
    EXECUTION_GROUP_INVENTORY_PATH.write_text(
        json.dumps(
            {
                "execution_group_count": len(EXECUTION_GROUPS),
                "groups": {
                    group_id: {
                        "leader": config["leader"],
                        "field_count": len(config["members"]),
                        "members": config["members"],
                    }
                    for group_id, config in EXECUTION_GROUPS.items()
                },
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    TEMPLATE_FAMILY_INVENTORY_PATH.write_text(
        json.dumps(
            {
                "template_count": len(TEMPLATES),
                "templates": {
                    template_key: {
                        "entity_type": config["entity_type"],
                        "field_count": len(config["field_ids"]),
                        "description": config["description"],
                    }
                    for template_key, config in TEMPLATES.items()
                },
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    MODEL_POLICY_INVENTORY_PATH.write_text(
        json.dumps(
            {
                "model_counts": {
                    model_id: len([field for field in FIELDS if field["execution_config"]["model_id"] == model_id])
                    for model_id in sorted({field["execution_config"]["model_id"] for field in FIELDS if field["execution_config"]["model_id"]})
                },
                "fields": {
                    field["field_id"]: {
                        "field_name": field["field_name"],
                        "section": field["section"],
                        "model_id": field["execution_config"]["model_id"],
                        "temperature": field["execution_config"]["temperature"],
                        "max_tokens": field["execution_config"]["max_tokens"],
                    }
                    for field in FIELDS
                },
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    EVALUATION_POLICY_INVENTORY_PATH.write_text(
        json.dumps(
            {
                "fields": {
                    field["field_id"]: field["system_instruction"]["decision_rules"]["evaluation_policy"]
                    for field in FIELDS
                }
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    SEEDS_PATH.write_text(replace_template_blocks(SEEDS_PATH.read_text(encoding="utf-8")), encoding="utf-8")
    print(json.dumps({"field_count": len(FIELDS), "template_count": len(TEMPLATES), "execution_group_count": len(EXECUTION_GROUPS)}, indent=2))


if __name__ == "__main__":
    main()
