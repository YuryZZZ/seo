import logging
import re
from fastapi import APIRouter, HTTPException, status
from typing import List, Dict, Any, Optional

from src.voice_search import (
    VoiceSearchOptimizer,
    EnterpriseVoiceSearchEngine,
)
from src.api.schemas import (
    VoiceIntentType,
    VoicePlatform,
    SpeakableSelectorType,
    VoiceReadinessTier,
    VoiceAuditRequest,
    VoiceAuditResponse,
    VoiceAnswerRequest,
    VoiceAnswerResponse,
    SpeakableSchemaRequest,
    SpeakableSchemaResponse,
    SsmlGenerateRequest,
    SsmlGenerateResponse,
    VoiceQueryExpandRequest,
    VoiceQueryExpandResponse,
    VoiceStandardsResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.VoiceSearch")
router = APIRouter(prefix="/api/v1/voice-search", tags=["voice-search"])

# Optional legacy optimizer reference
_legacy_optimizer = VoiceSearchOptimizer()

_SENSITIVE_ERROR_RE = re.compile(
    r"(traceback|file\s+\"|password\s*=|secret|api[_-]?key|token\s*=|bearer\s+|"
    r"postgres(?:ql)?://|mysql://|mongodb://|sk-[a-z0-9]|aiza[0-9a-z_-]|"
    r"[a-z]:\\|/etc/|/home/|/users/)",
    re.IGNORECASE,
)


def _sanitize_error_detail(exc: Exception, fallback: str) -> str:
    msg = str(exc).strip()
    if not msg or len(msg) > 240 or "\n" in msg or "\r" in msg or _SENSITIVE_ERROR_RE.search(msg):
        return fallback
    return msg


@router.post(
    "/audit",
    response_model=VoiceAuditResponse,
    status_code=status.HTTP_200_OK,
    summary="Audit text content for voice search and conversational AI readiness",
)
def audit_voice_readiness_endpoint(payload: VoiceAuditRequest) -> VoiceAuditResponse:
    """Evaluates content for voice search readability, sentence cadence, direct answer, and speakable schema."""
    try:
        return EnterpriseVoiceSearchEngine.audit_voice_readiness(
            content=payload.content,
            target_query=payload.target_query,
            css_selectors=payload.css_selectors,
            target_platform=payload.target_platform,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Voice readiness audit failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_sanitize_error_detail(exc, "Voice readiness audit failed."),
        )


@router.post(
    "/optimize-answer",
    response_model=VoiceAnswerResponse,
    status_code=status.HTTP_200_OK,
    summary="Synthesize an optimal direct voice answer (20-40 words, ideal 29-35)",
)
def optimize_voice_answer_endpoint(payload: VoiceAnswerRequest) -> VoiceAnswerResponse:
    """Extracts and formats an optimal direct voice answer with conversational tone and normalized speech."""
    try:
        return EnterpriseVoiceSearchEngine.extract_direct_answer(
            content=payload.content,
            question=payload.question,
            max_words=payload.max_words,
            conversational_rewrite=payload.conversational_rewrite,
            expand_speech_tokens=payload.expand_speech_tokens,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Voice answer optimization failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_sanitize_error_detail(exc, "Voice answer optimization failed."),
        )


@router.post(
    "/generate-schema",
    response_model=SpeakableSchemaResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate Schema.org SpeakableSpecification JSON-LD markup",
)
def generate_speakable_schema_endpoint(payload: SpeakableSchemaRequest) -> SpeakableSchemaResponse:
    """Generates Google-compliant JSON-LD markup targeting speakable sections using CSS or XPath selectors."""
    try:
        return EnterpriseVoiceSearchEngine.generate_speakable_schema(
            url=payload.url,
            page_title=payload.page_title,
            headline=payload.headline,
            css_selectors=payload.css_selectors,
            xpaths=payload.xpaths,
            selector_type=payload.selector_type,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Speakable schema generation failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_sanitize_error_detail(exc, "Speakable schema generation failed."),
        )


@router.post(
    "/generate-ssml",
    response_model=SsmlGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate W3C SSML 1.1 markup for voice synthesis",
)
def generate_ssml_endpoint(payload: SsmlGenerateRequest) -> SsmlGenerateResponse:
    """Synthesizes W3C SSML 1.1 XML with prosody rates, pitches, natural pauses, and keyword emphasis."""
    try:
        return EnterpriseVoiceSearchEngine.generate_ssml(
            text=payload.text,
            speaking_rate=payload.speaking_rate,
            pitch=payload.pitch,
            add_sentence_breaks=payload.add_sentence_breaks,
            break_time_ms=payload.break_time_ms,
            emphasize_keywords=payload.emphasize_keywords,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("SSML generation failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_sanitize_error_detail(exc, "SSML generation failed."),
        )


@router.post(
    "/expand-queries",
    response_model=VoiceQueryExpandResponse,
    status_code=status.HTTP_200_OK,
    summary="Expand a keyword into conversational voice questions and assistant triggers",
)
def expand_voice_queries_endpoint(payload: VoiceQueryExpandRequest) -> VoiceQueryExpandResponse:
    """Expands a root topic into 5W1H conversational queries, smart speaker triggers, and local variants."""
    try:
        return EnterpriseVoiceSearchEngine.expand_queries(
            keyword=payload.keyword,
            include_assistant_triggers=payload.include_assistant_triggers,
            include_local_variations=payload.include_local_variations,
            include_comparison_queries=payload.include_comparison_queries,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Voice query expansion failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_sanitize_error_detail(exc, "Voice query expansion failed."),
        )


@router.get(
    "/standards",
    response_model=VoiceStandardsResponse,
    status_code=status.HTTP_200_OK,
    summary="Authoritative voice search, assistant guidelines, and SSML specifications",
)
def get_voice_standards_endpoint() -> VoiceStandardsResponse:
    """Returns official voice search guidelines from Google Assistant, Apple Siri, Amazon Alexa, and W3C."""
    try:
        return EnterpriseVoiceSearchEngine.get_standards()
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Voice search standards retrieval failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve voice search standards.",
        )
