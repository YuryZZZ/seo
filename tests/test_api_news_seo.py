"""
Unit and Integration Tests for Enterprise News & Editorial Publishing SEO Engine.

Tests cover 100% of statements across:
- src.news_seo.EnterpriseNewsSEOEngine
- src.api.routes.news_seo
"""

from datetime import datetime, timezone, timedelta
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.app import app
from src.api.schemas import (
    LiveBlogGenerateRequest,
    LiveBlogUpdateInput,
    NewsArticleAuditRequest,
    NewsArticleType,
    NewsAuthorInput,
    NewsPaywallAccessType,
    NewsPaywallConfigInput,
    NewsPublisherInput,
    NewsSEOReadinessTier,
    NewsSchemaGenerateRequest,
)
from src.news_seo import EnterpriseNewsSEOEngine


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def engine():
    return EnterpriseNewsSEOEngine()


@pytest.fixture
def sample_author():
    return NewsAuthorInput(
        name="Jane Doe",
        job_title="Chief Technology Investigative Reporter",
        bio="Jane Doe is an award-winning investigative journalist specializing in AI ethics and search engine algorithms.",
        same_as=[
            "https://twitter.com/janedoe",
            "https://www.linkedin.com/in/janedoe",
            "https://muckrack.com/janedoe",
        ],
        email="jane.doe@theglobaltimes.example.com",
    )


@pytest.fixture
def sample_publisher():
    return NewsPublisherInput(
        name="The Global Times",
        url="https://theglobaltimes.example.com",
        logo_url="https://theglobaltimes.example.com/assets/logo.png",
        masthead_url="https://theglobaltimes.example.com/editorial-masthead",
        corrections_policy_url="https://theglobaltimes.example.com/corrections",
        ethics_policy_url="https://theglobaltimes.example.com/code-of-ethics",
        diversity_policy_url="https://theglobaltimes.example.com/diversity",
        fact_checking_policy_url="https://theglobaltimes.example.com/fact-checking-policy",
    )


# ============================================================================
# 1. Engine Datetime Parsing Tests
# ============================================================================

def test_parse_iso_datetime(engine):
    # Empty or whitespace
    assert engine.parse_iso_datetime("") is None
    assert engine.parse_iso_datetime("   ") is None
    assert engine.parse_iso_datetime(None) is None

    # Invalid datetime
    assert engine.parse_iso_datetime("not-a-date") is None

    # Trailing Z
    dt_z = engine.parse_iso_datetime("2026-09-07T10:00:00Z")
    assert dt_z is not None
    assert dt_z.tzinfo == timezone.utc

    # Naive ISO string
    dt_naive = engine.parse_iso_datetime("2026-09-07T10:00:00")
    assert dt_naive is not None
    assert dt_naive.tzinfo == timezone.utc

    # Timezone offset string
    dt_offset = engine.parse_iso_datetime("2026-09-07T15:00:00+05:00")
    assert dt_offset is not None
    assert dt_offset.hour == 10  # 15:00+05:00 is 10:00 UTC


# ============================================================================
# 2. Engine Freshness & Dateline Auditing Tests
# ============================================================================

