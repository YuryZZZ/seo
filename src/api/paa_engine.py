"""People Also Ask (PAA) Question Clustering, Search Intent Classification & FAQ/Q&A Schema Engine.

Architectural Scope:
- Multi-class Search Intent classification (Informational, Commercial, Transactional, Navigational, Local)
- SERP feature correlation (Featured Snippets, PAA, Local Pack, Shopping Ads, Sitelinks, Video, AI Overviews)
- PAA question tree traversal, token Jaccard similarity clustering & semantic deduplication
- Featured Snippet answer format detection (Paragraph, List, Table, Definition)
- Direct BLUF answer synthesis (< 58 words) and optimized H2 heading generation
- Schema.org FAQPage & QAPage JSON-LD structured data generator with Google Rich Result verification
- Authoritative Google SERP feature and PAA ranking standards catalog
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from src.api.schemas import (
    AnswerFormatType,
    FaqSchemaGenerateRequest,
    FaqSchemaGenerateResponse,
    PaaCluster,
    PaaClusterRequest,
    PaaClusterResponse,
    PaaQuestionItem,
    PaaStandardsResponse,
    PaaSearchIntent as SearchIntent,
    SearchIntentClassifyRequest,
    SearchIntentClassifyResponse,
    SerpFeatureType,
)


class PaaEngine:
    """Enterprise People Also Ask & Search Intent Intelligence Engine."""

    STOPWORDS: Set[str] = {
        "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
        "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
        "below", "between", "both", "but", "by", "can", "can't", "cannot", "could",
        "did", "do", "does", "doing", "down", "during", "each", "few", "for", "from",
        "further", "had", "has", "have", "having", "he", "her", "here", "hers", "herself",
        "him", "himself", "his", "how", "i", "if", "in", "into", "is", "isn't", "it",
        "its", "itself", "just", "me", "more", "most", "my", "myself", "no", "nor",
        "not", "of", "off", "on", "once", "only", "or", "other", "ought", "our", "ours",
        "ourselves", "out", "over", "own", "same", "she", "should", "so", "some", "such",
        "than", "that", "the", "their", "theirs", "them", "themselves", "then", "there",
        "these", "they", "this", "those", "through", "to", "too", "under", "until", "up",
        "very", "was", "wasn't", "we", "were", "what", "when", "where", "which", "while",
        "who", "whom", "why", "with", "would", "you", "your", "yours", "yourself",
    }

    INTENT_KEYWORDS: Dict[SearchIntent, List[str]] = {
        SearchIntent.TRANSACTIONAL: [
            "buy", "order", "purchase", "discount", "coupon", "deal", "cheap", "sale",
            "pricing", "price", "cost", "quote", "checkout", "subscribe", "subscription",
            "for sale", "shop", "hire", "booking", "reserve", "promo",
        ],
        SearchIntent.COMMERCIAL: [
            "best", "review", "reviews", "top 10", "top 5", "comparison", "vs", "versus",
            "alternative", "alternatives", "rated", "compare", "buyer", "buyers guide",
            "worth it", "recommended", "difference between",
        ],
        SearchIntent.INFORMATIONAL: [
            "how to", "what is", "why", "when", "where", "who", "tutorial", "guide",
            "learn", "explain", "meaning", "definition", "tips", "steps", "can i",
            "does", "is it possible", "how do", "overview", "example",
        ],
        SearchIntent.NAVIGATIONAL: [
            "login", "log in", "sign in", "sign up", "portal", "official site", "account",
            "download", "dashboard", "app", "homepage", "customer service", "support phone",
        ],
        SearchIntent.LOCAL: [
            "near me", "nearby", "directions", "open now", "hours", "address", "phone number",
            "store locator", "clinic", "restaurant", "plumber", "doctor", "dentist", "in ",
        ],
    }

    ALLOWED_FAQ_HTML_TAGS = {"a", "b", "strong", "i", "em", "p", "br", "ul", "ol", "li"}

    # ==========================================================================
    # Tokenization & Similarity
    # ==========================================================================

    def tokenize(self, text: str, remove_stopwords: bool = True) -> Set[str]:
        """Normalize text into clean lowercase token set."""
        if not text:
            return set()
        clean = re.sub(r"[^a-zA-Z0-9\s]", " ", text.lower())
        tokens = set(clean.split())
        if remove_stopwords:
            tokens = {t for t in tokens if t not in self.STOPWORDS and len(t) > 1}
        return tokens

    def jaccard_similarity(self, set_a: Set[str], set_b: Set[str]) -> float:
        """Compute Jaccard similarity index between two token sets."""
        if not set_a or not set_b:
            return 0.0
        union = set_a.union(set_b)
        return len(set_a.intersection(set_b)) / len(union)

    # ==========================================================================
    # Search Intent Classification
    # ==========================================================================

    def classify_intent(
        self, request: SearchIntentClassifyRequest
    ) -> SearchIntentClassifyResponse:
        """Classify search query into primary and secondary search intents."""
        raw_query = request.query.strip().lower()
        if not raw_query:
            raise ValueError("Query string cannot be empty.")

        scores: Dict[SearchIntent, float] = {
            SearchIntent.INFORMATIONAL: 0.1,
            SearchIntent.COMMERCIAL: 0.05,
            SearchIntent.TRANSACTIONAL: 0.05,
            SearchIntent.NAVIGATIONAL: 0.05,
            SearchIntent.LOCAL: 0.05,
        }
        matched_signals: List[str] = []

        # 1. Lexical Keyword Matching in Query
        for intent, keywords in self.INTENT_KEYWORDS.items():
            for kw in keywords:
                pattern = r"\b" + re.escape(kw) + r"\b"
                if re.search(pattern, raw_query):
                    scores[intent] += 0.5
                    matched_signals.append(f"Query matched '{kw}' ({intent.value})")

        # 2. SERP Feature Correlation
        if request.serp_features:
            for feature in request.serp_features:
                if feature == SerpFeatureType.SHOPPING_ADS:
                    scores[SearchIntent.TRANSACTIONAL] += 0.4
                    matched_signals.append("SERP has Shopping Ads (Transactional boost)")
                elif feature == SerpFeatureType.LOCAL_PACK:
                    scores[SearchIntent.LOCAL] += 0.5
                    matched_signals.append("SERP has Local 3-Pack (Local boost)")
                elif feature in (
                    SerpFeatureType.FEATURED_SNIPPET,
                    SerpFeatureType.PEOPLE_ALSO_ASK,
                    SerpFeatureType.AI_OVERVIEW,
                ):
                    scores[SearchIntent.INFORMATIONAL] += 0.3
                    matched_signals.append(f"SERP has {feature.value} (Informational boost)")
                elif feature == SerpFeatureType.SITELINKS:
                    scores[SearchIntent.NAVIGATIONAL] += 0.35
                    matched_signals.append("SERP has Sitelinks (Navigational boost)")
                elif feature == SerpFeatureType.VIDEO_CAROUSEL:
                    scores[SearchIntent.INFORMATIONAL] += 0.2
                    matched_signals.append("SERP has Video Carousel (Informational boost)")

        # 3. Top Titles Semantic Signals
        if request.top_titles:
            for title in request.top_titles:
                t_lower = title.lower()
                for intent, keywords in self.INTENT_KEYWORDS.items():
                    for kw in keywords:
                        if re.search(r"\b" + re.escape(kw) + r"\b", t_lower):
                            scores[intent] += 0.08
                            if f"Title matched '{kw}'" not in matched_signals:
                                matched_signals.append(f"Title matched '{kw}' ({intent.value})")

        # Normalize scores
        total_score = sum(scores.values())
        norm_scores = {k: v / total_score for k, v in scores.items()}
        sorted_intents = sorted(norm_scores.items(), key=lambda item: item[1], reverse=True)

        primary_intent, primary_score = sorted_intents[0]
        secondary_intent: Optional[SearchIntent] = None
        if len(sorted_intents) > 1:
            second_intent, second_score = sorted_intents[1]
            if second_score >= 0.22 and (second_score / primary_score) >= 0.45:
                secondary_intent = second_intent

        confidence = round(min(0.99, max(0.40, primary_score)), 2)

        # Strategy recommendation based on primary intent
        strategies = {
            SearchIntent.INFORMATIONAL: (
                "Publish a comprehensive BLUF guide with direct answer boxes, structured H2/H3 sections, "
                "step-by-step lists, and FAQ Schema markup to target Featured Snippets and PAA accordions."
            ),
            SearchIntent.COMMERCIAL: (
                "Publish an unbiased comparative roundup with detailed feature matrices, pricing tables, "
                "pros & cons lists, user reviews, and clear buyer recommendation criteria."
            ),
            SearchIntent.TRANSACTIONAL: (
                "Optimize high-converting product/service landing pages with transparent pricing, instant CTA buttons, "
                "trust badges, security seals, and streamlined checkout/inquiry flows."
            ),
            SearchIntent.NAVIGATIONAL: (
                "Ensure official domain authority with Brand Knowledge Graph schema, prominent Sitelinks, "
                "intuitive primary navigation, and direct login/account portal entry points."
            ),
            SearchIntent.LOCAL: (
                "Deploy geo-targeted landing page with embedded Google Map, verified NAP footer, localized landmarks, "
                "operating hours, and Schema.org LocalBusiness structured data."
            ),
        }

        return SearchIntentClassifyResponse(
            query=request.query,
            primary_intent=primary_intent,
            secondary_intent=secondary_intent,
            intent_confidence=confidence,
            matched_signals=matched_signals[:10],
            recommended_serp_strategy=strategies[primary_intent],
        )

    # ==========================================================================
    # Answer Formatting & Heading Heuristics
    # ==========================================================================

    def determine_answer_format(self, question: str) -> AnswerFormatType:
        """Determine the optimal Featured Snippet format for a given question."""
        q = question.lower()
        if any(q.startswith(p) for p in ("how to", "how do", "steps to", "ways to", "tips for", "methods")):
            return AnswerFormatType.LIST
        if any(p in q for p in ("best", "checklist", "top ", "list of")):
            return AnswerFormatType.LIST
        if any(q.startswith(p) for p in ("what is", "define", "what does", "meaning of", "definition of")):
            return AnswerFormatType.DEFINITION
        if any(p in q for p in (" vs ", " versus ", "difference between", "compare", "comparison", "cost of", "pricing")):
            return AnswerFormatType.TABLE
        return AnswerFormatType.PARAGRAPH

    def suggest_h2(self, question: str) -> str:
        """Convert a raw PAA question into an optimized, authoritative H2 heading."""
        cleaned = question.strip().rstrip("?").strip()
        # Capitalize nicely
        if not cleaned:
            return "Key Question Overview"
        # If starts with interrogative, turn into title case question
        words = cleaned.split()
        title_case = " ".join(w.capitalize() if w.lower() not in self.STOPWORDS else w.lower() for w in words)
        title_case = title_case[0].upper() + title_case[1:]
        return f"{title_case}?"

    def synthesize_answer_snippet(
        self, question: str, format_type: AnswerFormatType, query: str
    ) -> str:
        """Synthesize a concise, direct BLUF answer under 58 words (~300 chars)."""
        clean_q = question.strip().rstrip("?")
        if format_type == AnswerFormatType.DEFINITION:
            return (
                f"{clean_q.capitalize()} refers to the core principles and methodologies governing {query}. "
                f"It directly impacts execution speed, reliability, and standards compliance by standardizing best practices."
            )
        if format_type == AnswerFormatType.LIST:
            return (
                f"To address {clean_q.lower()}: 1. Review baseline prerequisites. "
                f"2. Configure core parameters according to documented standards. "
                f"3. Validate output using automated diagnostic tools. 4. Monitor operational health metrics continuously."
            )
        if format_type == AnswerFormatType.TABLE:
            return (
                f"Evaluating {clean_q.lower()} requires comparing upfront investment, operational complexity, "
                f"scalability ceilings, and team maintenance overhead to determine the highest net value option."
            )
        return (
            f"Addressing {clean_q.lower()} fundamentally depends on system architecture and business goals. "
            f"Implementing industry-standard recommendations ensures optimal performance, high search visibility, and predictable reliability."
        )

    # ==========================================================================
    # Question Clustering Engine
    # ==========================================================================

    def cluster_questions(self, request: PaaClusterRequest) -> PaaClusterResponse:
        """Group raw PAA questions into thematic clusters with intent and answer format."""
        if not request.query.strip():
            raise ValueError("Query string cannot be empty.")
        if not request.questions:
            raise ValueError("Questions list cannot be empty.")

        # Classify dominant intent of root query
        root_intent_res = self.classify_intent(
            SearchIntentClassifyRequest(query=request.query)
        )
        dominant_intent = root_intent_res.primary_intent

        raw_items = request.questions
        clusters_raw: List[List[PaaQuestionItem]] = []

        # Perform clustering using token Jaccard similarity
        for item in raw_items:
            q_text = item.question.strip()
            if not q_text:
                continue
            item_tokens = self.tokenize(q_text)

            assigned = False
            for cluster in clusters_raw:
                # Compare against the representative item of the cluster
                rep_tokens = self.tokenize(cluster[0].question)
                sim = self.jaccard_similarity(item_tokens, rep_tokens)
                if sim >= request.similarity_threshold:
                    cluster.append(item)
                    assigned = True
                    break

            if not assigned:
                clusters_raw.append([item])

        # Synthesize PaaCluster objects
        final_clusters: List[PaaCluster] = []
        for cluster_items in clusters_raw:
            rep_question = cluster_items[0].question.strip()
            format_type = self.determine_answer_format(rep_question)
            h2_heading = self.suggest_h2(rep_question)
            rec_answer = self.synthesize_answer_snippet(rep_question, format_type, request.query)

            # Cluster intent
            item_intent_res = self.classify_intent(
                SearchIntentClassifyRequest(query=rep_question)
            )

            # Deduplicate questions within cluster by clean text
            seen_q = set()
            deduped_items: List[PaaQuestionItem] = []
            for itm in cluster_items:
                normalized = itm.question.strip().lower()
                if normalized not in seen_q:
                    seen_q.add(normalized)
                    deduped_items.append(itm)

            final_clusters.append(
                PaaCluster(
                    cluster_name=rep_question.rstrip("?"),
                    intent=item_intent_res.primary_intent,
                    answer_format=format_type,
                    questions=deduped_items,
                    suggested_h2=h2_heading,
                    recommended_answer_snippet=rec_answer,
                )
            )

        return PaaClusterResponse(
            query=request.query,
            dominant_intent=dominant_intent,
            clusters=final_clusters,
            total_questions=len(raw_items),
            deduplicated_count=len(final_clusters),
        )

    # ==========================================================================
    # Schema.org FAQPage & QAPage Generator
    # ==========================================================================

    def generate_faq_schema(
        self, request: FaqSchemaGenerateRequest
    ) -> FaqSchemaGenerateResponse:
        """Synthesize Schema.org FAQPage or QAPage JSON-LD structured data with verification."""
        if not request.questions:
            raise ValueError("Questions list cannot be empty for FAQ schema generation.")

        schema_type = "QAPage" if request.schema_type.lower() == "qapage" else "FAQPage"
        validation_issues: List[str] = []
        main_entities: List[Dict[str, Any]] = []

        for idx, q_item in enumerate(request.questions):
            q_text = q_item.question.strip()
            ans_text = (q_item.answer or "").strip()

            if not q_text:
                validation_issues.append(f"Item #{idx + 1}: Missing question text.")
                continue

            if not ans_text:
                validation_issues.append(f"Item #{idx + 1} ('{q_text}'): Missing answer text.")
                continue

            # Length audits
            words = ans_text.split()
            if len(words) < 10:
                validation_issues.append(
                    f"Item #{idx + 1} ('{q_text}'): Answer is very brief ({len(words)} words). Aim for 20-50 words for optimal snippet capture."
                )
            elif len(words) > 250:
                validation_issues.append(
                    f"Item #{idx + 1} ('{q_text}'): Answer is excessively long ({len(words)} words). Google prefers concise answers under 150 words."
                )

            # HTML Tag Audit: Google allows only specific markup in FAQ schema
            found_tags = re.findall(r"<([a-zA-Z0-9]+)[\s>]", ans_text)
            disallowed = [tag for tag in found_tags if tag.lower() not in self.ALLOWED_FAQ_HTML_TAGS]
            if disallowed:
                validation_issues.append(
                    f"Item #{idx + 1} ('{q_text}'): Disallowed HTML tags found: {disallowed}. Google FAQ schema only allows: {sorted(self.ALLOWED_FAQ_HTML_TAGS)}."
                )

            question_obj: Dict[str, Any] = {
                "@type": "Question",
                "name": q_text if q_text.endswith("?") else f"{q_text}?",
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": ans_text,
                },
            }
            main_entities.append(question_obj)

        json_ld: Dict[str, Any] = {
            "@context": "https://schema.org",
            "@type": schema_type,
            "mainEntity": main_entities,
        }

        script_tag = (
            '<script type="application/ld+json">\n'
            + json.dumps(json_ld, indent=2)
            + "\n</script>"
        )

        rich_eligible = (
            len(main_entities) > 0
            and not any("Missing" in err or "Disallowed" in err for err in validation_issues)
        )

        return FaqSchemaGenerateResponse(
            json_ld=json_ld,
            script_tag=script_tag,
            question_count=len(main_entities),
            rich_result_eligible=rich_eligible,
            validation_issues=validation_issues,
        )

    # ==========================================================================
    # Standards Catalog
    # ==========================================================================

    def get_standards(self) -> PaaStandardsResponse:
        """Return authoritative standards on SERP features, PAA mechanics, and intent."""
        return PaaStandardsResponse(
            intent_definitions={
                "Informational": "User seeks knowledge, explanations, concepts, or tutorials (represented by questions, guides, Wikipedia).",
                "Commercial": "User investigates solutions, evaluates alternatives, and compares products before a purchasing decision.",
                "Transactional": "User exhibits high intent to execute a purchase, booking, signup, or immediate conversion.",
                "Navigational": "User intends to reach a specific, pre-determined brand portal, application, or web page.",
                "Local": "User seeks services, businesses, or physical locations within geographic proximity.",
            },
            paa_mechanics={
                "dynamic_expansion": "Clicking an accordion card triggers asynchronous injection of 2-4 related child questions into the SERP.",
                "infinite_depth": "PAA graphs can expand to dozens of tiers, serving as a recursive map of related user micro-intents.",
                "ranking_factor": "Google extracts PAA answers directly from high-authority organic results ranking on pages 1-3 using semantic sentence embedding models.",
            },
            featured_snippet_rules={
                "bluf_principle": "Bottom Line Up Front: State the direct, factual answer in the very first sentence without introductory filler or preamble.",
                "optimal_length": "Paragraph snippets target 40-58 words (approx. 250-320 characters).",
                "list_formatting": "Use clean HTML ordered <ol> or unordered <ul> lists with concise items (<10 words per item) for 'how-to' or 'best' queries.",
                "table_formatting": "Use semantic <table> tags with clear <th> headers and max 3-4 columns for comparison or pricing queries.",
            },
            faq_schema_guidelines={
                "google_august_2023_update": "Google restricted visual FAQ rich result display in SERPs primarily to authoritative government and healthcare domains.",
                "ai_search_retention": "FAQ structured data remains critically valuable for LLMs, Google AI Overviews, Perplexity Pro, and ChatGPT Search retrieval.",
                "content_parity": "All questions and answers specified in FAQPage schema must be fully visible and accessible in the page's HTML body.",
                "no_advertising": "Do not include promotional sales pitches or repetitive keyword stuffing in FAQ answer text.",
            },
        )
