"""
Internal Linking & Topical Authority Graph Recommendation Engine (TASK-082).

Provides intelligent bidirectional internal linking recommendations, anchor text diversity
optimization, and topic cluster (Pillar/Spoke) classification for programmatic SEO and GEO.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from src.api.schemas import (
    AnchorTextOption,
    AnchorTextType,
    ClusterAnalysis,
    ClusterRole,
    CorpusPageItem,
    InternalLinkRecommendation,
    InternalLinkRequest,
    InternalLinkResponse,
)

STOPWORDS: Set[str] = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can", "can't", "cannot", "could",
    "did", "do", "does", "doing", "down", "during", "each", "few", "for", "from",
    "further", "had", "has", "have", "having", "he", "her", "here", "hers", "herself",
    "him", "himself", "his", "how", "i", "if", "in", "into", "is", "isn't", "it",
    "its", "itself", "just", "me", "more", "most", "my", "myself", "no", "nor",
    "not", "now", "of", "off", "on", "once", "only", "or", "other", "our", "ours",
    "ourselves", "out", "over", "own", "same", "she", "should", "so", "some", "such",
    "than", "that", "the", "their", "theirs", "them", "themselves", "then", "there",
    "these", "they", "this", "those", "through", "to", "too", "under", "until", "up",
    "very", "was", "wasn't", "we", "were", "weren't", "what", "when", "where", "which",
    "while", "who", "whom", "why", "with", "won't", "would", "you", "your", "yours",
    "yourself", "yourselves"
}


class InternalLinkEngine:
    """Enterprise internal linking and topic cluster recommendation engine."""

    @staticmethod
    def normalize_text(text: str) -> str:
        """Lowercase, remove punctuation, and collapse whitespace."""
        if not text:
            return ""
        clean = re.sub(r"[^a-zA-Z0-9\s]", " ", text.lower())
        return re.sub(r"\s+", " ", clean).strip()

    @classmethod
    def tokenize(cls, text: str, remove_stopwords: bool = True) -> List[str]:
        """Split text into alphanumeric tokens, optionally stripping common English stopwords."""
        normalized = cls.normalize_text(text)
        if not normalized:
            return []
        tokens = normalized.split()
        if remove_stopwords:
            tokens = [t for t in tokens if t not in STOPWORDS and len(t) > 1]
        return tokens

    @classmethod
    def extract_bigrams(cls, tokens: List[str]) -> List[str]:
        """Extract consecutive 2-token n-grams."""
        if len(tokens) < 2:
            return []
        return [f"{tokens[i]} {tokens[i+1]}" for i in range(len(tokens) - 1)]

    @staticmethod
    def compute_jaccard_similarity(set_a: Set[str], set_b: Set[str]) -> float:
        """Compute Jaccard token similarity between two sets."""
        if not set_a or not set_b:
            return 0.0
        intersection = len(set_a & set_b)
        union = len(set_a | set_b)
        return intersection / union if union > 0 else 0.0

    @staticmethod
    def compute_containment(needle_set: Set[str], haystack_set: Set[str]) -> float:
        """Compute proportion of needle tokens found within haystack."""
        if not needle_set or not haystack_set:
            return 0.0
        return len(needle_set & haystack_set) / len(needle_set)

    @classmethod
    def build_page_token_corpus(
        cls,
        page: CorpusPageItem,
        content: Optional[str] = None
    ) -> Tuple[Set[str], Set[str]]:
        """
        Build unigram and bigram token sets representing the page context.
        Returns: (unigram_tokens, bigram_tokens)
        """
        text_elements = [page.title, page.focus_keyword]
        if page.headings:
            text_elements.extend(page.headings)
        if page.secondary_keywords:
            text_elements.extend(page.secondary_keywords)
        if content:
            text_elements.append(content)

        combined_text = " ".join(text_elements)
        tokens = cls.tokenize(combined_text, remove_stopwords=True)
        bigrams = cls.extract_bigrams(tokens)
        return set(tokens), set(bigrams)

    @classmethod
    def compute_link_relevance(
        cls,
        source_unigrams: Set[str],
        source_bigrams: Set[str],
        dest_page: CorpusPageItem,
        dest_unigrams: Set[str],
    ) -> float:
        """
        Calculate directional relevance score (0.0 to 1.0) indicating how naturally
        source page can link to dest_page.
        """
        dest_kw_tokens = set(cls.tokenize(dest_page.focus_keyword, remove_stopwords=True))
        if not dest_kw_tokens:
            dest_kw_tokens = set(cls.tokenize(dest_page.title, remove_stopwords=True))

        # 1. Direct keyword containment: does source contain the destination keyword tokens?
        kw_containment = cls.compute_containment(dest_kw_tokens, source_unigrams)

        # 2. Overall topical Jaccard similarity
        topical_jaccard = cls.compute_jaccard_similarity(source_unigrams, dest_unigrams)

        # 3. Secondary keywords containment
        sec_containment = 0.0
        if dest_page.secondary_keywords:
            sec_scores = []
            for sec_kw in dest_page.secondary_keywords:
                sec_tokens = set(cls.tokenize(sec_kw, remove_stopwords=True))
                if sec_tokens:
                    sec_scores.append(cls.compute_containment(sec_tokens, source_unigrams))
            if sec_scores:
                sec_containment = sum(sec_scores) / len(sec_scores)

        # Weighted blend
        relevance = (kw_containment * 0.55) + (topical_jaccard * 0.30) + (sec_containment * 0.15)
        return round(min(1.0, max(0.0, relevance)), 3)

    @classmethod
    def generate_anchor_options(
        cls,
        dest_page: CorpusPageItem
    ) -> Tuple[str, List[AnchorTextOption]]:
        """
        Generate natural anchor text variations:
        - Exact match (target focus keyword)
        - Partial match (keyword + informational modifier)
        - Semantic phrase (clean article title)
        """
        kw = dest_page.focus_keyword.strip()
        if not kw:
            kw = dest_page.title.strip()

        # Clean title for semantic phrase (strip brand suffixes like ' | Company' or ' - Blog')
        clean_title = re.sub(r"\s*[\|\-\–]\s*.*$", "", dest_page.title).strip()
        if not clean_title:
            clean_title = dest_page.title.strip()

        exact_anchor = kw.capitalize()
        partial_anchor = f"{kw} guide" if not kw.lower().endswith("guide") else f"learn more about {kw}"
        semantic_anchor = clean_title

        options = [
            AnchorTextOption(
                anchor_text=exact_anchor,
                anchor_type=AnchorTextType.EXACT_MATCH,
                suggested_context=f"In our comprehensive review of {exact_anchor}, we explore..."
            ),
            AnchorTextOption(
                anchor_text=partial_anchor.capitalize(),
                anchor_type=AnchorTextType.PARTIAL_MATCH,
                suggested_context=f"For step-by-step implementation, consult the {partial_anchor}."
            ),
            AnchorTextOption(
                anchor_text=semantic_anchor,
                anchor_type=AnchorTextType.SEMANTIC_PHRASE,
                suggested_context=f"As outlined in '{semantic_anchor}', optimizing internal architecture drives ranking."
            ),
        ]
        return exact_anchor, options

    @classmethod
    def analyze_cluster_role(
        cls,
        target: CorpusPageItem,
        target_unigrams: Set[str],
        corpus_pages: List[Tuple[CorpusPageItem, Set[str], float]],
    ) -> ClusterAnalysis:
        """
        Classifies page into Pillar Hub, Spoke, or Supporting page.
        - PILLAR_HUB: Broad topic, >= 2 related spoke sub-topics in corpus.
        - SPOKE: Narrow topic, strongly related to an existing pillar in corpus.
        - SUPPORTING: Standalone or complementary content.
        """
        target_kw_tokens = cls.tokenize(target.focus_keyword, remove_stopwords=True)
        is_short_head_kw = len(target_kw_tokens) <= 3

        # Related corpus pages where relevance >= 0.25
        strongly_related = [
            (page, score) for page, _, score in corpus_pages
            if page.id != target.id and score >= 0.25
        ]

        # Check if target acts as pillar to subordinate spokes
        spokes = []
        potential_pillars = []

        for page, _, score in corpus_pages:
            if page.id == target.id:
                continue
            page_kw_tokens = cls.tokenize(page.focus_keyword, remove_stopwords=True)
            # If target's keyword is a subset of page's longer keyword (e.g. 'crm' vs 'crm software for small business')
            if set(target_kw_tokens).issubset(set(page_kw_tokens)) and len(page_kw_tokens) > len(target_kw_tokens):
                spokes.append(page)
            # If page's keyword is shorter and a subset of target's keyword
            elif set(page_kw_tokens).issubset(set(target_kw_tokens)) and len(page_kw_tokens) < len(target_kw_tokens):
                potential_pillars.append((page, score))

        pillar_candidate_id = None
        if is_short_head_kw and (len(spokes) >= 2 or len(strongly_related) >= 3):
            assigned_role = ClusterRole.PILLAR_HUB
            spoke_count = len(spokes) if spokes else len(strongly_related)
        elif potential_pillars:
            # Pick best pillar candidate
            potential_pillars.sort(key=lambda x: x[1], reverse=True)
            assigned_role = ClusterRole.SPOKE
            pillar_candidate_id = potential_pillars[0][0].id
            spoke_count = 0
        elif strongly_related:
            assigned_role = ClusterRole.SPOKE
            # Top related becomes presumptive pillar
            strongly_related.sort(key=lambda x: x[1], reverse=True)
            pillar_candidate_id = strongly_related[0][0].id
            spoke_count = 0
        else:
            assigned_role = ClusterRole.SUPPORTING
            spoke_count = 0

        # Coherence score: average relevance of strongly related pages, or default
        if strongly_related:
            avg_rel = sum(score for _, score in strongly_related) / len(strongly_related)
            coherence_score = round(min(100.0, avg_rel * 100.0), 1)
        else:
            coherence_score = 75.0

        is_orphan = len(strongly_related) == 0

        return ClusterAnalysis(
            assigned_role=assigned_role,
            pillar_candidate_id=pillar_candidate_id,
            spoke_count=spoke_count,
            cluster_coherence_score=coherence_score,
            is_orphan_risk=is_orphan,
        )

    @classmethod
    def recommend_links(cls, request: InternalLinkRequest) -> InternalLinkResponse:
        """
        Execute full bidirectional internal link recommendation and topic cluster analysis.
        """
        target = request.target_page
        target_unigrams, target_bigrams = cls.build_page_token_corpus(
            target, content=request.target_content
        )

        # Precompute tokens for all corpus pages
        corpus_token_map: List[Tuple[CorpusPageItem, Set[str], Set[str]]] = []
        for page in request.corpus:
            if page.id == target.id:
                continue
            u_tokens, b_tokens = cls.build_page_token_corpus(page)
            corpus_token_map.append((page, u_tokens, b_tokens))

        outgoing_candidates: List[Tuple[CorpusPageItem, float]] = []
        incoming_candidates: List[Tuple[CorpusPageItem, float]] = []
        corpus_with_scores: List[Tuple[CorpusPageItem, Set[str], float]] = []

        for page, page_unigrams, page_bigrams in corpus_token_map:
            # 1. Outgoing relevance: target links to page
            out_rel = cls.compute_link_relevance(
                source_unigrams=target_unigrams,
                source_bigrams=target_bigrams,
                dest_page=page,
                dest_unigrams=page_unigrams,
            )
            if out_rel >= 0.15:
                outgoing_candidates.append((page, out_rel))

            # 2. Incoming relevance: page links to target
            in_rel = cls.compute_link_relevance(
                source_unigrams=page_unigrams,
                source_bigrams=page_bigrams,
                dest_page=target,
                dest_unigrams=target_unigrams,
            )
            if in_rel >= 0.15:
                incoming_candidates.append((page, in_rel))

            corpus_with_scores.append((page, page_unigrams, max(out_rel, in_rel)))

        # Sort descending by relevance
        outgoing_candidates.sort(key=lambda x: x[1], reverse=True)
        incoming_candidates.sort(key=lambda x: x[1], reverse=True)

        outgoing_recommendations: List[InternalLinkRecommendation] = []
        for page, score in outgoing_candidates[:request.max_outgoing]:
            primary_anchor, anchor_opts = cls.generate_anchor_options(page)
            outgoing_recommendations.append(
                InternalLinkRecommendation(
                    source_id=target.id,
                    source_url=target.url,
                    target_id=page.id,
                    target_url=page.url,
                    target_title=page.title,
                    relevance_score=score,
                    direction="outgoing",
                    primary_anchor=primary_anchor,
                    anchor_options=anchor_opts,
                    reasoning=(
                        f"Target page context matches '{page.focus_keyword}'. "
                        f"Insert link to pass relevant click-through traffic and topical depth."
                    ),
                )
            )

        incoming_recommendations: List[InternalLinkRecommendation] = []
        for page, score in incoming_candidates[:request.max_incoming]:
            primary_anchor, anchor_opts = cls.generate_anchor_options(target)
            incoming_recommendations.append(
                InternalLinkRecommendation(
                    source_id=page.id,
                    source_url=page.url,
                    target_id=target.id,
                    target_url=target.url,
                    target_title=target.title,
                    relevance_score=score,
                    direction="incoming",
                    primary_anchor=primary_anchor,
                    anchor_options=anchor_opts,
                    reasoning=(
                        f"Existing corpus page '{page.title}' has high contextual affinity with '{target.focus_keyword}'. "
                        f"Add link pointing to target to build link equity and indexation."
                    ),
                )
            )

        # Topic Cluster Role Analysis
        cluster_analysis = cls.analyze_cluster_role(
            target=target,
            target_unigrams=target_unigrams,
            corpus_pages=corpus_with_scores,
        )

        # Recommended internal link density
        word_count = request.target_word_count or 1500
        # Optimal link count: ~3 links per 1000 words (min 2, max 15)
        recommended_count = max(2, min(15, round((word_count / 1000.0) * 3)))

        return InternalLinkResponse(
            target_id=target.id,
            target_url=target.url,
            outgoing_recommendations=outgoing_recommendations,
            incoming_recommendations=incoming_recommendations,
            cluster_analysis=cluster_analysis,
            recommended_link_count=recommended_count,
            generated_at=datetime.now(timezone.utc),
        )