def test_audit_freshness_branches(engine):
    now = datetime(2026, 9, 7, 12, 0, 0, tzinfo=timezone.utc)

    # Invalid publication date
    score, warns, diag = engine.audit_freshness("invalid-date", current_time=now)
    assert score == 20.0
    assert "Invalid date_published" in warns[0]
    assert diag["is_fresh"] is False

    # Future publication date (>300s)
    future_date = (now + timedelta(hours=2)).isoformat()
    score, warns, _ = engine.audit_freshness(future_date, current_time=now)
    assert any("future" in w for w in warns)

    # Invalid date_modified
    pub_date = (now - timedelta(hours=2)).isoformat()
    score, warns, _ = engine.audit_freshness(pub_date, date_modified="bad-mod", current_time=now)
    assert any("Invalid date_modified" in w for w in warns)

    # date_modified precedes date_published
    mod_prior = (now - timedelta(hours=3)).isoformat()
    score, warns, _ = engine.audit_freshness(pub_date, date_modified=mod_prior, current_time=now)
    assert any("cannot precede" in w for w in warns)

    # Breaking news (<4 hours) with standard dateline
    score_breaking, warns_b, diag_b = engine.audit_freshness(
        pub_date,
        dateline="WASHINGTON (AP) --",
        current_time=now,
    )
    assert score_breaking == 100.0
    assert diag_b["has_valid_dateline"] is True
    assert diag_b["is_fresh"] is True

    # 10 hours old (<24 hours)
    pub_10h = (now - timedelta(hours=10)).isoformat()
    score_10h, _, diag_10h = engine.audit_freshness(
        pub_10h,
        dateline="LONDON (Reuters) —",
        current_time=now,
    )
    assert score_10h == 95.0
    assert diag_10h["is_fresh"] is True

    # 36 hours old (approaching 48h limit)
    pub_36h = (now - timedelta(hours=36)).isoformat()
    score_36h, warns_36h, diag_36h = engine.audit_freshness(
        pub_36h,
        dateline="BERLIN --",
        current_time=now,
    )
    assert score_36h == 80.0
    assert diag_36h["is_fresh"] is True
    assert any("approaching the 48-hour" in w for w in warns_36h)

    # 72 hours old (>48 hours limit)
    pub_72h = (now - timedelta(hours=72)).isoformat()
    score_72h, warns_72h, diag_72h = engine.audit_freshness(
        pub_72h,
        dateline="TOKYO —",
        current_time=now,
    )
    assert score_72h == 50.0
    assert diag_72h["is_fresh"] is False
    assert any("exceeds Google News 48-hour" in w for w in warns_72h)

    # Non-standard dateline
    _, warns_bad_date, diag_bad_date = engine.audit_freshness(
        pub_date,
        dateline="somewhere in a galaxy far away",
        current_time=now,
    )
    assert diag_bad_date["has_valid_dateline"] is False
    assert any("does not match AP/Reuters standard style" in w for w in warns_bad_date)

    # Missing dateline
    _, warns_no_date, diag_no_date = engine.audit_freshness(
        pub_date,
        dateline=None,
        current_time=now,
    )
    assert diag_no_date["has_valid_dateline"] is False
    assert any("Missing journalistic dateline" in w for w in warns_no_date)


# ============================================================================
# 3. Engine Headline Auditing Tests
# ============================================================================

def test_audit_headline_branches(engine):
    # Short headline (<30 chars, <5 words)
    res_short = engine.audit_headline("Tech News Today")
    assert res_short.char_count < 30
    assert res_short.word_count < 5
    assert any("very short" in f for f in res_short.flags)
    assert any("only" in f for f in res_short.flags)

    # Long headline (>120 chars, >18 words)
    long_head = (
        "Breaking News: An In-Depth Investigative Report into Every Single Element of Modern Search Engine "
        "Optimization Technologies and Digital Media Publisher Trends Across the Global Web Today"
    )
    res_long = engine.audit_headline(long_head)
    assert res_long.char_count > 120
    assert res_long.word_count > 18
    assert any("risk of truncation" in f for f in res_long.flags)
    assert any("higher CTR" in f for f in res_long.flags)

    # Clickbait phrases
    res_cb = engine.audit_headline("You Won't Believe What the FTC Revealed About Big Tech Today in Washington")
    assert res_cb.clickbait_detected is True
    assert any("Clickbait phrase detected" in f for f in res_cb.flags)

    # Excessive punctuation and exclamation ending
    res_punct = engine.audit_headline("Stock Market Shocker: Historic Collapse Unfolds Right Now!!")
    assert any("Excessive emotional punctuation" in f for f in res_punct.flags)
    assert any("exclamation point" in f for f in res_punct.flags)

    # ALL CAPS words (excluding valid acronyms like US, AI, SEC)
    res_caps = engine.audit_headline("Federal Judge Issues MASSIVE WARNING in Landmark Tech Antitrust Case")
    assert any("Excessive ALL CAPS" in f for f in res_caps.flags)

    # Question headline
    res_question = engine.audit_headline("Did OpenAI Just Make Another Massive Leap in Search Engine AI?")
    assert any("Question headline detected" in f for f in res_question.flags)

    # Optimal journalistic headline
    res_opt = engine.audit_headline("Senate Committee Advances Bipartisan Artificial Intelligence Transparency Bill")
    assert res_opt.score >= 90.0
    assert res_opt.clickbait_detected is False
    assert len(res_opt.flags) == 0

    # Fallback optimized headline branch test
    res_blank = engine.audit_headline("!!!")
    assert res_blank.optimized_headline == "!!!"


