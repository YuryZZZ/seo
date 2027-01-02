"""Unit tests for factual/meta leakage guards, DOM auditor checks, FAQ footer stripping, and ImageObject schema."""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.shared.faq_grounder import reground_deep_faqs, validate_deep_faqs
from langflow_seo_app.shared.html_seo_auditor import audit_html_deliverable
from langflow_seo_app.shared.schema_2026 import build_clean_json_ld, count_null_values, validate_json_ld_graph
from langflow_seo_app.shared.text_hygiene import check_factual_and_meta_leakage, check_l4_part_hygiene


def _sample_parts() -> list[dict[str, object]]:
    return [
        {
            "n": 1,
            "field_id": "L4-901",
            "title": "Part 01: Overview",
            "body_md": "## Part 01: Overview\n\n### Cohort Analytics Engine\n\nReal-time cohort retention tracking across B2B SaaS workspaces.\n",
            "headings": [(2, "Part 01: Overview", "part-01-overview"), (3, "Cohort Analytics Engine", "cohort-analytics-engine")],
        },
        {
            "n": 2,
            "field_id": "L4-902",
            "title": "Part 02: Core Capabilities",
            "body_md": "## Part 02: Core Capabilities\n\n### SQL & Warehouse Sync\n\nBidirectional warehouse sync keeps billing and product telemetry aligned.\n",
            "headings": [(2, "Part 02: Core Capabilities", "part-02-core-capabilities"), (3, "SQL & Warehouse Sync", "sql-warehouse-sync")],
        },
    ]


def _make_clean_faqs(count: int = 10) -> list[dict[str, object]]:
    long_body = (
        "Our B2B SaaS analytics workspace connects directly to your event stream and cloud data warehouse "
        "so product, finance, and customer success teams can inspect retention cohorts, expansion revenue, "
        "and onboarding milestones from one governed metrics layer without manual spreadsheet exports."
    )
    return [
        {
            "question": f"How does metric workflow #{i + 1} maintain data consistency across teams?",
            "answer": f"Workflow #{i + 1} explains this clearly. {long_body}",
            "grounded_in": "L4-901" if i % 2 == 0 else "L4-902",
            "grounded_href": "#cohort-analytics-engine" if i % 2 == 0 else "#sql-warehouse-sync",
        }
        for i in range(count)
    ]


def test_leakage_guard_catches_column_ids_meta_jargon_and_repetition() -> None:
    errs_id = check_factual_and_meta_leakage("Refer to L4-902 and L1-007 or L7-90X for full details.")
    assert len(errs_id) == 1
    assert "L1-007" in errs_id[0] and "L4-902" in errs_id[0] and "L7-90X" in errs_id[0]

    # HTML comments (e.g. visual placement markers) are ignored as non-prose
    assert check_factual_and_meta_leakage("<!-- visual-placement: L5-902 -->\nClean prose here.") == []

    errs_meta_1 = check_factual_and_meta_leakage("Below are the SEO FAQs for this service page.")
    errs_meta_2 = check_factual_and_meta_leakage("All answers are grounded in Parts 01-06 of the guide.")
    errs_meta_3 = check_factual_and_meta_leakage("All answers are grounded in Parts 01\u201306 of the guide.")
    assert errs_meta_1 and errs_meta_2 and errs_meta_3

    phrase = "our enterprise telemetry platform delivers reliable cohort insights"
    repeated_4x = ". ".join([phrase] * 4) + "."
    errs_rep = check_factual_and_meta_leakage(repeated_4x)
    assert any("VAL_BOILERPLATE_REPETITION" in e for e in errs_rep)
    assert check_factual_and_meta_leakage(". ".join([phrase] * 3) + ".") == []

    # Integrated into check_l4_part_hygiene automatically
    hyg_errs = check_l4_part_hygiene(
        "L4-902",
        "## Core Scope\n\nSee L4-901 and SEO FAQs grounded in Parts 01\u201306.\n",
        {},
    )
    assert any("L4-901" in e for e in hyg_errs)
    assert any("SEO FAQs" in e or "Parts 01" in e for e in hyg_errs)


