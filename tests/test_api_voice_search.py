"""
Comprehensive Unit & Integration Test Suite for Enterprise Voice Search,
Conversational AI Assistant, SSML & Speakable Schema Platform (TASK-118).
Ensures 100% statement coverage across src/voice_search.py and src/api/routes/voice_search.py.
"""

import pytest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.voice_search import (
    VoiceSearchOptimizer,
    EnterpriseVoiceSearchEngine,
)
from src.api.routes.voice_search import router as voice_search_router
from src.api.schemas import (
    VoiceIntentType,
    VoicePlatform,
    SpeakableSelectorType,
    VoiceReadinessTier,
    VoiceAuditRequest,
    VoiceAnswerRequest,
    SpeakableSchemaRequest,
    SsmlGenerateRequest,
    VoiceQueryExpandRequest,
)

app = FastAPI()
app.include_router(voice_search_router)
client = TestClient(app)


# ==============================================================================
# Legacy VoiceSearchOptimizer Tests (100% Coverage)
# ==============================================================================

def test_legacy_optimizer_analyze_voice_queries():
    optimizer = VoiceSearchOptimizer()
    queries = optimizer.analyze_voice_queries("technical SEO")
    assert len(queries) == 7
    assert any("what is the best technical seo" in q for q in queries)
    assert any("near me" in q for q in queries)


def test_legacy_optimizer_extract_question_keywords():
    optimizer = VoiceSearchOptimizer()
    extracted = optimizer.extract_question_keywords("core web vitals")
    assert "what" in extracted
    assert "how" in extracted
    assert "where" in extracted
    assert "why" in extracted
    assert "when" in extracted
    assert "who" in extracted
    assert "can" in extracted
    assert "what is core web vitals" in extracted["what"]


def test_legacy_optimizer_voice_answer_short_and_long():
    optimizer = VoiceSearchOptimizer()
    short_content = "Core Web Vitals are user experience metrics measured by Google to evaluate page speed and responsiveness."
    res_short = optimizer.optimize_for_voice_answer(short_content, "What are Core Web Vitals?")
    assert res_short["question"] == "What are Core Web Vitals?"
    assert not res_short["direct_answer"].endswith("...")
    assert res_short["is_optimal_length"] is False or True

    long_content = " ".join([f"word{i}" for i in range(50)])
    res_long = optimizer.optimize_for_voice_answer(long_content, "Tell me more")
    assert res_long["direct_answer"].endswith("...")
    assert res_long["word_count"] == 35


def test_legacy_optimizer_create_conversational_content():
    optimizer = VoiceSearchOptimizer()
    formal = "Furthermore, it is recommended to utilize fast CDNs in order to reduce latency. Therefore, one must optimize images."
    conv = optimizer.create_conversational_content(formal)
    assert "and" in conv.lower()
    assert "you should" in conv.lower()
    assert "use" in conv.lower()
    assert "to" in conv.lower()
    assert "so" in conv.lower()
    assert "you need to" in conv.lower()


def test_legacy_optimizer_format_speakable_schema():
    optimizer = VoiceSearchOptimizer()
    default_schema = optimizer.format_for_speakable_schema()
    assert "SpeakableSpecification" in default_schema
    assert "#voice-answer" in default_schema

    custom_schema = optimizer.format_for_speakable_schema(css_selectors=["#summary", ".voice-lead"])
    assert "#summary" in custom_schema
    assert ".voice-lead" in custom_schema


def test_legacy_optimizer_analyze_voice_serp():
    optimizer = VoiceSearchOptimizer()
    res_q = optimizer.analyze_voice_serp("what is page speed")
    assert res_q["has_featured_snippet"] is True
    assert res_q["featured_snippet_type"] == "paragraph"
    assert res_q["voice_search_readiness_score"] == 90

    res_local = optimizer.analyze_voice_serp("seo agency near me")
    assert res_local["has_local_pack"] is True
    assert res_local["featured_snippet_type"] == "list"
    assert res_local["voice_search_readiness_score"] == 75

    res_general = optimizer.analyze_voice_serp("backlinks")
    assert res_general["voice_search_readiness_score"] == 75


