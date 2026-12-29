## Coverage per stage
| stage | in spec | with contract | percent | without contract |
|---|---|---|---|---|
| L1 | 10 | 10 | 100.0% | - |
| L2 | 6 | 6 | 100.0% | - |
| L3 | 5 | 5 | 100.0% | - |
| L4 | 14 | 14 | 100.0% | - |
| L5 | 14 | 14 | 100.0% | - |
| L6 | 7 | 7 | 100.0% | - |
| L7 | 4 | 4 | 100.0% | - |
| TOTAL | 60 | 60 | 100.0% |  |

## Legacy references in columns without a contract
0 tokens (0 in dynamic_prompt, 0 in system_instruction) across 0 columns

## Data flow
277 contracted outputs; 193 unread with all downstream contracted; 0 unread with downstream pending; 6 dangling reads
  unread (suspicious): L1-000.research_brief_path (L1)
  unread (suspicious): L1-000.research_brief_sha256 (L1)
  unread (suspicious): L1-904.source_notes (L1)
  unread (suspicious): L1-902.summary (L1)
  unread (suspicious): L1-902.analysis_date (L1)
  unread (suspicious): L1-902.window_days (L1)
  unread (suspicious): L1-902.ranking_overlap_count (L1)
  unread (suspicious): L1-902.all_overlap_count (L1)
  unread (suspicious): L1-902.source (L1)
  unread (suspicious): L1-902.confidence (L1)
  unread (suspicious): L1-905.adapted_system_directive (L1)
  unread (suspicious): L1-905.guardrail_sources (L1)
  unread (suspicious): L1-005.primary_audience (L1)
  unread (suspicious): L1-005.author_persona (L1)
  unread (suspicious): L1-005.voice_register (L1)
  unread (suspicious): L1-005.key_pain_points (L1)
  unread (suspicious): L1-005.objections (L1)
  unread (suspicious): L2-101.intent (L2)
  unread (suspicious): L2-101.rationale (L2)
  unread (suspicious): L2-101.evidence (L2)
  unread (suspicious): L2-102.summary (L2)
  unread (suspicious): L2-102.items (L2)
  unread (suspicious): L2-102.confidence (L2)
  unread (suspicious): L2-901.summary (L2)
  unread (suspicious): L2-901.query_groups (L2)
  unread (suspicious): L2-901.ai_impression_share_posture (L2)
  unread (suspicious): L2-901.confidence (L2)
  unread (suspicious): L2-901.search_console (L2)
  unread (suspicious): L2-901.non_commodity_opportunity (L2)
  unread (suspicious): L2-901.opportunity_source_ref (L2)
  unread (suspicious): L2-901.update_window_status (L2)
  unread (suspicious): L2-902.summary (L2)
  unread (suspicious): L2-902.fan_out_coverage (L2)
  unread (suspicious): L2-902.confidence (L2)
  unread (suspicious): L2-903.summary (L2)
  unread (suspicious): L2-903.items (L2)
  unread (suspicious): L2-903.clickbait_risk (L2)
  unread (suspicious): L2-903.not_assessable_reason (L2)
  unread (suspicious): L2-903.regional_relevance (L2)
  unread (suspicious): L2-903.author_authority_angle (L2)
  unread (suspicious): L2-903.confidence (L2)
  unread (suspicious): L2-904.summary (L2)
  unread (suspicious): L2-904.desktop_cvr_benchmark_pct (L2)
  unread (suspicious): L2-904.mobile_cvr_benchmark_pct (L2)
  unread (suspicious): L2-904.top_quartile_cvr_pct (L2)
  unread (suspicious): L2-904.data_source_available (L2)
  unread (suspicious): L2-904.confidence (L2)
  unread (suspicious): L3-901.target_word_count (L3)
  unread (suspicious): L3-901.fan_out_mapping (L3)
  unread (suspicious): L3-901.confidence (L3)
  unread (suspicious): L3-902.summary (L3)
  unread (suspicious): L3-902.transition_hooks (L3)
  unread (suspicious): L3-902.confidence (L3)
  unread (suspicious): L3-903.summary (L3)
  unread (suspicious): L3-903.confidence (L3)
  unread (suspicious): L3-904.summary (L3)
  unread (suspicious): L3-904.subheadline (L3)
  unread (suspicious): L3-904.trust_proof (L3)
  unread (suspicious): L3-904.objection_microcopy (L3)
  unread (suspicious): L3-904.confidence (L3)
  unread (suspicious): L3-905.summary (L3)
  unread (suspicious): L3-905.items (L3)
  unread (suspicious): L3-905.confidence (L3)
  unread (suspicious): L4-907.summary (L4)
  unread (suspicious): L4-907.confidence (L4)
  unread (suspicious): L4-908.summary (L4)
  unread (suspicious): L4-908.items (L4)
  unread (suspicious): L4-908.confidence (L4)
  unread (suspicious): L4-909.summary (L4)
  unread (suspicious): L4-909.items (L4)
  unread (suspicious): L4-909.single_sentence_section_ratio (L4)
  unread (suspicious): L4-909.sentence_len_std_words (L4)
  unread (suspicious): L4-909.total_words_audited (L4)
  unread (suspicious): L4-909.passed (L4)
  unread (suspicious): L4-909.execution_tool (L4)
  unread (suspicious): L4-909.confidence (L4)
  unread (suspicious): L4-910.summary (L4)
  unread (suspicious): L4-910.items (L4)
  unread (suspicious): L4-910.author_node (L4)
  unread (suspicious): L4-910.author_bio (L4)
  unread (suspicious): L4-910.author_evidence_available (L4)
  unread (suspicious): L4-910.confidence (L4)
  unread (suspicious): L4-911.summary (L4)
  unread (suspicious): L4-911.min_product_image_px (L4)
  unread (suspicious): L4-911.width (L4)
  unread (suspicious): L4-911.height (L4)
  unread (suspicious): L4-911.handling_cutoff_time (L4)
  unread (suspicious): L4-911.minimum_order_value (L4)
  unread (suspicious): L4-911.compatible_accessories (L4)
  unread (suspicious): L4-911.substitutes (L4)
  unread (suspicious): L4-911.loyalty_labels (L4)
  unread (suspicious): L4-911.confidence (L4)
  unread (suspicious): L5-901.summary (L5)
  unread (suspicious): L5-901.palette_hex (L5)
  unread (suspicious): L5-901.negative_prompt (L5)
  unread (suspicious): L5-901.confidence (L5)
  unread (suspicious): L5-902.summary (L5)
  unread (suspicious): L5-902.confidence (L5)
  unread (suspicious): L5-903.summary (L5)
  unread (suspicious): L5-903.negative_prompt (L5)
  unread (suspicious): L5-903.confidence (L5)
  unread (suspicious): L5-904.summary (L5)
  unread (suspicious): L5-904.negative_prompt (L5)
  unread (suspicious): L5-904.confidence (L5)
  unread (suspicious): L5-905.summary (L5)
  unread (suspicious): L5-905.items (L5)
  unread (suspicious): L5-905.negative_prompt (L5)
  unread (suspicious): L5-905.confidence (L5)
  unread (suspicious): L5-906.summary (L5)
  unread (suspicious): L5-906.negative_prompt (L5)
  unread (suspicious): L5-906.confidence (L5)
  unread (suspicious): L5-907.target_runtime_sec (L5)
  unread (suspicious): L5-907.cta_destination (L5)
  unread (suspicious): L5-907.confidence (L5)
  unread (suspicious): L5-908.summary (L5)
  unread (suspicious): L5-908.confidence (L5)
  unread (suspicious): L5-909.summary (L5)
  unread (suspicious): L5-909.negative_prompt (L5)
  unread (suspicious): L5-909.confidence (L5)
  unread (suspicious): L5-911.summary (L5)
  unread (suspicious): L5-911.confidence (L5)
  unread (suspicious): L5-912.summary (L5)
  unread (suspicious): L5-912.music_bed (L5)
  unread (suspicious): L5-912.voiceover_ducking (L5)
  unread (suspicious): L5-912.confidence (L5)
  unread (suspicious): L5-913.summary (L5)
  unread (suspicious): L5-913.chapters (L5)
  unread (suspicious): L5-913.video_object_json_ld (L5)
  unread (suspicious): L5-913.confidence (L5)
  unread (suspicious): L5-913.timings_available (L5)
  unread (suspicious): L5-913.srt (L5)
  unread (suspicious): L5-914.summary (L5)
  unread (suspicious): L5-914.confidence (L5)
  unread (suspicious): L6-501.summary (L6)
  unread (suspicious): L6-501.factual_grounding_score (L6)
  unread (suspicious): L6-501.contradictions_found (L6)
  unread (suspicious): L6-501.confidence (L6)
  unread (suspicious): L6-502.summary (L6)
  unread (suspicious): L6-502.items (L6)
  unread (suspicious): L6-502.canonical_url (L6)
  unread (suspicious): L6-502.content_type (L6)
  unread (suspicious): L6-502.meta_description (L6)
  unread (suspicious): L6-502.ssr_token_coverage (L6)
  unread (suspicious): L6-502.execution_tool (L6)
  unread (suspicious): L6-502.confidence (L6)
  unread (suspicious): L6-502.open_graph (L6)
  unread (suspicious): L6-502.blocking_reasons (L6)
  unread (suspicious): L6-515.summary (L6)
  unread (suspicious): L6-515.items (L6)
  unread (suspicious): L6-515.total_assets (L6)
  unread (suspicious): L6-515.execution_tool (L6)
  unread (suspicious): L6-515.confidence (L6)
  unread (suspicious): L6-901.summary (L6)
  unread (suspicious): L6-901.json_ld_graph_present (L6)
  unread (suspicious): L6-901.prose_unique_tokens (L6)
  unread (suspicious): L6-901.html_unique_tokens (L6)
  unread (suspicious): L6-901.execution_tool (L6)
  unread (suspicious): L6-901.confidence (L6)
  unread (suspicious): L6-902.summary (L6)
  unread (suspicious): L6-902.items (L6)
  unread (suspicious): L6-902.telemetry_status (L6)
  unread (suspicious): L6-902.inp_p75_ms (L6)
  unread (suspicious): L6-902.lcp_p75_ms (L6)
  unread (suspicious): L6-902.cls_p75 (L6)
  unread (suspicious): L6-902.ssr_html_bytes (L6)
  unread (suspicious): L6-902.execution_tool (L6)
  unread (suspicious): L6-902.confidence (L6)
  unread (suspicious): L6-903.summary (L6)
  unread (suspicious): L6-903.items (L6)
  unread (suspicious): L6-903.applicable (L6)
  unread (suspicious): L6-903.telemetry_status (L6)
  unread (suspicious): L6-903.tracking_variance_pct (L6)
  unread (suspicious): L6-903.pixel_dedup_contract_ready (L6)
  unread (suspicious): L6-903.execution_tool (L6)
  unread (suspicious): L6-903.confidence (L6)
  unread (suspicious): L6-904.summary (L6)
  unread (suspicious): L6-904.items (L6)
  unread (suspicious): L6-904.applicable (L6)
  unread (suspicious): L6-904.generate_image_extraction (L6)
  unread (suspicious): L6-904.exclude_first_party_customers (L6)
  unread (suspicious): L6-904.confidence (L6)
  unread (suspicious): L7-601.summary (L7)
  unread (suspicious): L7-601.items (L7)
  unread (suspicious): L7-601.confidence (L7)
  unread (suspicious): L7-604.summary (L7)
  unread (suspicious): L7-604.items (L7)
  unread (suspicious): L7-604.confidence (L7)
  unread (suspicious): L7-608.summary (L7)
  unread (suspicious): L7-608.items (L7)
  unread (suspicious): L7-608.confidence (L7)
  unread (suspicious): L7-612.summary (L7)
  unread (suspicious): L7-612.items (L7)
  unread (suspicious): L7-612.confidence (L7)

