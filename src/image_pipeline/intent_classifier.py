"""
IntentClassifier — Search intent, user intent, and article type classification.

Classifies both the search intent (why someone would find this page)
and the editorial intent (what the page is trying to accomplish),
then determines the article type which drives image decisions downstream.
"""

from __future__ import annotations

import re
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class SearchIntent(Enum):
    """Standard search intent taxonomy."""
    INFORMATIONAL = "informational"
    COMMERCIAL = "commercial"
    TRANSACTIONAL = "transactional"
    NAVIGATIONAL = "navigational"


class ArticleType(Enum):
    """Content format classification — drives image type decisions."""
    NEWS = "news"
    EXPLAINER = "explainer"
    PRODUCT_PAGE = "product_page"
    COMPARISON = "comparison"
    OPINION_EDITORIAL = "opinion_editorial"
    TUTORIAL = "tutorial"
    LANDING_PAGE = "landing_page"
    CASE_STUDY = "case_study"
    RESOURCE_HUB = "resource_hub"
    FAQ = "faq"
    TECHNICAL_REFERENCE = "technical_reference"
    CATEGORY_PAGE = "category_page"


class UserGoal(Enum):
    """What the user is trying to accomplish when viewing this page."""
    LEARN = "learn"                   # understand a concept
    EVALUATE = "evaluate"             # compare options, make a decision
    EXECUTE = "execute"               # follow steps, implement something
    DISCOVER = "discover"             # browse, explore options
    PURCHASE = "purchase"             # buy, convert, sign up
    REFERENCE = "reference"           # look up a spec, check a detail
    VALIDATE = "validate"             # confirm understanding, verify a claim


# ---------------------------------------------------------------------------
# Output: IntentProfile
# ---------------------------------------------------------------------------

@dataclass
class IntentProfile:
    """
    Complete intent classification for a page.
    Used by ImageDecisioner and PromptBuilder to determine
    what visual treatment serves the user's goal.
    """

    # ── Search intent ─────────────────────────────────────────────
    search_intent: SearchIntent = SearchIntent.INFORMATIONAL
    search_intent_confidence: float = 0.5
    search_intent_signals: List[str] = field(default_factory=list)

    # ── Article type ──────────────────────────────────────────────
    article_type: ArticleType = ArticleType.EXPLAINER
    article_type_confidence: float = 0.5
    article_type_signals: List[str] = field(default_factory=list)

    # ── User goal ─────────────────────────────────────────────────
    primary_user_goal: UserGoal = UserGoal.LEARN
    secondary_user_goals: List[UserGoal] = field(default_factory=list)

    # ── Editorial intent ──────────────────────────────────────────
    editorial_purpose: str = ""           # e.g. "establish authority", "drive sign-ups"
    desired_reader_action: str = ""       # what the author wants the reader to do
    content_lifecycle_stage: str = ""     # awareness, consideration, decision, retention

    # ── Visual implications ───────────────────────────────────────
    image_urgency: str = "standard"       # how important the hero image is: critical, standard, optional
    visual_tone_directive: str = ""       # e.g. "professional and precise", "warm and approachable"

    def summary(self) -> Dict[str, Any]:
        return {
            "search_intent": self.search_intent.value,
            "article_type": self.article_type.value,
            "user_goal": self.primary_user_goal.value,
            "editorial_purpose": self.editorial_purpose,
            "lifecycle_stage": self.content_lifecycle_stage,
            "image_urgency": self.image_urgency,
        }


# ---------------------------------------------------------------------------
# Signal definitions
# ---------------------------------------------------------------------------