# ============================================================================
# 4. Engine Discover Readiness Tests
# ============================================================================

def test_audit_discover_readiness_branches(engine):
    # Missing hero image URL
    res_no_img = engine.audit_discover_readiness(hero_image_url=None, robots_meta="max-image-preview:large")
    assert res_no_img.is_eligible is False
    assert any("Missing lead/hero image URL" in f for f in res_no_img.flags)

    # Missing robots_meta
    res_no_robots = engine.audit_discover_readiness(
        hero_image_url="https://example.com/img.jpg",
        hero_image_width=1200,
        hero_image_height=675,
        robots_meta=None,
    )
    assert res_no_robots.max_image_preview_large is False
    assert any("Robots meta tag not specified" in f for f in res_no_robots.flags)

    # Robots meta without max-image-preview:large
    res_robots_missing = engine.audit_discover_readiness(
        hero_image_url="https://example.com/img.jpg",
        hero_image_width=1200,
        hero_image_height=675,
        robots_meta="index, follow",
    )
    assert res_robots_missing.max_image_preview_large is False
    assert any("Missing 'max-image-preview:large'" in f for f in res_robots_missing.flags)

    # Image width below 1200px
    res_low_res = engine.audit_discover_readiness(
        hero_image_url="https://example.com/img.jpg",
        hero_image_width=800,
        hero_image_height=450,
        robots_meta="index, follow, max-image-preview:large",
    )
    assert res_low_res.resolution_compliant is False
    assert res_low_res.is_eligible is False
    assert any("minimum 1200px width" in f for f in res_low_res.flags)

    # Image width missing
    res_no_width = engine.audit_discover_readiness(
        hero_image_url="https://example.com/img.jpg",
        hero_image_width=None,
        hero_image_height=None,
        robots_meta="max-image-preview:large",
    )
    assert res_no_width.resolution_compliant is False
    assert any("width not provided" in f for f in res_no_width.flags)
    assert any("height missing" in f for f in res_no_width.flags)

    # Image aspect ratio out of range (e.g. ultra-tall or ultra-wide banner)
    res_bad_ratio = engine.audit_discover_readiness(
        hero_image_url="https://example.com/img.jpg",
        hero_image_width=1600,
        hero_image_height=400,  # 4:1 ratio
        robots_meta="max-image-preview:large",
    )
    assert res_bad_ratio.resolution_compliant is True
    assert res_bad_ratio.aspect_ratio_compliant is False
    assert any("aspect ratio" in f for f in res_bad_ratio.flags)

    # Fully compliant Discover image (16:9, 1200x675)
    res_compliant = engine.audit_discover_readiness(
        hero_image_url="https://example.com/img.jpg",
        hero_image_width=1200,
        hero_image_height=675,
        robots_meta="index, follow, max-image-preview:large",
    )
    assert res_compliant.is_eligible is True
    assert res_compliant.resolution_compliant is True
    assert res_compliant.aspect_ratio_compliant is True
    assert res_compliant.max_image_preview_large is True
    assert res_compliant.score == 100.0


# ============================================================================
# 5. Engine Editorial E-E-A-T Tests
# ============================================================================