def test_hgcra_domain_misstatements_and_accurate_statements() -> None:
    bad_7day_a = "Under HGCRA 1996 adjudication rules, the statutory 7-day Response and Reply deadlines apply strictly."
    bad_7day_b = "HGCRA-mandated 7-day Reply periods cannot be altered."
    bad_7day_c = "In adjudication, the 7-day Response period is mandated by HGCRA 1996."
    assert len(check_factual_and_meta_leakage(bad_7day_a)) == 1
    assert len(check_factual_and_meta_leakage(bad_7day_b)) == 1
    assert len(check_factual_and_meta_leakage(bad_7day_c)) == 1

    bad_14day_a = (
        "Under HGCRA 1996, extending the 28-day adjudication decision by 14 days requires both parties' consent."
    )
    bad_14day_b = (
        "In adjudication, the 28-day decision can be extended by up to 14 days only with the consent of both parties."
    )
    assert len(check_factual_and_meta_leakage(bad_14day_a)) == 1
    assert len(check_factual_and_meta_leakage(bad_14day_b)) == 1

    # Accurate HGCRA statements must NOT trigger false positives
    accurate_hgcra = (
        "Under HGCRA 1996, the statutory 7-day period applies to serving the Referral Notice after the Notice of Adjudication, "
        "whereas there is no statutory 7-day Response or Reply deadline because the adjudicator sets those directions. "
        "Under HGCRA s.108(2)(d), the referring party alone can consent to extending the 28-day decision by up to 14 days; "
        "extending beyond 14 days requires both parties' consent."
    )
    assert check_factual_and_meta_leakage(accurate_hgcra) == []

    # Non-HGCRA domain text mentioning 7-day response or 14-day extension consent must NOT trigger
    non_legal = (
        "Our enterprise SLA includes a statutory 7-day response target for compliance exports, "
        "and extending the 28-day trial by 14 days requires both parties' consent in writing."
    )
    assert check_factual_and_meta_leakage(non_legal) == []


def test_html_auditor_tracks_ids_fragments_leaked_field_ids_and_serp_warnings() -> None:
    base_ld = '{"@context":"https://schema.org","@graph":[{"@type":"WebPage","@id":"https://saas.example/guide#webpage"}]}'
    bad_html = (
        "<!DOCTYPE html><html><head>"
        "<title>An Extraordinarily Long SaaS Analytics Guide Title That Exceeds Sixty Characters Easily</title>"
        '<meta name="description" content="Too short description.">'
        '<meta property="og:title" content="Guide">'
        '<meta property="og:description" content="Desc">'
        '<meta name="twitter:card" content="summary_large_image">'
        '<link rel="canonical" href="https://demo-app.run.app/guide">'
        f'<script type="application/ld+json">{base_ld}</script>'
        "</head><body>"
        '<h1 id="top">Analytics Guide</h1>'
        '<nav><a href="#top">Top</a><a href="#missing-anchor">Broken</a></nav>'
        '<section id="dup-sec"><h2 id="dup-sec">Duplicate ID Section</h2>'
        "<p>Internal field L4-902 leaked into visible body prose.</p></section>"
        "</body></html>"
    )
    aud = audit_html_deliverable(bad_html)
    assert aud["passed"] is False
    assert aud["duplicate_ids"] == ["dup-sec"]
    assert aud["broken_fragment_links"] == ["missing-anchor"]
    assert aud["leaked_field_ids"] == ["L4-902"]
    assert "dup-sec" in aud["seen_ids"] and "top" in aud["seen_ids"]
    assert aud["score_0_100"] <= 60
    assert any("Duplicate DOM id" in i for i in aud["issues"])
    assert any("Broken internal fragment link" in i for i in aud["issues"])
    assert any("Leaked internal column ID" in i for i in aud["issues"])
    # Non-blocking SERP + staging warnings emitted
    assert any("60" in w for w in aud["warnings"])
    assert any("120-160" in w for w in aud["warnings"])
    assert any("run.app" in w for w in aud["warnings"])

    # SERP length warnings alone do NOT fail the audit
    warn_only_html = (
        "<!DOCTYPE html><html><head>"
        "<title>A Title That Is Slightly Over Sixty Characters For Testing SERP Warning</title>"
        '<meta name="description" content="Short meta description under 120 chars.">'
        '<meta property="og:title" content="Guide">'
        '<meta property="og:description" content="Desc">'
        '<meta name="twitter:card" content="summary_large_image">'
        '<link rel="canonical" href="https://metricsflow.io/analytics">'
        f'<script type="application/ld+json">{base_ld}</script>'
        "</head><body>"
        '<h1 id="top">Analytics Guide</h1>'
        '<nav><a href="#overview">Overview</a></nav>'
        '<section id="overview"><h2>Overview</h2><p>Clean B2B SaaS copy.</p></section>'
        "</body></html>"
    )
    aud_warn = audit_html_deliverable(warn_only_html)
    assert aud_warn["passed"] is True
    assert aud_warn["issues"] == []
    assert len(aud_warn["warnings"]) == 2