SEARCH_INTENT_SIGNALS = {
    SearchIntent.INFORMATIONAL: {
        "title_patterns": [
            r"\bhow\s+to\b", r"\bwhat\s+is\b", r"\bwhy\b", r"\bguide\b",
            r"\bexplained\b", r"\bunderstanding\b", r"\bbasics\b", r"\b101\b",
            r"\boverview\b", r"\bintroduction\b", r"\bbenefits\s+of\b",
        ],
        "content_signals": [
            "definition", "explanation", "history", "background",
            "introduction", "basics", "fundamentals", "overview",
        ],
        "weight": 1.0,
    },
    SearchIntent.COMMERCIAL: {
        "title_patterns": [
            r"\bbest\b", r"\btop\s+\d+\b", r"\bvs\b", r"\bversus\b",
            r"\bcompar", r"\breview\b", r"\balternativ", r"\bcheapest\b",
        ],
        "content_signals": [
            "pros and cons", "comparison", "features", "specifications",
            "rating", "benchmark", "alternative", "competitor",
        ],
        "weight": 1.0,
    },
    SearchIntent.TRANSACTIONAL: {
        "title_patterns": [
            r"\bbuy\b", r"\bprice\b", r"\border\b", r"\bsubscri",
            r"\bdiscount\b", r"\bcoupon\b", r"\bfree\s+trial\b",
            r"\bget\s+started\b", r"\bsign\s+up\b",
        ],
        "content_signals": [
            "add to cart", "checkout", "shipping", "delivery",
            "payment", "subscription", "pricing plan", "free trial",
        ],
        "weight": 1.2,  # Higher weight — transactional is high-confidence when detected
    },
    SearchIntent.NAVIGATIONAL: {
        "title_patterns": [
            r"\blogin\b", r"\bsign\s+in\b", r"\bdocumentation\b",
            r"\bsupport\b", r"\bcontact\b", r"\bhelp\s+center\b",
        ],
        "content_signals": [
            "login", "dashboard", "my account", "documentation",
            "api reference", "support ticket",
        ],
        "weight": 0.8,
    },
}

ARTICLE_TYPE_SIGNALS = {
    ArticleType.NEWS: {
        "title_patterns": [r"\bannounce", r"\blaunch", r"\brelease", r"\bupdate\b", r"\breport"],
        "structural": ["dateline", "source_attribution", "press_release_format"],
        "content_signals": ["announced", "reported", "according to", "press release",
                           "breaking", "update", "latest", "sources say"],
        "min_confidence": 0.3,
    },
    ArticleType.EXPLAINER: {
        "title_patterns": [r"\bwhat\s+is\b", r"\bexplained\b", r"\bguide\b",
                          r"\bunderstanding\b", r"\b101\b", r"\bintroduction\b"],
        "structural": ["definition_section", "background_section", "progressive_depth"],
        "content_signals": ["what is", "how does", "explained", "in simple terms",
                           "definition", "overview", "introduction"],
        "min_confidence": 0.2,
    },
    ArticleType.PRODUCT_PAGE: {
        "title_patterns": [r"\bproduct\b", r"\bspecification", r"\bfeatures\b"],
        "structural": ["specs_table", "cta_buttons", "pricing_section"],
        "content_signals": ["specifications", "add to cart", "buy now", "in stock",
                           "warranty", "dimensions", "weight", "includes"],
        "min_confidence": 0.4,
    },
    ArticleType.COMPARISON: {
        "title_patterns": [r"\bvs\b", r"\bversus\b", r"\bcompar", r"\bbest\b",
                          r"\btop\s+\d+\b", r"\balternativ"],
        "structural": ["comparison_table", "pros_cons_lists", "winner_section"],
        "content_signals": ["compared to", "pros and cons", "winner", "runner-up",
                           "better than", "worse than", "alternative"],
        "min_confidence": 0.3,
    },
    ArticleType.OPINION_EDITORIAL: {
        "title_patterns": [r"\bopinion\b", r"\bwhy\s+i\b", r"\bi\s+think\b",
                          r"\bmy\s+take\b", r"\bcommentary\b"],
        "structural": ["first_person", "argument_structure", "call_to_action"],
        "content_signals": ["i think", "i believe", "in my experience", "my view",
                           "opinion", "argument", "perspective", "commentary"],
        "min_confidence": 0.3,
    },
    ArticleType.TUTORIAL: {
        "title_patterns": [r"\bhow\s+to\b", r"\btutorial\b", r"\bstep[\s-]+by[\s-]+step\b",
                          r"\bwalkthrough\b", r"\bsetup\s+guide\b"],
        "structural": ["numbered_steps", "code_blocks", "screenshots"],
        "content_signals": ["step 1", "step 2", "first,", "next,", "finally,",
                           "follow along", "in this tutorial", "let's start"],
        "min_confidence": 0.3,
    },
    ArticleType.LANDING_PAGE: {
        "title_patterns": [r"\bget\s+started\b", r"\btry\s+free\b", r"\bjoin\b"],
        "structural": ["hero_section", "social_proof", "multiple_ctas"],
        "content_signals": ["sign up", "get started", "free trial", "request a demo",
                           "trusted by", "customers", "testimonial"],
        "min_confidence": 0.4,
    },
    ArticleType.CASE_STUDY: {
        "title_patterns": [r"\bcase\s+study\b", r"\bsuccess\s+story\b", r"\bhow\s+\w+\s+achiev"],
        "structural": ["challenge_solution_result", "quotes", "metrics"],
        "content_signals": ["challenge", "solution", "result", "outcome",
                           "increased by", "reduced by", "achieved", "roi"],
        "min_confidence": 0.4,
    },
    ArticleType.FAQ: {
        "title_patterns": [r"\bfaq\b", r"\bfrequently\s+asked\b", r"\bquestions\b"],
        "structural": ["question_answer_pairs", "accordion"],
        "content_signals": ["question", "answer", "frequently asked",
                           "common questions", "q:", "a:"],
        "min_confidence": 0.4,
    },
    ArticleType.TECHNICAL_REFERENCE: {
        "title_patterns": [r"\breference\b", r"\bdocumentation\b", r"\bapi\b",
                          r"\bspecification\b", r"\bstandard\b"],
        "structural": ["code_samples", "parameter_tables", "version_notes"],
        "content_signals": ["parameter", "returns", "example", "deprecated",
                           "version", "syntax", "type", "default value"],
        "min_confidence": 0.3,
    },
    ArticleType.CATEGORY_PAGE: {
        "title_patterns": [r"\bcategory\b", r"\bproducts\b", r"\ball\s+\w+\b"],
        "structural": ["grid_layout", "filter_facets", "pagination"],
        "content_signals": ["browse", "filter", "sort by", "showing",
                           "products", "items", "results"],
        "min_confidence": 0.4,
    },
}