def test_audit_editorial_eeat_branches(engine, sample_author, sample_publisher):
    # Full compliance
    score_full, warns_full = engine.audit_editorial_eeat(
        author=sample_author,
        publisher=sample_publisher,
        original_sources=["https://congress.gov/bill/118"],
        body_text="Senator Smith confirmed the bipartisan agreement today in Washington. \"This is a decisive step for internet governance,\" said Smith during the press briefing. " * 30,
        lead_paragraph="WASHINGTON (AP) -- Senate leaders unveiled historic bipartisan legislation on Tuesday to regulate algorithmic content recommendations.",
    )
    assert score_full == 100.0
    assert len(warns_full) == 0

    # Missing author & publisher
    score_none, warns_none = engine.audit_editorial_eeat(
        author=None,
        publisher=None,
        original_sources=[],
        body_text="Short unquoted text",
        lead_paragraph="Short lede",
    )
    assert score_none < 40.0
    assert any("Missing named author" in w for w in warns_none)
    assert any("Missing publisher" in w for w in warns_none)
    assert any("thin" in w for w in warns_none)
    assert any("No direct quotes" in w for w in warns_none)
    assert any("Lead paragraph is very short" in w for w in warns_none)

    # Author missing job_title, bio, same_as
    partial_author = NewsAuthorInput(name="Staff Writer")
    partial_publisher = NewsPublisherInput(name="Daily News", url="https://example.com")
    score_partial, warns_partial = engine.audit_editorial_eeat(
        author=partial_author,
        publisher=partial_publisher,
        original_sources=[],
        body_text="Words here without quotes in this editorial text. " * 40,  # 320 words -> triggers under 400 words
        lead_paragraph="A valid length lead paragraph that meets the minimum word count requirement for editorial news standards.",
    )
    assert any("journalistic title" in w for w in warns_partial)
    assert any("biographical credentials" in w for w in warns_partial)
    assert any("sameAs profile links" in w for w in warns_partial)
    assert any("editorial masthead" in w for w in warns_partial)
    assert any("corrections policy" in w for w in warns_partial)
    assert any("code of ethics" in w for w in warns_partial)
    assert any("fact-checking" in w for w in warns_partial)
    assert any("under 400 words" in w for w in warns_partial)


# ============================================================================
# 6. Engine Paywall Compliance Tests
# ============================================================================

def test_audit_paywall_compliance_branches(engine):
    # Free article (None)
    score_free, warns_free = engine.audit_paywall_compliance(None)
    assert score_free == 100.0
    assert len(warns_free) == 0

    # Valid paywall
    valid_paywall = NewsPaywallConfigInput(
        is_accessible_for_free=False,
        css_selector=".subscriber-restricted-article",
        access_type=NewsPaywallAccessType.SUBSCRIPTION_PAYWALL,
    )
    score_valid, warns_valid = engine.audit_paywall_compliance(valid_paywall)
    assert score_valid == 100.0
    assert len(warns_valid) == 0

    # Invalid selector (not starting with . or #)
    bad_selector_paywall = NewsPaywallConfigInput(
        is_accessible_for_free=False,
        css_selector="article-content",
        access_type=NewsPaywallAccessType.SUBSCRIPTION_PAYWALL,
    )
    score_bad_sel, warns_bad_sel = engine.audit_paywall_compliance(bad_selector_paywall)
    assert any("should start with '.' (class) or '#'" in w for w in warns_bad_sel)

    # Empty selector (bypassing pydantic via mutation)
    empty_sel = NewsPaywallConfigInput(
        is_accessible_for_free=False,
        css_selector=".valid",
        access_type=NewsPaywallAccessType.SUBSCRIPTION_PAYWALL,
    )
    empty_sel.css_selector = "   "
    score_empty, warns_empty = engine.audit_paywall_compliance(empty_sel)
    assert any("css_selector is empty" in w for w in warns_empty)

    # Contradiction: is_accessible_for_free is False but access_type is Free
    contra_free = NewsPaywallConfigInput(
        is_accessible_for_free=False,
        css_selector=".restricted",
        access_type=NewsPaywallAccessType.FREE,
    )
    score_cf, warns_cf = engine.audit_paywall_compliance(contra_free)
    assert any("access_type is 'Free'" in w for w in warns_cf)

    # Contradiction: is_accessible_for_free is True but access_type is SubscriptionPaywall
    contra_paid = NewsPaywallConfigInput(
        is_accessible_for_free=True,
        css_selector=".open-content",
        access_type=NewsPaywallAccessType.SUBSCRIPTION_PAYWALL,
    )
    score_cp, warns_cp = engine.audit_paywall_compliance(contra_paid)
    assert any("is a paid tier" in w for w in warns_cp)