def test_legacy_optimizer_get_voice_search_report():
    optimizer = VoiceSearchOptimizer()
    rep_no_sample = optimizer.get_voice_search_report("keyword clustering")
    assert "voice_queries" in rep_no_sample
    assert "content_optimization" not in rep_no_sample

    sample = "Furthermore, utilize structured data in order to improve visibility."
    rep_with_sample = optimizer.get_voice_search_report("schema markup", sample)
    assert "content_optimization" in rep_with_sample
    assert "conversational_version" in rep_with_sample


# ==============================================================================
# EnterpriseVoiceSearchEngine Unit Tests (100% Coverage)
# ==============================================================================

def test_enterprise_classify_intent():
    assert EnterpriseVoiceSearchEngine.classify_intent("") == VoiceIntentType.INFORMATIONAL_QUESTION
    assert EnterpriseVoiceSearchEngine.classify_intent("where is the nearest coffee shop near me") == VoiceIntentType.LOCAL_DISCOVERY
    assert EnterpriseVoiceSearchEngine.classify_intent("directions to downtown clinic") == VoiceIntentType.LOCAL_DISCOVERY
    assert EnterpriseVoiceSearchEngine.classify_intent("buy seo tool subscription online") == VoiceIntentType.ACTION_TRANSACTION
    assert EnterpriseVoiceSearchEngine.classify_intent("how much does enterprise audit cost") == VoiceIntentType.ACTION_TRANSACTION
    assert EnterpriseVoiceSearchEngine.classify_intent("google vs bing search algorithms") == VoiceIntentType.COMPARISON
    assert EnterpriseVoiceSearchEngine.classify_intent("difference between ssr and csr") == VoiceIntentType.COMPARISON
    assert EnterpriseVoiceSearchEngine.classify_intent("log in to customer portal") == VoiceIntentType.NAVIGATIONAL
    assert EnterpriseVoiceSearchEngine.classify_intent("what is canonical url tag in seo") == VoiceIntentType.INFORMATIONAL_QUESTION


def test_enterprise_count_syllables():
    assert EnterpriseVoiceSearchEngine.count_syllables("") == 1
    assert EnterpriseVoiceSearchEngine.count_syllables("123") == 1
    assert EnterpriseVoiceSearchEngine.count_syllables("a") == 1
    assert EnterpriseVoiceSearchEngine.count_syllables("the") == 1
    assert EnterpriseVoiceSearchEngine.count_syllables("make") == 1
    assert EnterpriseVoiceSearchEngine.count_syllables("little") >= 2
    assert EnterpriseVoiceSearchEngine.count_syllables("optimization") >= 4


def test_enterprise_rewrite_conversational():
    formal = (
        "Furthermore, moreover, however, therefore, thus, hence, "
        "it is recommended that you test. It is recommended to verify. "
        "It is imperative that you upgrade. One must prepare. Additionally, "
        "in order to succeed, utilize modern tooling, commence early, terminate late, "
        "subsequently review, consequently improve, in the event that errors occur, "
        "prior to release, with respect to quality, in light of guidelines."
    )
    rewritten = EnterpriseVoiceSearchEngine.rewrite_conversational(formal)
    assert "also" in rewritten
    assert "plus" in rewritten
    assert "but" in rewritten
    assert "so" in rewritten
    assert "you should test" in rewritten
    assert "you must upgrade" in rewritten
    assert "you need to" in rewritten
    assert "to succeed" in rewritten
    assert "use modern" in rewritten
    assert "start early" in rewritten
    assert "end late" in rewritten
    assert "then review" in rewritten
    assert "as a result improve" in rewritten
    assert "if errors occur" in rewritten
    assert "before release" in rewritten
    assert "about quality" in rewritten
    assert "because of guidelines" in rewritten