# User goal mapping from article type × search intent
GOAL_MAP = {
    (ArticleType.EXPLAINER, SearchIntent.INFORMATIONAL): UserGoal.LEARN,
    (ArticleType.TUTORIAL, SearchIntent.INFORMATIONAL): UserGoal.EXECUTE,
    (ArticleType.COMPARISON, SearchIntent.COMMERCIAL): UserGoal.EVALUATE,
    (ArticleType.PRODUCT_PAGE, SearchIntent.TRANSACTIONAL): UserGoal.PURCHASE,
    (ArticleType.LANDING_PAGE, SearchIntent.TRANSACTIONAL): UserGoal.PURCHASE,
    (ArticleType.FAQ, SearchIntent.INFORMATIONAL): UserGoal.REFERENCE,
    (ArticleType.TECHNICAL_REFERENCE, SearchIntent.NAVIGATIONAL): UserGoal.REFERENCE,
    (ArticleType.NEWS, SearchIntent.INFORMATIONAL): UserGoal.DISCOVER,
    (ArticleType.OPINION_EDITORIAL, SearchIntent.INFORMATIONAL): UserGoal.LEARN,
    (ArticleType.CASE_STUDY, SearchIntent.COMMERCIAL): UserGoal.VALIDATE,
    (ArticleType.CATEGORY_PAGE, SearchIntent.COMMERCIAL): UserGoal.DISCOVER,
}