# ============================================================================
# 7. Engine Composite News SEO Audit Tests
# ============================================================================

def test_audit_news_seo_composite_tiers(engine, sample_author, sample_publisher):
    now = datetime.now(timezone.utc)
    pub_iso = (now - timedelta(hours=1)).isoformat()

    # Optimal tier
    req_opt = NewsArticleAuditRequest(
        headline="Senate Committee Advances Landmark Bipartisan Artificial Intelligence Standards Act",
        date_published=pub_iso,
        date_modified=pub_iso,
        dateline="WASHINGTON (AP) --",
        lead_paragraph="WASHINGTON (AP) -- Senate leaders unveiled sweeping bipartisan legislation on Tuesday to regulate high-risk artificial intelligence applications.",
        body_text="\"This framework ensures innovation while protecting national security,\" Senator Jane Smith announced at the morning press conference. " * 35,
        author=sample_author,
        publisher=sample_publisher,
        hero_image_url="https://theglobaltimes.example.com/images/senate-ai-hearing.jpg",
        hero_image_width=1600,
        hero_image_height=900,
        robots_meta="index, follow, max-image-preview:large",
        paywall_config=NewsPaywallConfigInput(
            is_accessible_for_free=False,
            css_selector=".article-paywall-content",
            access_type=NewsPaywallAccessType.SUBSCRIPTION_PAYWALL,
        ),
        original_sources=["https://congress.gov/bill/118-ai-act"],
    )
    res_opt = engine.audit_news_seo(req_opt)
    assert res_opt.composite_score >= 85.0
    assert res_opt.readiness_tier == NewsSEOReadinessTier.OPTIMAL
    assert res_opt.is_google_news_eligible is True
    assert res_opt.is_discover_eligible is True

    # Acceptable tier (e.g. image width under 1200px and headline slightly short)
    req_acc = NewsArticleAuditRequest(
        headline="Senate Panel Approves Sweeping New Federal AI Safety Regulations",
        date_published=pub_iso,
        lead_paragraph="WASHINGTON (AP) -- A Senate panel on Tuesday approved new federal artificial intelligence safety regulations.",
        body_text="Lawmakers voted 14-8 to send the legislation to the full Senate chamber for debate next week. " * 30,
        author=sample_author,
        publisher=sample_publisher,
        hero_image_url="https://example.com/photo.jpg",
        hero_image_width=800,
        hero_image_height=450,
        robots_meta="index, follow",
    )
    res_acc = engine.audit_news_seo(req_acc)
    assert 70.0 <= res_acc.composite_score < 85.0
    assert res_acc.readiness_tier == NewsSEOReadinessTier.ACCEPTABLE
    assert len(res_acc.prioritized_recommendations) > 0

    # Degraded tier (clickbait headline, partial author/publisher, paywall warnings)
    old_iso = (now - timedelta(hours=30)).isoformat()
    req_deg = NewsArticleAuditRequest(
        headline="You Won't Believe What Congress Did to Silicon Valley Tech Giants Yesterday",
        date_published=old_iso,
        lead_paragraph="A quick summary of tech laws passed yesterday by lawmakers in Washington DC.",
        body_text="Some body text reporting on the new legislation and policies enacted yesterday. " * 30,
        author=NewsAuthorInput(name="Staff Correspondent", job_title="Reporter", bio="Experienced tech reporter covering policy."),
        publisher=NewsPublisherInput(name="Daily News", url="https://example.com"),
        hero_image_url="https://example.com/photo.jpg",
        hero_image_width=600,
        hero_image_height=400,
        robots_meta="index, follow",
        paywall_config=NewsPaywallConfigInput(
            is_accessible_for_free=False,
            css_selector="invalid-no-prefix",
            access_type=NewsPaywallAccessType.FREE,
        ),
    )
    res_deg = engine.audit_news_seo(req_deg)
    assert 50.0 <= res_deg.composite_score < 70.0
    assert res_deg.readiness_tier == NewsSEOReadinessTier.DEGRADED

    # Critical tier (all bad)
    req_crit = NewsArticleAuditRequest(
        headline="BAD!!",
        date_published="invalid-date",
        lead_paragraph="A brief lead paragraph that fulfills minimum schema constraints.",
        body_text="A very short body text lacking any sources or quotes that is long enough.",
    )
    res_crit = engine.audit_news_seo(req_crit)
    assert res_crit.composite_score < 50.0
    assert res_crit.readiness_tier == NewsSEOReadinessTier.CRITICAL
    assert res_crit.is_google_news_eligible is False
    assert res_crit.is_discover_eligible is False