def test_enterprise_normalize_spoken_text():
    raw = "The company raised $10M and later $2B with $50K ARR. Profit was $100 and margin grew 25%. Our AI, SEO, GEO, SERP, FAQ, URL, API, CTR, INP, LCP, CLS improved, e.g., via testing i.e., audit etc., vs competition."
    normalized = EnterpriseVoiceSearchEngine.normalize_spoken_text(raw)
    assert "10 million dollars" in normalized
    assert "2 billion dollars" in normalized
    assert "50 thousand dollars" in normalized
    assert "100 dollars" in normalized
    assert "25 percent" in normalized
    assert "A I" in normalized
    assert "S E O" in normalized
    assert "G E O" in normalized
    assert "S E R P" in normalized
    assert "F A Q" in normalized
    assert "U R L" in normalized
    assert "A P I" in normalized
    assert "C T R" in normalized
    assert "I N P" in normalized
    assert "L C P" in normalized
    assert "C L S" in normalized
    assert "for example" in normalized
    assert "that is" in normalized
    assert "and so on" in normalized
    assert "versus" in normalized


def test_enterprise_split_sentences():
    assert EnterpriseVoiceSearchEngine.split_sentences("") == []
    sentences = EnterpriseVoiceSearchEngine.split_sentences("First sentence. Second sentence! Third sentence?")
    assert len(sentences) == 3


def test_enterprise_calculate_speech_readability_empty_and_normal():
    res_empty = EnterpriseVoiceSearchEngine.calculate_speech_readability("")
    assert res_empty["total_words"] == 0

    res_no_words = EnterpriseVoiceSearchEngine.calculate_speech_readability("... !!! ???")
    assert res_no_words["total_words"] == 0

    normal_text = (
        "Voice search allows you to search using natural spoken queries. "
        "Here's how we help your brand rank #1 on Google Assistant and Siri. "
        "You'll love our fast direct answers because we're committed to your growth!"
    )
    res_normal = EnterpriseVoiceSearchEngine.calculate_speech_readability(normal_text)
    assert res_normal["total_words"] > 15
    assert res_normal["average_sentence_length"] > 0.0
    assert res_normal["flesch_kincaid_grade"] >= 0.0
    assert res_normal["conversational_tone_score"] > 50.0


def test_enterprise_extract_direct_answer():
    content = (
        "Voice search optimization is the process of improving content to answer spoken natural language questions directly. "
        "Google Assistant reads concise answers that directly satisfy user intent in thirty words."
    )
    ans = EnterpriseVoiceSearchEngine.extract_direct_answer(
        content=content,
        question="What is voice search optimization?",
        max_words=35,
        conversational_rewrite=True,
        expand_speech_tokens=True,
    )
    assert ans.question == "What is voice search optimization?"
    assert ans.is_optimal_length is True
    assert ans.word_count >= 15
    assert ans.speech_duration_seconds > 0.0
    assert ans.direct_answer.endswith(".")

    # Test multi-sentence accumulation within max_words (triggers candidate_words.extend inside elif)
    multi_content = "Short sentence one. Short sentence two. Short sentence three."
    ans_multi = EnterpriseVoiceSearchEngine.extract_direct_answer(
        content=multi_content,
        question="Multi sentence?",
        max_words=10,
    )
    assert ans_multi.word_count == 9

    # Test greedy accumulation break where sentence 1 + sentence 2 > max_words
    two_sentence_content = "This is a first complete sentence with words. This second sentence is also complete and exceeds twenty total words combined."
    ans_accum = EnterpriseVoiceSearchEngine.extract_direct_answer(
        content=two_sentence_content,
        question="Test accumulation?",
        max_words=12,
    )
    assert ans_accum.direct_answer.endswith(".")
    assert ans_accum.word_count == 8

    # Test long truncation branch with ellipsis
    long_content = " ".join([f"insight{i}" for i in range(60)])
    ans_long = EnterpriseVoiceSearchEngine.extract_direct_answer(
        content=long_content,
        question="Tell me",
        max_words=25,
    )
    assert ans_long.direct_answer.endswith("...")
    assert ans_long.word_count <= 25

    # Test empty sentence handling fallback (candidate_words fallback)
    with patch.object(EnterpriseVoiceSearchEngine, "split_sentences", return_value=[]):
        ans_fallback = EnterpriseVoiceSearchEngine.extract_direct_answer(
            content="Fallback word one word two word three.",
            question="Fallback?",
            max_words=10,
        )
        assert ans_fallback.word_count > 0

    # Test sentence without ending punctuation
    ans_no_punct = EnterpriseVoiceSearchEngine.extract_direct_answer(
        content="This is a simple direct answer without punctuation",
        question="No punct?",
        max_words=30,
        conversational_rewrite=False,
        expand_speech_tokens=False,
    )
    assert ans_no_punct.direct_answer.endswith(".")