def test_faq_grounder_strips_trailing_footer_and_validates_leaks() -> None:
    parts = _sample_parts()
    raw_faqs = [
        {
            "question": "How does Cohort Analytics Engine track retention?",
            "answer": (
                "Cohort Analytics Engine groups signups by billing week and computes net dollar retention "
                "across every tier with zero manual SQL joins required.\n\n*Grounded in Part 01 \u2014 Overview.*"
            ),
            "grounded_in": "L4-901",
        },
        {
            "question": "How does SQL & Warehouse Sync keep telemetry aligned?",
            "answer": (
                "SQL & Warehouse Sync runs incremental snapshots every fifteen minutes so product usage "
                "and billing events stay consistent across teams. Grounded in Part 02."
            ),
            "grounded_in": "L4-902",
        },
        {
            "question": "Does the sync handle nested events?",
            "answer": (
                "Yes, nested events are flattened automatically before warehouse ingestion so analysts can "
                "query clean schemas without custom ETL pipelines. **Grounded in Part 02: Core Capabilities.**"
            ),
            "grounded_in": "L4-902",
        },
    ]
    regrounded = reground_deep_faqs(raw_faqs, parts)
    for item in regrounded:
        assert "Grounded in Part" not in item["answer"]
        assert item["grounded_href"].startswith("#")

    bad_faqs = _make_clean_faqs(10)
    bad_faqs[0]["question"] = "What does L4-902 cover?"
    bad_faqs[1]["answer"] += " Also see our SEO FAQs section and L3-90X template."
    faq_issues = validate_deep_faqs(bad_faqs, expected_count=10)
    assert any("FAQ #1" in e and "L4-902" in e for e in faq_issues)
    assert any("FAQ #2" in e and "L3-90X" in e for e in faq_issues)
    assert any("FAQ #2" in e and "SEO FAQs" in e for e in faq_issues)


def test_schema_hero_image_object_and_zero_nulls() -> None:
    canonical = "https://metricsflow.io/analytics"
    raw_with_article = {
        "json_ld": {
            "@context": "https://schema.org",
            "@graph": [
                {"@type": "Organization", "@id": "https://metricsflow.io/#organization", "name": "MetricsFlow"},
                {"@type": "WebPage", "@id": f"{canonical}#webpage", "url": canonical},
                {"@type": "Article", "@id": f"{canonical}#article", "headline": "SaaS Analytics Guide"},
            ],
        }
    }
    graph = build_clean_json_ld(
        raw_with_article,
        title="SaaS Analytics Guide",
        description="Real-time product and revenue cohort analytics for B2B SaaS teams.",
        canonical=canonical,
        analysis_date="2027-01-01",
        hero_image_url="https://cdn.metricsflow.io/hero-analytics.webp",
    )
    assert count_null_values(graph) == 0
    val = validate_json_ld_graph(graph)
    assert val["passed"] is True
    assert "ImageObject" in val["entity_types"]
    img_id = f"{canonical}#primaryimage"
    img_node = next(n for n in graph["@graph"] if n.get("@type") == "ImageObject")
    assert img_node == {"@type": "ImageObject", "@id": img_id, "url": "https://cdn.metricsflow.io/hero-analytics.webp"}
    for node_type in ("WebPage", "Article"):
        node = next(n for n in graph["@graph"] if n.get("@type") == node_type)
        assert node["primaryImageOfPage"] == {"@id": img_id}
        assert node["image"] == {"@id": img_id}

    # Blank hero_image_url emits no ImageObject and zero nulls
    graph_blank = build_clean_json_ld(
        raw_with_article,
        title="SaaS Analytics Guide",
        description="Real-time product and revenue cohort analytics for B2B SaaS teams.",
        canonical=canonical,
        hero_image_url="",
    )
    assert count_null_values(graph_blank) == 0
    assert not any(n.get("@type") == "ImageObject" for n in graph_blank["@graph"])
    wp_blank = next(n for n in graph_blank["@graph"] if n.get("@type") == "WebPage")
    assert "primaryImageOfPage" not in wp_blank
    assert "image" not in wp_blank

    # Relative path hero_image_url with empty canonical uses #primaryimage
    graph_rel = build_clean_json_ld(
        None,
        title="SaaS Analytics Guide",
        description="Real-time product and revenue cohort analytics.",
        canonical="",
        hero_image_url="/assets/hero.png",
    )
    assert count_null_values(graph_rel) == 0
    img_rel = next(n for n in graph_rel["@graph"] if n.get("@type") == "ImageObject")
    assert img_rel == {"@type": "ImageObject", "@id": "#primaryimage", "url": "/assets/hero.png"}