# ============================================================================
# 8. Engine Schema Generation Tests
# ============================================================================

def test_generate_news_schema(engine, sample_author, sample_publisher):
    # Complete schema with script tag
    req_full = NewsSchemaGenerateRequest(
        article_type=NewsArticleType.ANALYSIS_NEWS_ARTICLE,
        headline="Analysis: The Strategic Implications of New Federal AI Rules",
        description="An in-depth analysis of how newly passed AI safety rules affect technology infrastructure and cloud deployment.",
        date_published="2026-09-07T08:00:00Z",
        date_modified="2026-09-07T10:30:00Z",
        canonical_url="https://theglobaltimes.example.com/tech/ai-safety-analysis",
        image_urls=["https://theglobaltimes.example.com/images/hero-16x9.jpg"],
        dateline="WASHINGTON (AP) --",
        author=sample_author,
        publisher=sample_publisher,
        paywall_config=NewsPaywallConfigInput(
            is_accessible_for_free=False,
            css_selector=".paywall-barrier-content",
            access_type=NewsPaywallAccessType.SUBSCRIPTION_PAYWALL,
        ),
        include_script_tag=True,
    )
    res_full = engine.generate_news_schema(req_full)
    assert res_full.schema_payload["@type"] == "AnalysisNewsArticle"
    assert res_full.schema_payload["headline"] == req_full.headline
    assert res_full.schema_payload["isAccessibleForFree"] is False
    assert res_full.schema_payload["hasPart"]["cssSelector"] == ".paywall-barrier-content"
    assert res_full.schema_payload["dateline"] == "WASHINGTON (AP) --"
    assert "<script type=\"application/ld+json\">" in res_full.formatted_snippet
    assert len(res_full.validation_warnings) == 0

    # Minimal schema without script tag, missing author, publisher, and images
    req_min = NewsSchemaGenerateRequest(
        article_type=NewsArticleType.NEWS_ARTICLE,
        headline="Minimal Breaking News Bulletin Headline",
        description="A brief description of a breaking event.",
        date_published="2026-09-07T12:00:00Z",
        canonical_url="https://example.com/news/breaking",
        include_script_tag=False,
    )
    res_min = engine.generate_news_schema(req_min)
    assert res_min.schema_payload["@type"] == "NewsArticle"
    assert res_min.schema_payload["isAccessibleForFree"] is True
    assert "<script" not in res_min.formatted_snippet
    assert any("No image_urls" in w for w in res_min.validation_warnings)
    assert any("Missing author" in w for w in res_min.validation_warnings)
    assert any("Missing publisher" in w for w in res_min.validation_warnings)