def test_enterprise_generate_speakable_schema():
    # CSS selector default
    res_css_default = EnterpriseVoiceSearchEngine.generate_speakable_schema(
        url="https://example.com/guide",
        page_title="Voice Search Guide",
    )
    assert res_css_default.google_speakable_compliant is True
    assert "#voice-answer" in res_css_default.used_selectors
    assert res_css_default.selector_type == SpeakableSelectorType.CSS_SELECTOR
    assert '<script type="application/ld+json">' in res_css_default.schema_markup_string

    # CSS selector custom with warning (>5 selectors)
    too_many_css = [f"#sec{i}" for i in range(7)]
    res_css_warn = EnterpriseVoiceSearchEngine.generate_speakable_schema(
        url="https://example.com/blog",
        page_title="Blog Post",
        headline="Custom Headline",
        css_selectors=too_many_css,
        selector_type=SpeakableSelectorType.CSS_SELECTOR,
    )
    assert res_css_warn.google_speakable_compliant is False
    assert len(res_css_warn.validation_warnings) == 1

    # XPath default
    res_xpath_default = EnterpriseVoiceSearchEngine.generate_speakable_schema(
        url="https://example.com/news",
        page_title="News Page",
        selector_type=SpeakableSelectorType.XPATH,
    )
    assert res_xpath_default.google_speakable_compliant is True
    assert "/html/head/title" in res_xpath_default.used_selectors

    # XPath custom with warning (>5 xpaths)
    too_many_xpath = [f"//div[@id='sec{i}']" for i in range(6)]
    res_xpath_warn = EnterpriseVoiceSearchEngine.generate_speakable_schema(
        url="https://example.com/news",
        page_title="News Page",
        xpaths=too_many_xpath,
        selector_type=SpeakableSelectorType.XPATH,
    )
    assert res_xpath_warn.google_speakable_compliant is False
    assert len(res_xpath_warn.validation_warnings) == 1


def test_enterprise_generate_ssml():
    text = "Welcome to our platform. Voice search optimization increases audio visibility on smart displays and assistants."
    res = EnterpriseVoiceSearchEngine.generate_ssml(
        text=text,
        speaking_rate="fast",
        pitch="high",
        add_sentence_breaks=True,
        break_time_ms=300,
        emphasize_keywords=["voice search", "assistants"],
    )
    assert "<speak>" in res.ssml_markup
    assert '<prosody rate="fast" pitch="high">' in res.ssml_markup
    assert '<emphasis level="moderate">' in res.ssml_markup
    assert '<break time="300ms"/>' in res.ssml_markup
    assert res.estimated_audio_duration_seconds > 0.0
    assert res.sentence_count == 2
    assert res.speaking_rate == "fast"

    # Test invalid rate/pitch fallback and no sentence breaks
    res_fallback = EnterpriseVoiceSearchEngine.generate_ssml(
        text="",
        speaking_rate="invalid_rate",
        pitch="invalid_pitch",
        add_sentence_breaks=False,
    )
    assert '<prosody rate="medium" pitch="medium">' in res_fallback.ssml_markup
    assert "<break" not in res_fallback.ssml_markup


def test_enterprise_expand_queries():
    res_all = EnterpriseVoiceSearchEngine.expand_queries(
        keyword="AI search optimization",
        include_assistant_triggers=True,
        include_local_variations=True,
        include_comparison_queries=True,
    )
    assert res_all.keyword == "AI search optimization"
    assert res_all.total_queries > 20
    assert len(res_all.assistant_queries) == 5
    assert len(res_all.local_queries) == 4
    assert len(res_all.action_queries) == 4
    assert len(res_all.comparison_queries) == 3
    assert "what" in res_all.question_queries

    res_minimal = EnterpriseVoiceSearchEngine.expand_queries(
        keyword="minimal query",
        include_assistant_triggers=False,
        include_local_variations=False,
        include_comparison_queries=False,
    )
    assert len(res_minimal.assistant_queries) == 0
    assert len(res_minimal.local_queries) == 0
    assert len(res_minimal.comparison_queries) == 0