## Fan-in (more than 10 reads)
| field_id | reads |
|---|---|
| L6-502 | 15 |
| L2-901 | 12 |
| L3-901 | 11 |

## Lint warnings
| code | count |
|---|---|
| W1 | 3 |
| W2 | 1 |
| W3 | 0 |
| W4 | 3 |
| W5 | 23 |
| W6 | 7 |

### W1
| field_id | message |
|---|---|
| L2-901 | required read research_brief.own.search_console can be null or empty in a normal run |
| L2-901 | required read research_brief.ai_citations can be null or empty in a normal run |
| L2-904 | required read research_brief.benchmark can be null or empty in a normal run |

### W2
| field_id | message |
|---|---|
| L5-908 | rule mentions L4-901.value, which is not among this column's reads |

### W4
| field_id | message |
|---|---|
| L2-102 | competitor_gaps is an array of plain strings; fact-like items probably need objects with source_ref |
| L2-102 | proof_opportunities is an array of plain strings; fact-like items probably need objects with source_ref |
| L3-901 | items[].proof_candidates is an array of plain strings; fact-like items probably need objects with source_ref |

### W5
| field_id | message |
|---|---|
| L1-000 | array first_party_evidence has object items without a source_ref property |
| L1-902 | array items has object items without a source_ref property |
| L4-909 | array items has object items without a source_ref property |
| L4-910 | array json_ld.@graph has object items without a source_ref property |
| L5-901 | array items has object items without a source_ref property |
| L5-902 | array items has object items without a source_ref property |
| L5-904 | array items has object items without a source_ref property |
| L5-904 | array items[].data_points has object items without a source_ref property |
| L5-905 | array items has object items without a source_ref property |
| L5-906 | array items has object items without a source_ref property |
| L5-908 | array items has object items without a source_ref property |
| L5-909 | array items has object items without a source_ref property |
| L5-911 | array items has object items without a source_ref property |
| L5-912 | array items has object items without a source_ref property |
| L5-913 | array items has object items without a source_ref property |
| L5-913 | array chapters has object items without a source_ref property |
| L5-914 | array items has object items without a source_ref property |
| L6-501 | array items has object items without a source_ref property |
| L6-901 | array items has object items without a source_ref property |
| L6-902 | array items has object items without a source_ref property |
| L6-903 | array items has object items without a source_ref property |
| L6-904 | array items has object items without a source_ref property |
| L7-612 | array items has object items without a source_ref property |

### W6
| field_id | message |
|---|---|
| L2-902 | required integer items[].priority cannot be empty, which blocks the INSUFFICIENT_INPUT state |
| L5-907 | required integer items[].beat_order cannot be empty, which blocks the INSUFFICIENT_INPUT state |
| L5-908 | required integer items[].order cannot be empty, which blocks the INSUFFICIENT_INPUT state |
| L5-908 | required integer items[].source_beat_order cannot be empty, which blocks the INSUFFICIENT_INPUT state |
| L5-909 | required integer items[].order cannot be empty, which blocks the INSUFFICIENT_INPUT state |
| L5-913 | required integer items[].index cannot be empty, which blocks the INSUFFICIENT_INPUT state |
| L5-913 | required integer chapters[].index cannot be empty, which blocks the INSUFFICIENT_INPUT state |