def test_generate_liveblog_schema(engine, sample_author, sample_publisher):
    # LiveBlog with updates and script tag
    req_lb = LiveBlogGenerateRequest(
        headline="Live Updates: 2026 Global AI Governance Summit Keynotes",
        description="Minute-by-minute real-time reporting from the International AI Governance Summit in Geneva.",
        coverage_start_time="2026-09-07T08:00:00Z",
        coverage_end_time="2026-09-07T18:00:00Z",
        canonical_url="https://theglobaltimes.example.com/live/ai-summit-2026",
        publisher=sample_publisher,
        author=sample_author,
        updates=[
            LiveBlogUpdateInput(
                update_id="update-02",
                headline="Keynote 2: European Commission Unveils Autonomous Agent Guidelines",
                article_body="Delegates gathered as the Commissioner presented binding governance directives for autonomous systems.",
                date_published="2026-09-07T10:30:00Z",
                author_name="Jane Doe",
                update_url="https://theglobaltimes.example.com/live/ai-summit-2026#update-02",
            ),
            LiveBlogUpdateInput(
                update_id="update-01",
                headline="Opening Remarks Begin at Geneva Convention Centre",
                article_body="Summit Chair opened proceedings before an audience of over 2,000 delegates from 65 nations.",
                date_published="2026-09-07T08:30:00Z",
            ),
        ],
        include_script_tag=True,
    )
    res_lb = engine.generate_liveblog_schema(req_lb)
    assert res_lb.schema_payload["@type"] == "LiveBlogPosting"
    assert res_lb.update_count == 2
    assert res_lb.schema_payload["coverageEndTime"] == "2026-09-07T18:00:00Z"
    assert res_lb.schema_payload["liveBlogUpdate"][0]["author"]["name"] == "Jane Doe"
    assert res_lb.schema_payload["liveBlogUpdate"][1]["url"] == "https://theglobaltimes.example.com/live/ai-summit-2026#update-01"
    assert "<script type=\"application/ld+json\">" in res_lb.formatted_snippet
    assert len(res_lb.validation_warnings) == 0

    # LiveBlog with zero updates and without script tag
    req_lb_empty = LiveBlogGenerateRequest(
        headline="Live Updates: Fast-Breaking News Event Pending Updates",
        description="Real-time coverage awaiting inaugural update from correspondents.",
        coverage_start_time="2026-09-07T12:00:00Z",
        canonical_url="https://example.com/live/pending",
        include_script_tag=False,
    )
    res_empty = engine.generate_liveblog_schema(req_lb_empty)
    assert res_empty.update_count == 0
    assert "<script" not in res_empty.formatted_snippet
    assert any("0 updates" in w for w in res_empty.validation_warnings)


def test_get_standards_catalog(engine):
    standards = engine.get_standards_catalog()
    assert "inclusion_criteria" in standards.google_news_spec
    assert standards.google_discover_spec["minimum_image_width_px"] == 1200
    assert "isAccessibleForFree" in standards.paywall_flexible_sampling_spec["property"]
    assert standards.live_blog_spec["schema_type"] == "LiveBlogPosting"


# ============================================================================
# 9. FastAPI Route Integration Tests
# ============================================================================