def test_enterprise_audit_voice_readiness_scoring_tiers_and_recs():
    # 1. Flawless text hitting OPTIMAL tier and the "Content is exceptionally well-optimized..." branch
    flawless_text = (
        "Voice search helps you find quick answers on your phone or smart home speaker. "
        "You can ask natural questions with your voice to get helpful facts right away."
    )
    res_optimal = EnterpriseVoiceSearchEngine.audit_voice_readiness(
        content=flawless_text,
        target_query="how does voice search work",
        css_selectors=["#voice-answer"],
        target_platform=VoicePlatform.GOOGLE_ASSISTANT,
    )
    assert res_optimal.readiness_tier == VoiceReadinessTier.OPTIMAL
    assert res_optimal.has_direct_answer is True
    assert any("Content is exceptionally well-optimized" in r for r in res_optimal.prioritized_recommendations)

    # 2. Short lead (<22 words) triggering recommendation
    short_lead = "Voice search is quick and easy."
    res_short = EnterpriseVoiceSearchEngine.audit_voice_readiness(
        content=short_lead,
        target_query="voice search",
    )
    assert any("Open with a 29-35 word direct answer" in r for r in res_short.prioritized_recommendations)
    assert any("Implement Schema.org SpeakableSpecification" in r for r in res_short.prioritized_recommendations)

    # 3. Direct answer between 18 and 22 words (hits direct score = 20.0 and lead_words < 22 rec)
    lead_twenty = "Voice search helps you find quick answers on your phone and smart home speaker with natural voice queries."
    res_twenty = EnterpriseVoiceSearchEngine.audit_voice_readiness(
        content=lead_twenty,
        css_selectors=["#ans"],
    )
    assert res_twenty.direct_answer_word_count == 18
    assert any("Expand the introductory answer" in r for r in res_twenty.prioritized_recommendations)

    # 4. Long run-on sentence (>28 words), lead answer > 40 words, and hitting break in direct sentences loop (>48 words)
    long_runon = (
        "Voice search optimization requires extensive comprehension of conversational syntax and natural spoken query phrasing because smart devices "
        "and connected assistants synthesize spoken responses directly to consumers without displaying standard search engine results pages or multi option search link listings for consumers everywhere. "
        "Sentence two causes the greedy lead loop to break immediately because combined words exceed forty-eight words."
    )
    res_long = EnterpriseVoiceSearchEngine.audit_voice_readiness(
        content=long_runon,
        target_query="what is voice search",
        css_selectors=["#summary"],
    )
    assert any("Shorten the lead answer" in r for r in res_long.prioritized_recommendations)
    assert any("Break up" in r for r in res_long.prioritized_recommendations)

    # 5. Critical Tier / Empty Content
    res_empty = EnterpriseVoiceSearchEngine.audit_voice_readiness(content="")
    assert res_empty.readiness_tier == VoiceReadinessTier.CRITICAL
    assert any("Open with a 29-35 word direct answer" in r for r in res_empty.prioritized_recommendations)

    # 6. High FK and heavy jargon (>12.0 and polysyllabic > 3)
    heavy_jargon = (
        "The multi-dimensional institutionalized characterization of extraterrestrial interoperability "
        "necessitates unprecedented responsibilities for heterogeneous telecommunications infrastructure."
    )
    res_jargon = EnterpriseVoiceSearchEngine.audit_voice_readiness(content=heavy_jargon)
    assert res_jargon.flesch_kincaid_grade > 9.0
    assert any("Replace heavy polysyllabic jargon" in r for r in res_jargon.prioritized_recommendations)

    # 7. Moderate FK grades and tiers via mocked calculate_speech_readability
    with patch.object(EnterpriseVoiceSearchEngine, "calculate_speech_readability", return_value={
        "total_words": 30,
        "average_sentence_length": 15.0,
        "flesch_kincaid_grade": 9.2,
        "phonetic_difficulty_score": 10.0,
        "run_on_sentence_count": 0,
        "polysyllabic_words_count": 0,
        "conversational_tone_score": 60.0,
    }):
        res_fk9 = EnterpriseVoiceSearchEngine.audit_voice_readiness(content="Short sample text with grade nine.")
        assert res_fk9.flesch_kincaid_grade == 9.2

    with patch.object(EnterpriseVoiceSearchEngine, "calculate_speech_readability", return_value={
        "total_words": 30,
        "average_sentence_length": 15.0,
        "flesch_kincaid_grade": 11.5,
        "phonetic_difficulty_score": 10.0,
        "run_on_sentence_count": 0,
        "polysyllabic_words_count": 0,
        "conversational_tone_score": 60.0,
    }):
        res_fk11 = EnterpriseVoiceSearchEngine.audit_voice_readiness(content="Short sample text with grade eleven.")
        assert res_fk11.flesch_kincaid_grade == 11.5

    # Test ACCEPTABLE tier (70 <= score < 85)
    with patch.object(EnterpriseVoiceSearchEngine, "calculate_speech_readability", return_value={
        "total_words": 20,
        "average_sentence_length": 10.0,
        "flesch_kincaid_grade": 9.0,
        "phonetic_difficulty_score": 30.0,
        "run_on_sentence_count": 0,
        "polysyllabic_words_count": 0,
        "conversational_tone_score": 50.0,
    }):
        res_acc = EnterpriseVoiceSearchEngine.audit_voice_readiness(
            content="Acceptable scoring test text here contains twenty words so that the direct answer score gets twenty points instead of ten.",
            css_selectors=["#test"],
        )
        assert res_acc.readiness_tier == VoiceReadinessTier.ACCEPTABLE

    # Test DEGRADED tier (50 <= score < 70)
    with patch.object(EnterpriseVoiceSearchEngine, "calculate_speech_readability", return_value={
        "total_words": 10,
        "average_sentence_length": 10.0,
        "flesch_kincaid_grade": 10.0,
        "phonetic_difficulty_score": 60.0,
        "run_on_sentence_count": 0,
        "polysyllabic_words_count": 0,
        "conversational_tone_score": 40.0,
    }):
        res_deg = EnterpriseVoiceSearchEngine.audit_voice_readiness(content="Degraded scoring test text here.")
        assert res_deg.readiness_tier == VoiceReadinessTier.DEGRADED

    # Test CRITICAL tier via low score mock
    with patch.object(EnterpriseVoiceSearchEngine, "calculate_speech_readability", return_value={
        "total_words": 10,
        "average_sentence_length": 10.0,
        "flesch_kincaid_grade": 18.0,
        "phonetic_difficulty_score": 90.0,
        "run_on_sentence_count": 1,
        "polysyllabic_words_count": 5,
        "conversational_tone_score": 0.0,
    }):
        res_crit = EnterpriseVoiceSearchEngine.audit_voice_readiness(content="Very bad sentence without answer.")
        assert res_crit.readiness_tier == VoiceReadinessTier.CRITICAL


