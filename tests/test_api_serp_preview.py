"""
Unit and Integration Tests for SERP Snippet Preview, Pixel Truncation & Rich Result CTR Engine (TASK-103).

Validates:
- Proportional typographical pixel width calculations (Arial 20px and 14px)
- Device-specific truncation simulation with word-boundary snapping
- URL and breadcrumbs formatting
- Rich result badge simulations (ratings, offers, dates, FAQs)
- Organic CTR scoring heuristics and penalties
- High-CTR title variation generation
- FastAPI REST route endpoints and validation error handling
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routes.serp_preview import (
    calculate_pixel_width_endpoint,
    engine,
    generate_serp_preview_endpoint,
    get_serp_standards_endpoint,
    optimize_title_endpoint,
    router,
)
from src.api.schemas import (
    BreadcrumbItem,
    CtrScoreTier,
    FaqSnippetItem,
    PixelWidthRequest,
    RichSnippetConfig,
    SerpDevice,
    SerpPreviewRequest,
    TitleOptimizeRequest,
)
from src.api.serp_preview_engine import SerpPreviewEngine


@pytest.fixture
def app():
    """Create test FastAPI application with SERP preview router."""
    test_app = FastAPI()
    test_app.include_router(router)
    return test_app


@pytest.fixture
def client(app):
    """Create test client."""
    return TestClient(app)


# ==============================================================================
# Unit Tests: Typographical Pixel Width Calculations
# ==============================================================================

def test_calculate_pixel_width_empty():
    """Empty string returns 0.0px."""
    eng = SerpPreviewEngine()
    assert eng.calculate_pixel_width("") == 0.0
    assert eng.calculate_pixel_width(None) == 0.0


def test_calculate_pixel_width_glyph_proportions():
    """Verify 'W' is significantly wider than 'i' in Arial 20px."""
    eng = SerpPreviewEngine()
    w_px = eng.calculate_pixel_width("W", font_size=20)
    i_px = eng.calculate_pixel_width("i", font_size=20)
    assert w_px > i_px * 3.5
    assert w_px == 19.5
    assert i_px == 4.5


def test_calculate_pixel_width_font_size_scaling():
    """Font size 14px scales to exactly 70% of 20px base."""
    eng = SerpPreviewEngine()
    text = "Search Engine Optimization"
    px_20 = eng.calculate_pixel_width(text, font_size=20)
    px_14 = eng.calculate_pixel_width(text, font_size=14)
    assert px_14 == pytest.approx(round(px_20 * 0.70, 1), abs=0.2)


def test_calculate_pixel_width_unicode_and_emojis():
    """Non-ASCII, CJK, and emojis should use wide character fallback (20px base)."""
    eng = SerpPreviewEngine()
    cjk_px = eng.calculate_pixel_width("谷歌", font_size=20)
    assert cjk_px == 40.0  # 2 chars * 20.0px
    emoji_px = eng.calculate_pixel_width("🚀", font_size=20)
    assert emoji_px == 20.0


def test_calculate_pixel_width_numbers_and_punctuation():
    """Numbers and common symbols calculate accurately."""
    eng = SerpPreviewEngine()
    num_px = eng.calculate_pixel_width("1234567890", font_size=20)
    assert num_px == 110.0
    symbols_px = eng.calculate_pixel_width(" | - [ ] ( )", font_size=20)
    assert symbols_px > 0.0


# ==============================================================================
# Unit Tests: Pixel Truncation Algorithm
# ==============================================================================

def test_truncate_to_pixel_width_fits_completely():
    """Text below limit is not truncated."""
    eng = SerpPreviewEngine()
    text = "Short Page Title"
    rendered, is_trunc, px = eng.truncate_to_pixel_width(text, max_px=600.0, font_size=20)
    assert not is_trunc
    assert rendered == text
    assert px < 600.0


def test_truncate_to_pixel_width_empty():
    """Empty string returns empty non-truncated."""
    eng = SerpPreviewEngine()
    rendered, is_trunc, px = eng.truncate_to_pixel_width("", max_px=600.0)
    assert not is_trunc
    assert rendered == ""
    assert px == 0.0


def test_truncate_to_pixel_width_word_boundary():
    """Long title truncates cleanly at word boundary with ellipsis."""
    eng = SerpPreviewEngine()
    long_title = (
        "The Comprehensive Definitive Guide to Advanced Enterprise Search Engine "
        "Optimization for High-Growth SaaS Companies in 2026 With Examples"
    )
    rendered, is_trunc, px = eng.truncate_to_pixel_width(long_title, max_px=600.0, font_size=20)
    assert is_trunc
    assert rendered.endswith("...")
    assert px <= 600.0
    # Ensure it didn't cut awkwardly with trailing space or punctuation before ellipsis
    without_dots = rendered[:-3]
    assert not without_dots.endswith(" ")
    assert not without_dots.endswith("-")


def test_truncate_to_pixel_width_giant_single_word():
    """Single continuous word without spaces truncates character-wise with ellipsis."""
    eng = SerpPreviewEngine()
    giant_word = "SupercalifragilisticexpialidociousLongUnbrokenWordThatExceedsDesktopBoundary"
    rendered, is_trunc, px = eng.truncate_to_pixel_width(giant_word, max_px=300.0, font_size=20)
    assert is_trunc
    assert rendered.endswith("...")
    assert px <= 300.0


def test_truncate_to_pixel_width_tiny_boundary():
    """When max_px is less than or equal to ellipsis, returns ellipsis."""
    eng = SerpPreviewEngine()
    rendered, is_trunc, px = eng.truncate_to_pixel_width("Any Text", max_px=5.0, font_size=20)
    assert is_trunc
    assert rendered == "..."


# ==============================================================================
# Unit Tests: URL & Breadcrumbs Formatting
# ==============================================================================

def test_format_visible_url_with_breadcrumbs():
    """Explicit breadcrumbs hierarchy is joined with ' › '."""
    eng = SerpPreviewEngine()
    crumbs = [
        BreadcrumbItem(name="Home"),
        BreadcrumbItem(name="Products"),
        BreadcrumbItem(name="Laptops"),
    ]
    formatted = eng.format_visible_url("https://example.com/p/123", breadcrumbs=crumbs)
    assert formatted == "Home › Products › Laptops"


def test_format_visible_url_auto_parse():
    """Parsed URL slugs converted into clean title-cased hierarchy."""
    eng = SerpPreviewEngine()
    url = "https://www.example.com/blog/technical-seo-audit/"
    formatted = eng.format_visible_url(url)
    assert formatted == "example.com › Blog › Technical Seo Audit"


def test_format_visible_url_homepage():
    """Homepage URL returns clean domain."""
    eng = SerpPreviewEngine()
    url = "https://www.example.com"
    assert eng.format_visible_url(url) == "example.com"


def test_format_visible_url_invalid():
    """Fallback on parse failure."""
    eng = SerpPreviewEngine()
    assert eng.format_visible_url("not a url://??") is not None


# ==============================================================================
# Unit Tests: Rich Element Badges
# ==============================================================================

def test_build_rich_elements_complete():
    """Formats stars, pricing, publication date, and FAQ count."""
    eng = SerpPreviewEngine()
    rich = RichSnippetConfig(
        rating_value=4.8,
        review_count=1250,
        price=99.00,
        currency="$",
        availability="InStock",
        published_date="2026-03-01",
        faq_items=[
            FaqSnippetItem(question="Is there a free trial?", answer="Yes, 14 days."),
            FaqSnippetItem(question="Does it support SSO?", answer="Yes."),
        ],
    )
    badges = eng.build_rich_elements(rich)
    assert len(badges) == 4
    assert "★★★★★ 4.8 (1,250 reviews)" in badges[0]
    assert "$99.00 · InStock" in badges[1]
    assert "Published: 2026-03-01" in badges[2]
    assert "FAQ Rich Snippet (2 questions)" in badges[3]


def test_build_rich_elements_none():
    """None config yields empty list."""
    eng = SerpPreviewEngine()
    assert eng.build_rich_elements(None) == []


# ==============================================================================
# Unit Tests: Organic CTR Scoring Heuristics
# ==============================================================================

def test_score_ctr_ideal_high_performing():
    """Ideal title and description with rich snippets scores EXCELLENT."""
    eng = SerpPreviewEngine()
    score, tier, factors, suggestions = eng.score_ctr(
        title="10 Best SEO Tools [2026 Review] | AgencyMaster",
        description="Discover the top 10 verified search optimization platforms with comprehensive benchmark comparisons and pricing details for modern technical teams.",
        desktop_title_px=520.0,
        desktop_title_truncated=False,
        mobile_title_truncated=False,
        rich=RichSnippetConfig(rating_value=4.9, review_count=350),
        brand_name="AgencyMaster",
    )
    assert score >= 80.0
    assert tier == CtrScoreTier.EXCELLENT
    factor_names = [f.factor_name for f in factors]
    assert "Numeric Hook Included" in factor_names
    assert "Freshness Year Anchor" in factor_names
    assert "Curiosity Brackets / Parentheses" in factor_names
    assert "Star Rating Schema Present" in factor_names
    assert "Clean Brand Formatting" in factor_names


def test_score_ctr_truncated_desktop_and_mobile():
    """Truncation applies severe negative penalties."""
    eng = SerpPreviewEngine()
    score, tier, factors, suggestions = eng.score_ctr(
        title="Very Long Title That Gets Cut Off Everywhere In Search Results Extremely Badly",
        description=None,
        desktop_title_px=650.0,
        desktop_title_truncated=True,
        mobile_title_truncated=True,
    )
    factor_names = [f.factor_name for f in factors]
    assert "Desktop Title Truncation" in factor_names
    assert "Mobile Title Truncation" in factor_names
    assert "Missing Meta Description" in factor_names
    assert score < 50.0
    assert tier == CtrScoreTier.POOR
    assert any("Shorten title" in s for s in suggestions)
    assert any("meta description" in s for s in suggestions)


def test_score_ctr_all_caps_and_punctuation_spam():
    """ALL CAPS and multiple exclamation marks trigger spam penalties."""
    eng = SerpPreviewEngine()
    score, tier, factors, suggestions = eng.score_ctr(
        title="BUY CHEAP HOSTING NOW!!! BEST DEAL EVER???",
        description="Hosting description text.",
        desktop_title_px=450.0,
        desktop_title_truncated=False,
        mobile_title_truncated=False,
    )
    factor_names = [f.factor_name for f in factors]
    assert "Excessive ALL-CAPS Words" in factor_names
    assert "Excessive Punctuation Spam" in factor_names


def test_score_ctr_keyword_stuffing():
    """Keyword repetition triggers stuffing penalty."""
    eng = SerpPreviewEngine()
    score, tier, factors, suggestions = eng.score_ctr(
        title="Buy Shoes Online Shoes Cheap Shoes Store",
        description="A nice shoes description for searching.",
        desktop_title_px=450.0,
        desktop_title_truncated=False,
        mobile_title_truncated=False,
    )
    factor_names = [f.factor_name for f in factors]
    assert "Keyword Repetition / Stuffing" in factor_names


def test_score_ctr_undersized_title():
    """Very short title receives undersized penalty."""
    eng = SerpPreviewEngine()
    score, tier, factors, suggestions = eng.score_ctr(
        title="Home",
        description="Some description.",
        desktop_title_px=60.0,
        desktop_title_truncated=False,
        mobile_title_truncated=False,
    )
    factor_names = [f.factor_name for f in factors]
    assert "Undersized Title Tag" in factor_names


def test_score_ctr_long_description():
    """Excessive description receives truncation penalty."""
    eng = SerpPreviewEngine()
    long_desc = "A " * 300
    score, tier, factors, suggestions = eng.score_ctr(
        title="A Normal Title Tag Here For Testing",
        description=long_desc,
        desktop_title_px=400.0,
        desktop_title_truncated=False,
        mobile_title_truncated=False,
    )
    factor_names = [f.factor_name for f in factors]
    assert "Desktop Description Truncation" in factor_names


# ==============================================================================
# Unit Tests: Full Preview Generation
# ==============================================================================

def test_generate_preview_complete():
    """Generates complete desktop and mobile preview models."""
    eng = SerpPreviewEngine()
    req = SerpPreviewRequest(
        title="7 Proven SEO Strategies for 2026 [Checklist] | RankBoost",
        description="Learn actionable technical SEO strategies that drive organic rankings, optimize Core Web Vitals, and improve crawl efficiency.",
        url="https://rankboost.io/guides/technical-seo-strategies/",
        brand_name="RankBoost",
        rich_snippet=RichSnippetConfig(
            rating_value=4.8,
            review_count=98,
            price=29.99,
            currency="$",
            availability="InStock",
            faq_items=[FaqSnippetItem(question="Q1", answer="A1")],
        ),
    )
    res = eng.generate_preview(req)
    assert res.desktop_preview.title_pixel_width > 0
    assert not res.desktop_preview.title_truncated
    assert res.desktop_preview.visible_url == "rankboost.io › Guides › Technical Seo Strategies"
    assert len(res.desktop_preview.rich_elements_rendered) == 3
    assert res.ctr_score > 70.0
    assert res.summary is not None


# ==============================================================================
# Unit Tests: Title Optimization Variations
# ==============================================================================

def test_optimize_title_variations():
    """Generates varied strategies guaranteed within boundaries."""
    eng = SerpPreviewEngine()
    req = TitleOptimizeRequest(
        title="How to do Keyword Research for Content Strategy",
        target_keyword="Keyword Research",
        brand_name="SearchPro",
        device=SerpDevice.DESKTOP,
    )
    res = eng.optimize_title(req)
    assert len(res.variations) >= 4
    strategies = [v.strategy for v in res.variations]
    assert any("Front-Loaded" in s for s in strategies)
    assert any("Freshness Year" in s for s in strategies)
    assert any("Mobile-Safe" in s for s in strategies)

    for var in res.variations:
        assert var.pixel_width <= 600.0
        assert var.fits_desktop


def test_optimize_title_without_keyword():
    """Handles optimization when target keyword is omitted."""
    eng = SerpPreviewEngine()
    req = TitleOptimizeRequest(
        title="Mastering Modern SEO",
        brand_name="",
        device=SerpDevice.MOBILE,
    )
    res = eng.optimize_title(req)
    assert len(res.variations) >= 4


# ==============================================================================
# Unit Tests: Standards Catalog
# ==============================================================================

def test_get_standards_catalog():
    """Returns official benchmarks and guidelines."""
    eng = SerpPreviewEngine()
    cat = eng.get_standards_catalog()
    assert cat.pixel_limits["desktop"]["title_max_pixels"] == 600.0
    assert cat.pixel_limits["mobile"]["title_max_pixels"] == 540.0
    assert len(cat.ctr_power_words) > 10
    assert "desktop_title_truncation" in cat.ctr_penalties
    assert "AggregateRating" in cat.rich_snippet_types
    assert len(cat.best_practices) >= 5


# ==============================================================================
# Integration Tests: FastAPI Router Endpoints
# ==============================================================================

def test_route_preview_success(client):
    """POST /api/v1/serp-preview/preview returns 200 OK."""
    payload = {
        "title": "Top 5 Headless CMS Solutions [2026] | TechRadar",
        "description": "Compare modern headless CMS platforms for developer velocity and performance.",
        "url": "https://techradar.com/software/headless-cms/",
        "brand_name": "TechRadar",
    }
    response = client.post("/api/v1/serp-preview/preview", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "desktop_preview" in data
    assert "mobile_preview" in data
    assert "ctr_score" in data
    assert data["desktop_preview"]["title_max_pixels"] == 600.0


def test_route_preview_validation_empty_title(client):
    """POST /api/v1/serp-preview/preview with empty title returns 422."""
    payload = {
        "title": "",
        "url": "https://example.com",
    }
    response = client.post("/api/v1/serp-preview/preview", json=payload)
    assert response.status_code == 422


def test_route_optimize_title_success(client):
    """POST /api/v1/serp-preview/optimize-title returns 200 OK."""
    payload = {
        "title": "The Complete Guide to Technical SEO Auditing",
        "target_keyword": "Technical SEO Audit",
        "brand_name": "SiteAudit",
        "device": "desktop",
    }
    response = client.post("/api/v1/serp-preview/optimize-title", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert len(data["variations"]) >= 4
    assert data["original_pixel_width"] > 0


def test_route_optimize_title_validation_empty(client):
    """POST /api/v1/serp-preview/optimize-title with empty title returns 422."""
    response = client.post("/api/v1/serp-preview/optimize-title", json={"title": ""})
    assert response.status_code == 422


def test_route_pixel_width_success(client):
    """POST /api/v1/serp-preview/pixel-width returns 200 OK."""
    payload = {
        "text": "Hello World",
        "font_size": 20,
    }
    response = client.post("/api/v1/serp-preview/pixel-width", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["pixel_width"] > 0
    assert data["character_count"] == 11
    assert data["average_pixels_per_char"] > 0


def test_route_pixel_width_validation_empty(client):
    """POST /api/v1/serp-preview/pixel-width with empty text returns 422."""
    response = client.post("/api/v1/serp-preview/pixel-width", json={"text": ""})
    assert response.status_code == 422


def test_route_standards_success(client):
    """GET /api/v1/serp-preview/standards returns 200 OK."""
    response = client.get("/api/v1/serp-preview/standards")
    assert response.status_code == 200
    data = response.json()
    assert "pixel_limits" in data
    assert "ctr_power_words" in data


# ==============================================================================
# Negative & Route Error Handling (100% Branch Coverage)
# ==============================================================================

@pytest.mark.asyncio
async def test_route_direct_coroutine_validation_branches():
    """Test router internal error paths directly via coroutine invocation."""
    from fastapi import HTTPException

    # 1. Preview with whitespace-only title
    req_bad_title = SerpPreviewRequest(title="   ", url="https://example.com")
    with pytest.raises(HTTPException) as exc_info:
        await generate_serp_preview_endpoint(req_bad_title)
    assert exc_info.value.status_code == 400

    # 2. Preview with whitespace-only URL
    req_bad_url = SerpPreviewRequest(title="Valid Title", url="   ")
    with pytest.raises(HTTPException) as exc_info:
        await generate_serp_preview_endpoint(req_bad_url)
    assert exc_info.value.status_code == 400

    # 3. Optimize title with whitespace-only title
    req_opt_bad = TitleOptimizeRequest(title="   ")
    with pytest.raises(HTTPException) as exc_info:
        await optimize_title_endpoint(req_opt_bad)
    assert exc_info.value.status_code == 400

    # 4. Pixel width with empty text
    px_res = await calculate_pixel_width_endpoint(PixelWidthRequest(text="Valid", font_size=20))
    assert px_res.pixel_width > 0

    # 5. Standards endpoint
    standards_res = await get_serp_standards_endpoint()
    assert standards_res is not None


@pytest.mark.asyncio
async def test_route_exception_handling_500(monkeypatch):
    """Verify HTTP 500 error wrappers when engine raises unhandled exception."""
    from fastapi import HTTPException

    # 1. Preview 500
    def mock_gen_fail(req):
        raise RuntimeError("Simulated preview failure")

    monkeypatch.setattr(engine, "generate_preview", mock_gen_fail)
    with pytest.raises(HTTPException) as exc_info:
        await generate_serp_preview_endpoint(SerpPreviewRequest(title="Valid", url="https://example.com"))
    assert exc_info.value.status_code == 500

    # 2. Optimize 500
    def mock_opt_fail(req):
        raise RuntimeError("Simulated optimization failure")

    monkeypatch.setattr(engine, "optimize_title", mock_opt_fail)
    with pytest.raises(HTTPException) as exc_info:
        await optimize_title_endpoint(TitleOptimizeRequest(title="Valid"))
    assert exc_info.value.status_code == 500

    # 3. Pixel width 500
    def mock_px_fail(text, font_size):
        raise RuntimeError("Simulated pixel failure")

    monkeypatch.setattr(engine, "calculate_pixel_width", mock_px_fail)
    with pytest.raises(HTTPException) as exc_info:
        await calculate_pixel_width_endpoint(PixelWidthRequest(text="Valid", font_size=20))
    assert exc_info.value.status_code == 500

    # 4. Standards 500
    def mock_cat_fail():
        raise RuntimeError("Simulated catalog failure")

    monkeypatch.setattr(engine, "get_standards_catalog", mock_cat_fail)
    with pytest.raises(HTTPException) as exc_info:
        await get_serp_standards_endpoint()
    assert exc_info.value.status_code == 500


def test_engine_additional_edge_cases():
    """Test engine edge cases for 100% branch coverage."""
    eng = SerpPreviewEngine()

    # 1. format_visible_url exception handling
    class BadURL:
        def __str__(self):
            raise ValueError("Bad string representation")

    bad_url = BadURL()
    assert eng.format_visible_url(bad_url) is bad_url

    # 2. format_visible_url with empty breadcrumb names
    assert eng.format_visible_url("https://example.com", breadcrumbs=[BreadcrumbItem(name=" ")]) == "example.com"


    # 3. RichSnippetConfig with price but no availability
    rich_no_avail = RichSnippetConfig(price=19.99, availability=None)
    badges = eng.build_rich_elements(rich_no_avail)
    assert len(badges) == 1
    assert "19.99" in badges[0]


    # 4. Unmapped ASCII char in calculate_pixel_width
    unmapped_ascii = chr(1)  # ASCII control character
    px_val = eng.calculate_pixel_width(unmapped_ascii, font_size=20)
    assert px_val == eng.DEFAULT_ASCII_WIDTH

    # 5. Truncation loop with wide and unmapped ASCII characters
    mixed_str = "Short " + ("A" * 20) + "世界" + (chr(2) * 10) + " trailing end text"
    t_out, t_trunc, t_px = eng.truncate_to_pixel_width(mixed_str, max_px=250.0, font_size=20)
    assert t_trunc is True
    assert t_px <= 250.0

    # 6. Structured delimiter without brand_name match
    _, _, factors, _ = eng.score_ctr(
        title="Comprehensive Python Tutorial | TechDocs",
        description="A great comprehensive tutorial for python programmers.",
        desktop_title_px=500.0,
        desktop_title_truncated=False,
        mobile_title_truncated=False,
        brand_name=None,
    )
    factor_names = [f.factor_name for f in factors]
    assert "Structured Delimiter Present" in factor_names

    # 7. Rich snippet breadcrumbs factor
    rich_bc = RichSnippetConfig(breadcrumbs=[BreadcrumbItem(name="Home"), BreadcrumbItem(name="Docs")])
    _, _, bc_factors, _ = eng.score_ctr(
        title="TechDocs Python Guide",
        description="Guide to python.",
        desktop_title_px=480.0,
        desktop_title_truncated=False,
        mobile_title_truncated=False,
        rich=rich_bc,
    )
    bc_factor_names = [f.factor_name for f in bc_factors]
    assert "Breadcrumb Hierarchy Schema" in bc_factor_names

    # 8. Score tiers: GOOD and AVERAGE
    # Score 56.0 -> AVERAGE (50 + 6 optimal coverage)
    score_avg, tier_avg, _, _ = eng.score_ctr(
        title="Generic Guide to Modern Cloud Architecture",
        description="A nice overview of modern cloud architecture concepts.",
        desktop_title_px=500.0,
        desktop_title_truncated=False,
        mobile_title_truncated=False,
    )
    assert tier_avg == CtrScoreTier.AVERAGE
    assert 50.0 <= score_avg < 65.0

    # Score ~72.0 -> GOOD
    score_good, tier_good, _, _ = eng.score_ctr(
        title="10 Cloud Architecture Tips for Web Applications",
        description="A comprehensive guide to modern cloud architecture concepts and best practices for engineers.",
        desktop_title_px=500.0,
        desktop_title_truncated=False,
        mobile_title_truncated=False,
    )
    assert tier_good == CtrScoreTier.GOOD
    assert 65.0 <= score_good < 80.0


    # 9. Title variations when title already has a number (Curiosity Qualifier Hook)
    req_num = TitleOptimizeRequest(title="Top 7 SEO Strategies")
    opt_resp = eng.optimize_title(req_num)
    strategies = [v.strategy for v in opt_resp.variations]
    assert "Curiosity Qualifier Hook" in strategies


def test_functional_aliases():
    """Verify module-level functional wrappers in serp_preview_engine."""
    from src.api.serp_preview_engine import (
        generate_serp_preview,
        get_serp_standards,
        measure_pixel_width,
        optimize_serp_title,
    )

    # 1. generate_serp_preview
    prev_req = SerpPreviewRequest(
        title="Functional Preview Title - Best Guide",
        description="This is a test description for the functional wrapper.",
        url="https://example.com/functional-test",
    )
    prev_resp = generate_serp_preview(prev_req)
    assert prev_resp.desktop_preview.title_pixel_width > 0

    # 2. optimize_serp_title
    opt_req = TitleOptimizeRequest(title="Functional Title Optimization Test")
    opt_resp = optimize_serp_title(opt_req)
    assert len(opt_resp.variations) >= 3

    # 3. measure_pixel_width
    px_req = PixelWidthRequest(text="Functional Measure Test", font_size=20)
    px_resp = measure_pixel_width(px_req)
    assert px_resp.pixel_width > 0
    assert px_resp.character_count == len(px_req.text)

    # 4. get_serp_standards
    standards = get_serp_standards()
    assert "desktop" in standards.pixel_limits


@pytest.mark.asyncio
async def test_route_pixel_width_empty_validation_branch():
    """Test calculate_pixel_width_endpoint with empty text via model_construct."""
    from fastapi import HTTPException

    req_empty = PixelWidthRequest.model_construct(text="", font_size=20)
    with pytest.raises(HTTPException) as exc_info:
        await calculate_pixel_width_endpoint(req_empty)
    assert exc_info.value.status_code == 400
    assert "Text string cannot be empty" in exc_info.value.detail