def test_api_audit_news_article(client, sample_author, sample_publisher):
    now = datetime.now(timezone.utc)
    pub_iso = (now - timedelta(hours=2)).isoformat()
    payload = {
        "headline": "Federal Reserve Signals Interest Rate Stability Amid Balanced Growth Indicators",
        "date_published": pub_iso,
        "date_modified": pub_iso,
        "lead_paragraph": "WASHINGTON (AP) -- The Federal Reserve announced on Wednesday that benchmark interest rates will remain unchanged.",
        "body_text": "\"Our policy stance remains calibrated to support maximum employment and price stability,\" the Fed Chair said. " * 30,
        "dateline": "WASHINGTON (AP) --",
        "author": sample_author.model_dump(),
        "publisher": sample_publisher.model_dump(),
        "hero_image_url": "https://theglobaltimes.example.com/images/fed-meeting.jpg",
        "hero_image_width": 1600,
        "hero_image_height": 900,
        "robots_meta": "index, follow, max-image-preview:large",
        "original_sources": ["https://federalreserve.gov/monetarypolicy"],
    }
    resp = client.post("/api/v1/news/audit", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["composite_score"] >= 80.0
    assert data["readiness_tier"] in ("OPTIMAL", "ACCEPTABLE")
    assert data["is_google_news_eligible"] is True


def test_api_audit_news_article_error(client):
    with patch("src.api.routes.news_seo._engine.audit_news_seo", side_effect=ValueError("Audit computation failed")):
        payload = {
            "headline": "Sample Breaking News Headline for Audit",
            "date_published": "2026-09-07T10:00:00Z",
            "lead_paragraph": "A valid length lead paragraph that meets the minimum word count requirement.",
            "body_text": "Sufficient body text for test purposes. " * 20,
        }
        resp = client.post("/api/v1/news/audit", json=payload)
        assert resp.status_code == 400
        assert "Audit computation failed" in resp.json()["detail"]


def test_api_generate_news_schema(client, sample_author, sample_publisher):
    payload = {
        "article_type": "NewsArticle",
        "headline": "Global Energy Transition Accelerates with New Offshore Wind Milestones",
        "description": "Offshore wind installations reached historic capacity records in the North Sea region.",
        "date_published": "2026-09-07T09:00:00Z",
        "canonical_url": "https://theglobaltimes.example.com/energy/offshore-wind",
        "image_urls": ["https://theglobaltimes.example.com/images/wind-turbines.jpg"],
        "dateline": "OSLO (Reuters) --",
        "author": sample_author.model_dump(),
        "publisher": sample_publisher.model_dump(),
        "include_script_tag": True,
    }
    resp = client.post("/api/v1/news/generate-schema", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["schema_payload"]["@type"] == "NewsArticle"
    assert "<script" in data["formatted_snippet"]


def test_api_generate_news_schema_error(client):
    with patch("src.api.routes.news_seo._engine.generate_news_schema", side_effect=ValueError("Schema synthesis failed")):
        payload = {
            "article_type": "NewsArticle",
            "headline": "Sample Headline for Error Simulation",
            "description": "Sample description text of valid length.",
            "date_published": "2026-09-07T10:00:00Z",
            "canonical_url": "https://example.com/news/1",
        }
        resp = client.post("/api/v1/news/generate-schema", json=payload)
        assert resp.status_code == 400
        assert "Schema synthesis failed" in resp.json()["detail"]


def test_api_generate_liveblog_schema(client, sample_author, sample_publisher):
    payload = {
        "headline": "Live Blog: Historic Aerospace Launch Countdown",
        "description": "Live coverage of the Artemis lunar exploration mission launch.",
        "coverage_start_time": "2026-09-07T06:00:00Z",
        "canonical_url": "https://theglobaltimes.example.com/live/artemis-launch",
        "publisher": sample_publisher.model_dump(),
        "author": sample_author.model_dump(),
        "updates": [
            {
                "update_id": "t-minus-10",
                "headline": "T-Minus 10 Minutes: Propellant Loading Complete",
                "article_body": "Flight controllers have confirmed cryogenic fuel tanks are fully loaded and pressurized.",
                "date_published": "2026-09-07T06:50:00Z",
            }
        ],
        "include_script_tag": False,
    }
    resp = client.post("/api/v1/news/generate-liveblog", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["schema_payload"]["@type"] == "LiveBlogPosting"
    assert data["update_count"] == 1


def test_api_generate_liveblog_schema_error(client):
    with patch("src.api.routes.news_seo._engine.generate_liveblog_schema", side_effect=ValueError("LiveBlog failed")):
        payload = {
            "headline": "Sample LiveBlog for Error Testing",
            "description": "Sample description text of valid length.",
            "coverage_start_time": "2026-09-07T06:00:00Z",
            "canonical_url": "https://example.com/live/err",
        }
        resp = client.post("/api/v1/news/generate-liveblog", json=payload)
        assert resp.status_code == 400
        assert "LiveBlog failed" in resp.json()["detail"]


def test_api_get_standards(client):
    resp = client.get("/api/v1/news/standards")
    assert resp.status_code == 200
    data = resp.json()
    assert "google_news_spec" in data
    assert "google_discover_spec" in data
    assert "paywall_flexible_sampling_spec" in data
    assert "live_blog_spec" in data


def test_api_get_standards_error(client):
    with patch("src.api.routes.news_seo._engine.get_standards_catalog", side_effect=RuntimeError("Catalog unavailable")):
        resp = client.get("/api/v1/news/standards")
        assert resp.status_code == 500
        assert resp.json()["detail"] == "Failed to retrieve news SEO standards."
        assert "Catalog unavailable" not in resp.text
