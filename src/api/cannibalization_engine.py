"""
Keyword Cannibalization & Content Overlap Prevention Engine.

Provides search intent classification, keyword/title/heading overlap analytics,
multi-factor cannibalization risk scoring, actionable remediation directives,
and site/batch-wide corpus cluster auditing.
Pure Python standard library implementation with zero external dependencies.
"""

from __future__ import annotations

import re
import string
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

from .schemas import (
    CannibalizationAction,
    CannibalizationCluster,
    CannibalizationConflict,
    CannibalizationRisk,
    CandidateCheckResponse,
    CorpusAuditResponse,
    CorpusPageItem,
    SearchIntent,
)

# Standard English stopwords to filter out of semantic comparisons
STOPWORDS: Set[str] = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can", "can't", "cannot", "could",
    "did", "do", "does", "doing", "down", "during", "each", "few", "for", "from",
    "further", "had", "has", "have", "having", "he", "her", "here", "hers", "herself",
    "him", "himself", "his", "how", "i", "if", "in", "into", "is", "isn't", "it",
    "its", "itself", "let's", "me", "more", "most", "my", "myself", "no", "nor",
    "not", "of", "off", "on", "once", "only", "or", "other", "ought", "our", "ours",
    "ourselves", "out", "over", "own", "same", "she", "should", "so", "some", "such",
    "than", "that", "the", "their", "theirs", "them", "themselves", "then", "there",
    "these", "they", "this", "those", "through", "to", "too", "under", "until", "up",
    "very", "was", "we", "were", "what", "when", "where", "which", "while", "who",
    "whom", "why", "with", "would", "you", "your", "yours", "yourself", "yourselves",
}

# Lexical search intent indicators
INTENT_INDICATORS: Dict[SearchIntent, List[str]] = {
    SearchIntent.TRANSACTIONAL: [
        "buy", "order", "purchase", "pricing", "price", "cost", "costs", "quote",
        "quotes", "hire", "cheap", "affordable", "discount", "coupon", "deal",
        "deals", "estimate", "consultation", "service", "services", "contractor",
        "agency", "company", "firm", "fee", "fees", "rate", "rates", "subscription",
        "booking", "book", "shop", "store",
    ],
    SearchIntent.COMMERCIAL: [
        "best", "top", "review", "reviews", "vs", "versus", "comparison", "compare",
        "compared", "alternative", "alternatives", "rated", "ratings", "recommend",
        "recommended", "recommendations", "pros and cons", "benefits", "features",
        "worth it", "which", "highest rated", "test",
    ],
    SearchIntent.INFORMATIONAL: [
        "how", "what", "why", "when", "where", "who", "guide", "tutorial", "tips",
        "steps", "definition", "meaning", "explained", "explanation", "overview",
        "learn", "ideas", "examples", "checklist", "handbook", "walkthrough",
        "strategies", "methods", "principles", "basics", "history", "template",
    ],
    SearchIntent.NAVIGATIONAL: [
        "login", "signin", "sign in", "log in", "portal", "account", "dashboard",
        "official", "homepage", "contact", "support", "helpdesk", "app", "download",
    ],
}


