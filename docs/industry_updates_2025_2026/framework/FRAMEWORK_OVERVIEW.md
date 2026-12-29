# Reusable 2026 SEO, GEO & Web Sales Framework

All findings from `docs/industry_updates_2025_2026/` distilled into **6 modular, machine-readable pillars**, **30 enforceable rules**, and a **zero-dependency Python evaluation engine** (`runner.py`).

## 1. The 6 Grouped Pillars

| Pillar | File | Priority | Core Principle | Rules |
|--------|------|----------|----------------|-------|
| **01 — Algorithm & Recovery** | [01_algorithm_and_recovery.json](pillars/01_algorithm_and_recovery.json) | P0 | Suppress reactive edits in Core windows; spammy-link losses never return | `ALG-01`–`ALG-05` |
| **02 — GEO & GSC Visibility** | [02_geo_and_gsc_visibility.json](pillars/02_geo_and_gsc_visibility.json) | P0 | GEO is still SEO; only link-bearing impressions count; `llms.txt` weight = `0.0` | `GEO-01`–`GEO-05` |
| **03 — Technical & Schema** | [03_technical_and_schema.json](pillars/03_technical_and_schema.json) | P0 | SSR/SSG mandatory for AI fetchers; p75 `INP ≤ 200ms`; retire `FAQPage`/`HowTo` | `TECH-01`–`TECH-05` |
| **04 — Agentic Commerce & Feeds** | [04_agentic_commerce_feeds.json](pillars/04_agentic_commerce_feeds.json) | P0 | Incomplete feeds are excluded from agent baskets; `500×500+` & conversational attrs | `COM-01`–`COM-05` |
| **05 — Paid Media Governance** | [05_paid_media_governance.json](pillars/05_paid_media_governance.json) | P1 | Defaults decide spend; override PMax `GENERATE_IMAGE_EXTRACTION`, creative velocity | `PAID-01`–`PAID-05` |
| **06 — CRO & Measurement** | [06_cro_and_tracking.json](pillars/06_cro_and_tracking.json) | P0 | Fix Web Pixel tracking `<2%` variance; segment mobile vs desktop CVR | `CRO-01`–`CRO-05` |

## 2. Immediate CLI Usage

```powershell
# List all 6 pillars with rule counts
python docs/industry_updates_2025_2026/framework/runner.py --list

# Inspect a single pillar's rules & thresholds
python docs/industry_updates_2025_2026/framework/runner.py --pillar 02_geo_and_gsc_visibility

# Check if a date overlaps any Dec 2025 - Dec 2026 Google update window
python docs/industry_updates_2025_2026/framework/runner.py --date 2026-12-09

# Evaluate a site/campaign snapshot against all framework thresholds
python docs/industry_updates_2025_2026/framework/runner.py --audit docs/industry_updates_2025_2026/framework/sample_audit_input.json

# Export all 30 rules as a flat JSON array for agents or CI pipelines
python docs/industry_updates_2025_2026/framework/runner.py --export-rules
```

## 3. Immediate Python Reuse

```python
from docs.industry_updates_2025_2026.framework import (
    load_pillar,
    matching_updates_for_date,
    evaluate_audit,
)

# 1. Gate decay alerts inside update windows
overlaps = matching_updates_for_date("2026-12-09")

# 2. Load thresholds for a validator or prompt
geo_rules = load_pillar("02_geo_and_gsc_visibility")
assert geo_rules["thresholds"]["llms_txt_weight"] == 0.0

# 3. Run an automated pass/fail audit
report = evaluate_audit({
    "llms_txt_weight": 0.0,
    "inp_p75_ms": 185,
    "min_product_image_px": 800,
    "tracking_variance_pct": 1.1,
})
```

## 4. Mapping Back to Research Docs

- Full update dates & history → [../timeline.md](../timeline.md) & [../updates_catalog.json](../updates_catalog.json)
- Deep dives → [../01_google_search_updates.md](../01_google_search_updates.md) through [../05_paid_media_and_cro_benchmarks.md](../05_paid_media_and_cro_benchmarks.md)
- Repo module backlog & assertions `T1`–`T17` → [../06_actionable_framework_mapping.md](../06_actionable_framework_mapping.md)
- Strategy, decision matrix & 30/60/90-day roadmap → [../07_strategic_playbook_2026_2027.md](../07_strategic_playbook_2026_2027.md)
- Copy-paste checklists & LLM rule block → [../08_ready_to_use_checklists_and_prompts.md](../08_ready_to_use_checklists_and_prompts.md)