# Visual tone directives per article type
VISUAL_TONE_MAP = {
    ArticleType.NEWS: "timely, factual, clean — avoid decorative flourishes",
    ArticleType.EXPLAINER: "clear, welcoming, educational — illuminate the concept",
    ArticleType.PRODUCT_PAGE: "precise, professional, product-focused — instill confidence",
    ArticleType.COMPARISON: "balanced, neutral, structured — avoid favoring any option visually",
    ArticleType.OPINION_EDITORIAL: "bold, editorial, distinctive — convey a point of view",
    ArticleType.TUTORIAL: "instructional, step-oriented, practical — support the task",
    ArticleType.LANDING_PAGE: "aspirational, premium, action-oriented — support conversion",
    ArticleType.CASE_STUDY: "credible, results-oriented, professional — convey success",
    ArticleType.RESOURCE_HUB: "organized, navigational, inviting — help users find content",
    ArticleType.FAQ: "accessible, supportive, simple — reduce cognitive load",
    ArticleType.TECHNICAL_REFERENCE: "precise, minimal, functional — stay out of the way",
    ArticleType.CATEGORY_PAGE: "clean, grid-friendly, browsable — complement product tiles",
}

# Lifecycle stage mapping
LIFECYCLE_MAP = {
    ArticleType.NEWS: "awareness",
    ArticleType.EXPLAINER: "awareness",
    ArticleType.COMPARISON: "consideration",
    ArticleType.PRODUCT_PAGE: "decision",
    ArticleType.LANDING_PAGE: "decision",
    ArticleType.TUTORIAL: "retention",
    ArticleType.CASE_STUDY: "consideration",
    ArticleType.FAQ: "consideration",
    ArticleType.TECHNICAL_REFERENCE: "retention",
    ArticleType.OPINION_EDITORIAL: "awareness",
    ArticleType.CATEGORY_PAGE: "awareness",
    ArticleType.RESOURCE_HUB: "awareness",
}


# ---------------------------------------------------------------------------
# IntentClassifier
# ---------------------------------------------------------------------------