class KeywordCannibalizationEngine:
    """High-performance engine for detecting and preventing keyword cannibalization."""

    @staticmethod
    def normalize_text(text: str) -> str:
        """Strip punctuation, normalize whitespace and convert to lowercase."""
        if not text:
            return ""
        # Remove punctuation
        text = text.lower()
        text = text.translate(str.maketrans(string.punctuation, " " * len(string.punctuation)))
        # Collapse whitespace
        return " ".join(text.split())

    @classmethod
    def tokenize(cls, text: str, remove_stopwords: bool = True) -> List[str]:
        """Extract word tokens from text."""
        normalized = cls.normalize_text(text)
        if not normalized:
            return []
        tokens = normalized.split()
        if remove_stopwords:
            tokens = [t for t in tokens if t not in STOPWORDS and len(t) > 1]
        return tokens

    @classmethod
    def extract_ngrams(cls, tokens: List[str], n: int = 2) -> Set[str]:
        """Extract character or word n-grams."""
        if len(tokens) < n:
            return set()
        return {" ".join(tokens[i : i + n]) for i in range(len(tokens) - n + 1)}

    @classmethod
    def classify_search_intent(cls, text: str) -> Tuple[SearchIntent, float, List[str]]:
        """
        Classify the primary search intent from a keyword or title string.
        Returns: (detected_intent, confidence, matched_indicators).
        """
        if not text or not text.strip():
            return SearchIntent.INFORMATIONAL, 0.5, []

        normalized = cls.normalize_text(text)
        tokens = set(normalized.split())
        
        matches: Dict[SearchIntent, List[str]] = defaultdict(list)
        
        for intent, indicators in INTENT_INDICATORS.items():
            for ind in indicators:
                if " " in ind:
                    if ind in normalized:
                        matches[intent].append(ind)
                else:
                    if ind in tokens:
                        matches[intent].append(ind)

        # Count match score per intent
        # Preference order when ties occur: Transactional > Commercial > Informational > Navigational
        intent_priority = [
            SearchIntent.TRANSACTIONAL,
            SearchIntent.COMMERCIAL,
            SearchIntent.NAVIGATIONAL,
            SearchIntent.INFORMATIONAL,
        ]

        best_intent = SearchIntent.INFORMATIONAL
        best_count = 0
        best_indicators: List[str] = []

        for intent in intent_priority:
            count = len(matches[intent])
            if count > best_count:
                best_intent = intent
                best_count = count
                best_indicators = matches[intent]

        if best_count == 0:
            return SearchIntent.INFORMATIONAL, 0.5, []

        # Compute confidence based on indicator density
        confidence = min(0.95, 0.60 + (best_count * 0.15))
        return best_intent, round(confidence, 2), sorted(best_indicators)

    @classmethod
    def compute_jaccard_similarity(cls, set1: Set[str], set2: Set[str]) -> float:
        """Compute Jaccard similarity index between two token sets."""
        if not set1 or not set2:
            return 0.0
        intersection = len(set1.intersection(set2))
        union = len(set1.union(set2))
        if union == 0:
            return 0.0
        return round(intersection / union, 4)

    @classmethod
    def compute_containment(cls, subset: Set[str], superset: Set[str]) -> float:
        """Compute proportion of subset elements contained in superset."""
        if not subset or not superset:
            return 0.0
        intersection = len(subset.intersection(superset))
        return round(intersection / len(subset), 4)

    @classmethod
    def compute_keyword_overlap(
        cls,
        kw1: str,
        kw2: str,
        secondary1: Optional[List[str]] = None,
        secondary2: Optional[List[str]] = None,
    ) -> float:
        """
        Compute comprehensive keyword overlap score between 0.0 and 1.0.
        Blends exact match, token Jaccard, containment, and secondary keyword intersection.
        """
        norm1 = cls.normalize_text(kw1)
        norm2 = cls.normalize_text(kw2)

        if not norm1 or not norm2:
            return 0.0

        if norm1 == norm2:
            return 1.0

        tokens1 = set(cls.tokenize(kw1, remove_stopwords=True))
        tokens2 = set(cls.tokenize(kw2, remove_stopwords=True))

        if not tokens1 or not tokens2:
            # Fallback to non-stopword tokens
            tokens1 = set(cls.tokenize(kw1, remove_stopwords=False))
            tokens2 = set(cls.tokenize(kw2, remove_stopwords=False))

        jaccard = cls.compute_jaccard_similarity(tokens1, tokens2)
        
        # Check bidirectional containment (e.g. "seo services" inside "best seo services london")
        c1 = cls.compute_containment(tokens1, tokens2)
        c2 = cls.compute_containment(tokens2, tokens1)
        max_containment = max(c1, c2)

        # Base primary keyword score
        base_score = (0.5 * jaccard) + (0.5 * max_containment)

        # Ingest secondary keywords if present
        sec_score = 0.0
        if secondary1 or secondary2:
            sec_tokens1 = set()
            for s in secondary1 or []:
                sec_tokens1.update(cls.tokenize(s, remove_stopwords=True))
            sec_tokens2 = set()
            for s in secondary2 or []:
                sec_tokens2.update(cls.tokenize(s, remove_stopwords=True))

            if sec_tokens1 and sec_tokens2:
                sec_score = cls.compute_jaccard_similarity(sec_tokens1, sec_tokens2)
                # Weighted blend: 75% primary keyword, 25% secondary keywords
                final_score = (0.75 * base_score) + (0.25 * sec_score)
            else:
                final_score = base_score
        else:
            final_score = base_score

        return round(min(1.0, max(0.0, final_score)), 4)

    @classmethod
    def compute_title_overlap(cls, title1: str, title2: str) -> float:
        """Compute title tag semantic overlap using unigram and bigram Jaccard."""
        norm1 = cls.normalize_text(title1)
        norm2 = cls.normalize_text(title2)

        if not norm1 or not norm2:
            return 0.0
        if norm1 == norm2:
            return 1.0

        tokens1 = cls.tokenize(title1, remove_stopwords=True)
        tokens2 = cls.tokenize(title2, remove_stopwords=True)

        set1 = set(tokens1)
        set2 = set(tokens2)

        unigram_jaccard = cls.compute_jaccard_similarity(set1, set2)

        bigrams1 = cls.extract_ngrams(tokens1, 2)
        bigrams2 = cls.extract_ngrams(tokens2, 2)
        bigram_jaccard = cls.compute_jaccard_similarity(bigrams1, bigrams2)

        # 60% unigrams + 40% bigrams
        blended = (0.6 * unigram_jaccard) + (0.4 * bigram_jaccard)
        return round(min(1.0, max(0.0, blended)), 4)

    @classmethod
    def compute_headings_overlap(cls, headings1: List[str], headings2: List[str]) -> float:
        """Compute topical overlap across heading outlines."""
        if not headings1 or not headings2:
            return 0.0

        tokens1: Set[str] = set()
        for h in headings1:
            tokens1.update(cls.tokenize(h, remove_stopwords=True))

        tokens2: Set[str] = set()
        for h in headings2:
            tokens2.update(cls.tokenize(h, remove_stopwords=True))

        return cls.compute_jaccard_similarity(tokens1, tokens2)

    @classmethod
    def compare_pages(
        cls, candidate: CorpusPageItem, target: CorpusPageItem
    ) -> CannibalizationConflict:
        """
        Execute full pairwise cannibalization conflict evaluation between a candidate
        and an existing corpus item.
        """
        # 1. Search intent detection
        cand_intent = candidate.search_intent
        if not cand_intent:
            cand_intent, _, _ = cls.classify_search_intent(f"{candidate.focus_keyword} {candidate.title}")

        target_intent = target.search_intent
        if not target_intent:
            target_intent, _, _ = cls.classify_search_intent(f"{target.focus_keyword} {target.title}")

        # 2. Component similarities
        kw_overlap = cls.compute_keyword_overlap(
            candidate.focus_keyword,
            target.focus_keyword,
            candidate.secondary_keywords,
            target.secondary_keywords,
        )
        title_overlap = cls.compute_title_overlap(candidate.title, target.title)
        heading_overlap = cls.compute_headings_overlap(candidate.headings, target.headings)

        # 3. Search intent clash modifier
        same_intent = (cand_intent == target_intent)
        intent_factor = 1.0 if same_intent else 0.70

        # 4. Multi-factor composite risk score (0.0 to 100.0)
        # Weights: Keyword Overlap: 45%, Title Overlap: 25%, Heading Overlap: 20%, Intent Alignment: 10%
        intent_component = 10.0 if same_intent else 2.0
        raw_score = (
            (kw_overlap * 45.0)
            + (title_overlap * 25.0)
            + (heading_overlap * 20.0)
            + intent_component
        )

        # Apply intent factor dampening when intents diverge
        if not same_intent:
            raw_score = raw_score * intent_factor

        risk_score = round(min(100.0, max(0.0, raw_score)), 1)

        # 5. Risk Level classification
        if risk_score >= 80.0:
            risk_level = CannibalizationRisk.CRITICAL
        elif risk_score >= 65.0:
            risk_level = CannibalizationRisk.HIGH
        elif risk_score >= 40.0:
            risk_level = CannibalizationRisk.MEDIUM
        else:
            risk_level = CannibalizationRisk.LOW

        # 6. Action & Reasoning determination
        if risk_score >= 75.0 and same_intent:
            action = CannibalizationAction.MERGE_CONTENT
            reasoning = (
                f"Severe cannibalization risk ({risk_score}/100) with matching intent "
                f"('{cand_intent.value}'). Consolidate candidate content into existing page "
                f"'{target.title}' or implement a 301 redirect to avoid keyword cannibalization."
            )
        elif not same_intent and (risk_score >= 35.0 or kw_overlap >= 0.50):
            action = CannibalizationAction.DIFFERENTIATE_INTENT
            reasoning = (
                f"Topical keyword overlap ({round(kw_overlap * 100)}%) detected, but candidate "
                f"serves '{cand_intent.value}' while target serves '{target_intent.value}'. "
                "Differentiate headings, title tag, and call-to-actions to target distinct SERP intents."
            )
        elif kw_overlap >= 0.70 and heading_overlap < 0.35:
            action = CannibalizationAction.RETARGET_KEYWORD
            reasoning = (
                f"Direct focus keyword collision ({round(kw_overlap * 100)}%) despite divergent heading structure. "
                f"Retarget candidate to a more specific long-tail keyword variant."
            )
        elif risk_score >= 40.0:
            action = CannibalizationAction.RETARGET_KEYWORD
            reasoning = (
                f"Moderate cannibalization risk ({risk_score}/100). Adjust primary keyword "
                "or reframe title to eliminate overlap with existing target."
            )
        else:
            action = CannibalizationAction.PROCEED
            reasoning = (
                f"Low overlap ({risk_score}/100). No significant cannibalization risk detected. "
                "Safe to publish without SERP conflict."
            )

        return CannibalizationConflict(
            target_id=target.id,
            target_url=target.url,
            target_title=target.title,
            target_keyword=target.focus_keyword,
            risk_score=risk_score,
            risk_level=risk_level,
            candidate_intent=cand_intent,
            target_intent=target_intent,
            keyword_overlap=kw_overlap,
            title_overlap=title_overlap,
            heading_overlap=heading_overlap,
            action=action,
            reasoning=reasoning,
        )

    @classmethod
    def check_candidate(
        cls,
        candidate: CorpusPageItem,
        existing_corpus: List[CorpusPageItem],
        threshold: float = 40.0,
    ) -> CandidateCheckResponse:
        """
        Check a candidate article against an existing site corpus.
        Returns all conflicts exceeding the specified risk threshold.
        """
        cand_intent = candidate.search_intent
        if not cand_intent:
            cand_intent, _, _ = cls.classify_search_intent(f"{candidate.focus_keyword} {candidate.title}")

        conflicts: List[CannibalizationConflict] = []
        highest_score = 0.0
        highest_risk = CannibalizationRisk.LOW
        overall_action = CannibalizationAction.PROCEED

        for page in existing_corpus:
            # Skip comparing with exact same item identity
            if candidate.id and page.id and candidate.id == page.id:
                continue
            if candidate.url and page.url and candidate.url == page.url:
                continue

            conflict = cls.compare_pages(candidate, page)
            if conflict.risk_score >= threshold:
                conflicts.append(conflict)

            if conflict.risk_score > highest_score:
                highest_score = conflict.risk_score
                highest_risk = conflict.risk_level
                overall_action = conflict.action

        # Sort conflicts by risk_score descending
        conflicts.sort(key=lambda c: c.risk_score, reverse=True)

        return CandidateCheckResponse(
            candidate_title=candidate.title,
            candidate_keyword=candidate.focus_keyword,
            detected_intent=cand_intent,
            highest_risk_score=highest_score,
            highest_risk_level=highest_risk,
            overall_action=overall_action,
            conflicts_count=len(conflicts),
            conflicts=conflicts,
        )

    @classmethod
    def audit_corpus(
        cls,
        pages: List[CorpusPageItem],
        threshold: float = 40.0,
    ) -> CorpusAuditResponse:
        """
        Cross-compare all pages in a corpus to detect internal cannibalization pairs
        and construct connected clusters of colliding content.
        """
        n = len(pages)
        conflicts: List[CannibalizationConflict] = []
        adjacency: Dict[int, Set[int]] = defaultdict(set)
        pair_conflicts: Dict[Tuple[int, int], CannibalizationConflict] = {}

        for i in range(n):
            for j in range(i + 1, n):
                conflict = cls.compare_pages(pages[i], pages[j])
                if conflict.risk_score >= threshold:
                    conflicts.append(conflict)
                    adjacency[i].add(j)
                    adjacency[j].add(i)
                    pair_conflicts[(i, j)] = conflict

        # Graph connected components for cluster detection
        visited: Set[int] = set()
        clusters: List[CannibalizationCluster] = []
        cluster_counter = 1

        for i in range(n):
            if i not in visited and i in adjacency:
                component_indices: List[int] = []
                queue = [i]
                visited.add(i)

                while queue:
                    curr = queue.pop(0)
                    component_indices.append(curr)
                    for neighbor in adjacency[curr]:
                        if neighbor not in visited:
                            visited.add(neighbor)
                            queue.append(neighbor)

                cluster_pages = [pages[idx] for idx in component_indices]
                
                # Determine dominant primary keyword
                kw_counts: Dict[str, int] = defaultdict(int)
                for p in cluster_pages:
                    kw_counts[p.focus_keyword] += 1
                primary_kw = max(kw_counts.items(), key=lambda x: x[1])[0]

                # Determine highest risk and action in cluster
                max_risk_score = 0.0
                cluster_action = CannibalizationAction.PROCEED
                cluster_risk = CannibalizationRisk.LOW

                for u in component_indices:
                    for v in component_indices:
                        pair_key = (min(u, v), max(u, v))
                        if pair_key in pair_conflicts:
                            c = pair_conflicts[pair_key]
                            if c.risk_score > max_risk_score:
                                max_risk_score = c.risk_score
                                cluster_risk = c.risk_level
                                cluster_action = c.action

                clusters.append(
                    CannibalizationCluster(
                        cluster_id=f"cluster-{cluster_counter:03d}",
                        primary_keyword=primary_kw,
                        pages=cluster_pages,
                        conflict_count=len(component_indices) * (len(component_indices) - 1) // 2,
                        highest_risk_level=cluster_risk,
                        suggested_action=cluster_action,
                    )
                )
                cluster_counter += 1

        conflicts.sort(key=lambda c: c.risk_score, reverse=True)

        return CorpusAuditResponse(
            total_pages=n,
            cannibalization_clusters_count=len(clusters),
            conflict_pairs_count=len(conflicts),
            clusters=clusters,
            conflicts=conflicts,
        )