def test_zero_false_positives_on_clean_b2b_saas_copy() -> None:
    saas_parts = {
        "L4-901": "## Part 01: Overview\n\nMetricsFlow gives B2B SaaS product and RevOps teams unified cohort analytics, funnel attribution, and churn forecasting in one workspace.\n",
        "L4-902": "## Part 02: Architecture\n\n### Warehouse Native Sync\n\nConnect Snowflake, BigQuery, or PostgreSQL in minutes with zero custom ETL maintenance.\n",
        "L4-903": "## Part 03: Onboarding\n\n### Guided Implementation\n\nDedicated solutions engineers validate event schemas and executive dashboards during week one.\n",
        "L4-904": "## Part 04: Pricing Tiers\n\n### Transparent Seats and Event Volumes\n\nChoose Growth, Scale, or Enterprise plans with predictable annual billing and no surprise overage penalties.\n",
        "L4-905": "## Part 05: Security & Governance\n\n### SOC 2 Type II Controls\n\nRole-based access controls, audit logs, and regional data residency keep customer telemetry protected.\n",
        "L4-906": "## Part 06: Next Steps\n\n### Book a Live Architecture Walkthrough\n\nShare your stack details to receive a tailored rollout checklist and sandbox workspace.\n",
    }
    prior: dict[str, str] = {}
    for pid, body in saas_parts.items():
        assert check_factual_and_meta_leakage(body) == []
        assert check_l4_part_hygiene(pid, body, prior) == []
        prior[pid] = body

    faqs = _make_clean_faqs(10)
    regrounded = reground_deep_faqs(faqs, _sample_parts())
    assert validate_deep_faqs(regrounded, expected_count=10) == []

    desc_140 = (
        "Unified cohort retention, funnel attribution, churn forecasting, and warehouse-native BI dashboards built specifically for growing B2B SaaS teams."
    )
    ld = build_clean_json_ld(
        None,
        title="B2B SaaS Analytics Platform | MetricsFlow",
        description=desc_140,
        canonical="https://metricsflow.io/platform",
        analysis_date="2027-01-01",
        faq_items=regrounded,
        brand_name="MetricsFlow",
        hero_image_url="",
    )
    assert validate_json_ld_graph(ld)["passed"] is True

    clean_html = (
        "<!DOCTYPE html><html lang=\"en\"><head>"
        "<title>B2B SaaS Analytics Platform | MetricsFlow</title>"
        f'<meta name="description" content="{desc_140}">'
        '<meta property="og:title" content="B2B SaaS Analytics Platform | MetricsFlow">'
        f'<meta property="og:description" content="{desc_140}">'
        '<meta name="twitter:card" content="summary_large_image">'
        '<link rel="canonical" href="https://metricsflow.io/platform">'
        f'<script type="application/ld+json">{__import__("json").dumps(ld)}</script>'
        "</head><body>"
        '<header><h1>B2B SaaS Analytics Platform</h1>'
        '<a class="cta-button" href="#demo-request">Book Architecture Walkthrough</a></header>'
        '<nav><ul><li><a href="#features">Features</a></li><li><a href="#pricing">Pricing</a></li></ul></nav>'
        '<main><section id="features"><h2>Features</h2><p>Track net revenue retention and activation speed.</p></section>'
        '<section id="pricing"><h2>Pricing</h2><p>Predictable plans for growing SaaS teams.</p></section>'
        '<section id="demo-request"><h2>Request Walkthrough</h2><p>Connect with our engineering team.</p></section></main>'
        "</body></html>"
    )
    aud = audit_html_deliverable(clean_html)
    assert aud["passed"] is True
    assert aud["issues"] == []
    assert aud["warnings"] == []
    assert aud["duplicate_ids"] == []
    assert aud["broken_fragment_links"] == []
    assert aud["leaked_field_ids"] == []