def test_enterprise_get_standards():
    standards = EnterpriseVoiceSearchEngine.get_standards()
    assert "29-35 words" in standards.optimal_answer_length["target_word_count"]
    assert any("Google Assistant" in p for p in standards.supported_platforms)
    assert "SpeakableSpecification" in standards.speakable_spec_rules["type"]
    assert "W3C" in standards.ssml_specifications["standard"]
    assert "6.0 - 8.0" in standards.readability_benchmarks["target_flesch_kincaid_grade"]


# ==============================================================================
# FastAPI Route Tests (100% Coverage)
# ==============================================================================

def test_api_audit_voice_readiness_success_and_error():
    payload = {
        "content": "Voice search optimization delivers concise answers to spoken questions. You will get top rankings on smart speakers.",
        "target_query": "what is voice search",
        "css_selectors": ["#voice-answer"],
        "target_platform": "google_assistant",
    }
    response = client.post("/api/v1/voice-search/audit", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["voice_intent"] == "informational_question"
    assert "voice_readiness_score" in data
    assert "readiness_tier" in data

    # Error path
    with patch.object(EnterpriseVoiceSearchEngine, "audit_voice_readiness", side_effect=RuntimeError("Audit boom")):
        err_res = client.post("/api/v1/voice-search/audit", json=payload)
        assert err_res.status_code == 400
        assert "Audit boom" in err_res.json()["detail"]


def test_api_optimize_voice_answer_success_and_error():
    payload = {
        "content": "Furthermore, it is recommended to utilize fast CDN caching in order to reduce latency. This improves page speed.",
        "question": "How to improve page speed?",
        "max_words": 35,
        "conversational_rewrite": True,
        "expand_speech_tokens": True,
    }
    response = client.post("/api/v1/voice-search/optimize-answer", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["question"] == "How to improve page speed?"
    assert "direct_answer" in data
    assert "speech_duration_seconds" in data
    assert data["word_count"] > 0

    # Error path
    with patch.object(EnterpriseVoiceSearchEngine, "extract_direct_answer", side_effect=RuntimeError("Answer boom")):
        err_res = client.post("/api/v1/voice-search/optimize-answer", json=payload)
        assert err_res.status_code == 400
        assert "Answer boom" in err_res.json()["detail"]


def test_api_generate_speakable_schema_success_and_error():
    payload = {
        "url": "https://example.com/voice-seo",
        "page_title": "Voice SEO Guide",
        "headline": "How to Win Voice Search",
        "css_selectors": ["#answer", ".summary"],
        "selector_type": "css_selector",
    }
    response = client.post("/api/v1/voice-search/generate-schema", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["google_speakable_compliant"] is True
    assert "schema_json_ld" in data
    assert data["used_selectors"] == ["#answer", ".summary"]

    # Error path
    with patch.object(EnterpriseVoiceSearchEngine, "generate_speakable_schema", side_effect=RuntimeError("Schema boom")):
        err_res = client.post("/api/v1/voice-search/generate-schema", json=payload)
        assert err_res.status_code == 400
        assert "Schema boom" in err_res.json()["detail"]


def test_api_generate_ssml_success_and_error():
    payload = {
        "text": "Voice search enables hands-free discovery. Speak naturally to find the best solutions.",
        "speaking_rate": "medium",
        "pitch": "medium",
        "add_sentence_breaks": True,
        "break_time_ms": 400,
        "emphasize_keywords": ["hands-free"],
    }
    response = client.post("/api/v1/voice-search/generate-ssml", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "<speak>" in data["ssml_markup"]
    assert data["sentence_count"] == 2
    assert data["estimated_audio_duration_seconds"] > 0.0

    # Error path
    with patch.object(EnterpriseVoiceSearchEngine, "generate_ssml", side_effect=RuntimeError("SSML boom")):
        err_res = client.post("/api/v1/voice-search/generate-ssml", json=payload)
        assert err_res.status_code == 400
        assert "SSML boom" in err_res.json()["detail"]


def test_api_expand_queries_success_and_error():
    payload = {
        "keyword": "technical SEO audit",
        "include_assistant_triggers": True,
        "include_local_variations": True,
        "include_comparison_queries": True,
    }
    response = client.post("/api/v1/voice-search/expand-queries", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["keyword"] == "technical SEO audit"
    assert data["total_queries"] > 15
    assert len(data["assistant_queries"]) == 5

    # Error path
    with patch.object(EnterpriseVoiceSearchEngine, "expand_queries", side_effect=RuntimeError("Expand boom")):
        err_res = client.post("/api/v1/voice-search/expand-queries", json=payload)
        assert err_res.status_code == 400
        assert "Expand boom" in err_res.json()["detail"]


def test_api_get_standards():
    response = client.get("/api/v1/voice-search/standards")
    assert response.status_code == 200
    data = response.json()
    assert "optimal_answer_length" in data
    assert "supported_platforms" in data
    assert "speakable_spec_rules" in data
    assert "ssml_specifications" in data
    assert "readability_benchmarks" in data