class IntentClassifier:
    """
    Classifies page intent across three dimensions:
    1. Search intent (informational, commercial, transactional, navigational)
    2. Article type (news, explainer, product, comparison, tutorial, etc.)
    3. User goal (learn, evaluate, execute, discover, purchase, reference, validate)

    Then derives editorial purpose, lifecycle stage, and visual tone directives.
    """

    def classify(
        self,
        title: str = "",
        content: str = "",
        url: str = "",
        headings: Optional[List[str]] = None,
        meta_description: str = "",
        page_understanding: Optional[Any] = None,
    ) -> IntentProfile:
        """
        Run full intent classification.

        Args:
            title: Page title
            content: Full page content
            url: Page URL
            headings: List of heading texts
            meta_description: Meta description
            page_understanding: Optional PageUnderstanding from PageAnalyzer
        """
        headings = headings or []
        profile = IntentProfile()

        title_lower = title.lower()
        content_lower = content.lower()[:5000]
        url_lower = url.lower()

        # ── 1. Search intent ──────────────────────────────────────
        self._classify_search_intent(profile, title_lower, content_lower, url_lower)

        # ── 2. Article type ───────────────────────────────────────
        self._classify_article_type(profile, title_lower, content_lower, headings, content)

        # ── 3. User goal ──────────────────────────────────────────
        self._determine_user_goal(profile)

        # ── 4. Editorial intent ───────────────────────────────────
        self._derive_editorial_intent(profile, page_understanding)

        # ── 5. Visual implications ────────────────────────────────
        self._derive_visual_implications(profile)

        logger.info(
            "IntentClassifier: search=%s (%.2f), article=%s (%.2f), goal=%s",
            profile.search_intent.value,
            profile.search_intent_confidence,
            profile.article_type.value,
            profile.article_type_confidence,
            profile.primary_user_goal.value,
        )

        return profile

    # ══════════════════════════════════════════════════════════════
    # Search intent classification
    # ══════════════════════════════════════════════════════════════

    def _classify_search_intent(
        self, profile: IntentProfile, title: str, content: str, url: str
    ) -> None:
        """Classify search intent using title patterns and content signals."""
        scores: Dict[SearchIntent, float] = {}

        for intent, config in SEARCH_INTENT_SIGNALS.items():
            score = 0.0

            # Title pattern matching (strongest signal)
            for pattern in config["title_patterns"]:
                if re.search(pattern, title):
                    score += 2.0

            # Content signal matching
            for signal in config["content_signals"]:
                if signal in content:
                    score += 0.5

            # URL signals
            url_intent_hints = {
                SearchIntent.TRANSACTIONAL: ["/buy", "/order", "/pricing", "/plans", "/checkout"],
                SearchIntent.NAVIGATIONAL: ["/login", "/docs", "/support", "/account"],
                SearchIntent.COMMERCIAL: ["/compare", "/review", "/best-", "/top-"],
                SearchIntent.INFORMATIONAL: ["/blog", "/guide", "/learn", "/how-to", "/what-is"],
            }
            for hint in url_intent_hints.get(intent, []):
                if hint in url:
                    score += 1.5

            scores[intent] = score * config["weight"]

        # Select winner
        if scores:
            winner = max(scores, key=scores.get)
            total = sum(scores.values()) or 1
            profile.search_intent = winner
            profile.search_intent_confidence = min(1.0, scores[winner] / max(total * 0.5, 1))
            profile.search_intent_signals = [
                f"{intent.value}={score:.1f}" for intent, score in scores.items() if score > 0
            ]

    # ══════════════════════════════════════════════════════════════
    # Article type classification
    # ══════════════════════════════════════════════════════════════

    def _classify_article_type(
        self,
        profile: IntentProfile,
        title: str,
        content: str,
        headings: List[str],
        raw_content: str,
    ) -> None:
        """Classify article type using title, content, and structural signals."""
        scores: Dict[ArticleType, float] = {}

        for article_type, config in ARTICLE_TYPE_SIGNALS.items():
            score = 0.0

            # Title patterns (strong signal)
            for pattern in config["title_patterns"]:
                if re.search(pattern, title):
                    score += 3.0

            # Content signals
            for signal in config["content_signals"]:
                if signal in content:
                    score += 0.8

            # Structural signals
            structural = config.get("structural", [])
            if "numbered_steps" in structural:
                step_count = len(re.findall(r'(?:^|\n)\s*(?:step\s+)?\d+[.)]\s', raw_content, re.I))
                if step_count >= 3:
                    score += 2.0
            if "code_blocks" in structural and ("```" in raw_content or "<code>" in raw_content):
                score += 1.5
            if "comparison_table" in structural and ("|" in raw_content and raw_content.count("|") > 10):
                score += 2.0
            if "question_answer_pairs" in structural:
                qa_count = len(re.findall(r'\?\s*\n', raw_content))
                if qa_count >= 3:
                    score += 2.0
            if "first_person" in structural:
                first_person_count = len(re.findall(r'\bi\s+(?:think|believe|feel|argue|would)\b', content))
                if first_person_count >= 2:
                    score += 1.5

            scores[article_type] = score

        # Select winner
        if scores:
            winner = max(scores, key=scores.get)
            total = sum(scores.values()) or 1
            confidence = min(1.0, scores[winner] / max(total * 0.4, 1))

            # Apply minimum confidence threshold
            min_conf = ARTICLE_TYPE_SIGNALS.get(winner, {}).get("min_confidence", 0.2)
            if confidence >= min_conf:
                profile.article_type = winner
                profile.article_type_confidence = confidence
            else:
                profile.article_type = ArticleType.EXPLAINER  # safe default
                profile.article_type_confidence = 0.3

            profile.article_type_signals = [
                f"{at.value}={s:.1f}" for at, s in scores.items() if s > 0
            ]

    # ══════════════════════════════════════════════════════════════
    # User goal
    # ══════════════════════════════════════════════════════════════

    def _determine_user_goal(self, profile: IntentProfile) -> None:
        """Determine primary and secondary user goals from article type × search intent."""
        key = (profile.article_type, profile.search_intent)
        profile.primary_user_goal = GOAL_MAP.get(key, UserGoal.LEARN)

        # Secondary goals
        secondary = set()
        # All informational content has a learning component
        if profile.search_intent == SearchIntent.INFORMATIONAL:
            secondary.add(UserGoal.LEARN)
        # Commercial intent always includes evaluation
        if profile.search_intent == SearchIntent.COMMERCIAL:
            secondary.add(UserGoal.EVALUATE)
        # Tutorials always include execution
        if profile.article_type == ArticleType.TUTORIAL:
            secondary.add(UserGoal.EXECUTE)
        # Product pages include evaluation
        if profile.article_type == ArticleType.PRODUCT_PAGE:
            secondary.add(UserGoal.EVALUATE)

        secondary.discard(profile.primary_user_goal)
        profile.secondary_user_goals = list(secondary)

    # ══════════════════════════════════════════════════════════════
    # Editorial intent
    # ══════════════════════════════════════════════════════════════

    def _derive_editorial_intent(
        self, profile: IntentProfile, page_understanding: Optional[Any]
    ) -> None:
        """Derive editorial purpose and desired reader action."""

        purpose_map = {
            ArticleType.NEWS: "inform the audience about a timely development",
            ArticleType.EXPLAINER: "educate the reader and establish subject authority",
            ArticleType.PRODUCT_PAGE: "drive product consideration and purchase",
            ArticleType.COMPARISON: "help the reader evaluate options and make a decision",
            ArticleType.OPINION_EDITORIAL: "share a perspective and spark discussion",
            ArticleType.TUTORIAL: "guide the reader through a task to successful completion",
            ArticleType.LANDING_PAGE: "convert the visitor into a lead or customer",
            ArticleType.CASE_STUDY: "demonstrate credibility through real-world results",
            ArticleType.FAQ: "resolve common questions efficiently",
            ArticleType.TECHNICAL_REFERENCE: "provide accurate lookup information",
            ArticleType.RESOURCE_HUB: "organize resources for discovery and navigation",
            ArticleType.CATEGORY_PAGE: "facilitate product browsing and selection",
        }

        action_map = {
            ArticleType.NEWS: "stay informed, share with colleagues",
            ArticleType.EXPLAINER: "understand the concept, explore related content",
            ArticleType.PRODUCT_PAGE: "add to cart, request a quote",
            ArticleType.COMPARISON: "select the best option, proceed to evaluation",
            ArticleType.OPINION_EDITORIAL: "consider the argument, form own opinion",
            ArticleType.TUTORIAL: "follow the steps, complete the task",
            ArticleType.LANDING_PAGE: "sign up, request demo, start trial",
            ArticleType.CASE_STUDY: "build confidence, move to evaluation",
            ArticleType.FAQ: "find answer, resolve concern",
            ArticleType.TECHNICAL_REFERENCE: "find the needed detail, implement correctly",
            ArticleType.RESOURCE_HUB: "find the right resource, continue deeper",
            ArticleType.CATEGORY_PAGE: "browse products, filter to relevant items",
        }

        profile.editorial_purpose = purpose_map.get(profile.article_type, "inform and engage")
        profile.desired_reader_action = action_map.get(profile.article_type, "continue reading")
        profile.content_lifecycle_stage = LIFECYCLE_MAP.get(profile.article_type, "awareness")

    # ══════════════════════════════════════════════════════════════
    # Visual implications
    # ══════════════════════════════════════════════════════════════

    def _derive_visual_implications(self, profile: IntentProfile) -> None:
        """Determine how intent affects image requirements."""

        # Visual tone from article type
        profile.visual_tone_directive = VISUAL_TONE_MAP.get(
            profile.article_type,
            "professional, clear, relevant — support the content"
        )

        # Image urgency
        critical_types = {ArticleType.LANDING_PAGE, ArticleType.PRODUCT_PAGE, ArticleType.NEWS}
        optional_types = {ArticleType.TECHNICAL_REFERENCE, ArticleType.FAQ}

        if profile.article_type in critical_types:
            profile.image_urgency = "critical"
        elif profile.article_type in optional_types:
            profile.image_urgency = "optional"
        else:
            profile.image_urgency = "standard"
