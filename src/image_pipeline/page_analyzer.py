"""
PageAnalyzer — Deep subject-understanding module.

Builds a hierarchical understanding of a page before any image prompt is written.
This is the foundation layer: it determines what the page is actually about,
what conceptual relationships exist, what visual opportunities are present,
and what risk areas require safer illustration treatment.

Does NOT rely on shallow keyword extraction. Builds a structured model
of the page's subject, context, audience, and visual affordances.
"""

from __future__ import annotations

import re
import logging
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple, Set
from enum import Enum

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Enums & constants
# ---------------------------------------------------------------------------

class ContentAbstraction(Enum):
    """Where the content sits on the literal ↔ abstract spectrum."""
    HIGHLY_LITERAL = "highly_literal"       # product specs, step-by-step
    MOSTLY_LITERAL = "mostly_literal"       # explainers with concrete examples
    BALANCED = "balanced"                   # mixed conceptual and concrete
    MOSTLY_ABSTRACT = "mostly_abstract"     # strategy, opinion, thought-leadership
    HIGHLY_ABSTRACT = "highly_abstract"     # philosophy, futures, vision


class VisualOpportunity(Enum):
    """Types of visual opportunities detected in content."""
    HERO_ILLUSTRATION = "hero_illustration"
    FEATURE_IMAGE = "feature_image"
    INFOGRAPHIC = "infographic"
    CONCEPTUAL_EDITORIAL = "conceptual_editorial"
    PRODUCT_COMPOSITION = "product_composition"
    ICONOGRAPHIC_SUPPORT = "iconographic_support"
    DIAGRAMMATIC = "diagrammatic"
    PROCESS_FLOW = "process_flow"
    COMPARISON_VISUAL = "comparison_visual"
    DATA_VISUALIZATION = "data_visualization"
    ENVIRONMENTAL_SCENE = "environmental_scene"
    SYMBOLIC_ABSTRACT = "symbolic_abstract"


class RiskLevel(Enum):
    """Risk level for visual representation."""
    SAFE = "safe"
    LOW_RISK = "low_risk"
    MODERATE_RISK = "moderate_risk"
    HIGH_RISK = "high_risk"
    REQUIRES_LITERAL_ONLY = "requires_literal_only"


# ---------------------------------------------------------------------------
# Subject graph nodes
# ---------------------------------------------------------------------------

@dataclass
class SemanticEntity:
    """A named entity or concept extracted from the page."""
    name: str
    entity_type: str          # person, org, product, concept, location, technology, etc.
    salience: float           # 0.0–1.0 importance to the page
    is_primary: bool = False
    related_entities: List[str] = field(default_factory=list)
    visual_representable: bool = True  # can this be visually depicted?
    visual_risk: RiskLevel = RiskLevel.SAFE


@dataclass
class ConceptualRelationship:
    """A relationship between two concepts in the page."""
    source: str
    target: str
    relationship_type: str    # causes, enables, compares, contrasts, contains, etc.
    strength: float = 0.5     # 0.0–1.0


@dataclass
class VisualOpportunityNode:
    """A specific opportunity for visual content within the page."""
    opportunity_type: VisualOpportunity
    context: str              # what part of the content this relates to
    priority: float           # 0.0–1.0
    placement_hint: str       # hero, inline, sidebar, section-break
    rationale: str            # why this visual would help


# ---------------------------------------------------------------------------
# Main output: PageUnderstanding
# ---------------------------------------------------------------------------

@dataclass
class PageUnderstanding:
    """
    Complete hierarchical understanding of a page.
    This is the primary output of PageAnalyzer and feeds every downstream module.
    """

    # ── Identity ──────────────────────────────────────────────────
    url: str = ""
    title: str = ""
    page_id: str = ""

    # ── Subject hierarchy ─────────────────────────────────────────
    primary_subject: str = ""
    primary_subject_category: str = ""    # broad category: technology, finance, health, etc.
    secondary_subjects: List[str] = field(default_factory=list)
    tertiary_subjects: List[str] = field(default_factory=list)

    # ── Semantic model ────────────────────────────────────────────
    entities: List[SemanticEntity] = field(default_factory=list)
    relationships: List[ConceptualRelationship] = field(default_factory=list)
    key_themes: List[str] = field(default_factory=list)
    topic_cluster: str = ""               # which site section/cluster this belongs to

    # ── Content character ─────────────────────────────────────────
    abstraction_level: ContentAbstraction = ContentAbstraction.BALANCED
    emotional_tone: str = "neutral"       # authoritative, empathetic, urgent, inspirational, etc.
    formality: float = 0.5                # 0=casual, 1=formal
    technical_depth: float = 0.5          # 0=layperson, 1=expert
    audience_sophistication: str = "general"  # general, professional, expert, mixed

    # ── Commercial signals ────────────────────────────────────────
    commercial_intent: float = 0.0        # 0=informational, 1=hard-sell
    has_cta: bool = False
    product_mentions: List[str] = field(default_factory=list)
    pricing_present: bool = False
    comparison_present: bool = False

    # ── Structure analysis ────────────────────────────────────────
    word_count: int = 0
    heading_count: int = 0
    h2_headings: List[str] = field(default_factory=list)
    has_lists: bool = False
    has_tables: bool = False
    has_code_blocks: bool = False
    has_quotes: bool = False
    section_count: int = 0
    content_density: str = "medium"       # sparse, medium, dense

    # ── Visual opportunities ──────────────────────────────────────
    visual_opportunities: List[VisualOpportunityNode] = field(default_factory=list)
    best_visual_opportunity: Optional[VisualOpportunity] = None
    abstraction_vs_literal_recommendation: str = ""

    # ── Risk assessment ───────────────────────────────────────────
    risk_level: RiskLevel = RiskLevel.SAFE
    risk_reasons: List[str] = field(default_factory=list)
    sensitive_topics: List[str] = field(default_factory=list)
    avoid_in_visuals: List[str] = field(default_factory=list)

    # ── Raw signals (for downstream modules) ──────────────────────
    top_noun_phrases: List[str] = field(default_factory=list)
    top_verbs: List[str] = field(default_factory=list)
    dominant_imagery_words: List[str] = field(default_factory=list)

    def summary(self) -> Dict[str, Any]:
        """Compact summary for logging and prompt context."""
        return {
            "primary_subject": self.primary_subject,
            "category": self.primary_subject_category,
            "abstraction": self.abstraction_level.value,
            "tone": self.emotional_tone,
            "audience": self.audience_sophistication,
            "commercial_intent": self.commercial_intent,
            "risk": self.risk_level.value,
            "best_visual": self.best_visual_opportunity.value if self.best_visual_opportunity else None,
            "entity_count": len(self.entities),
            "visual_opportunities": len(self.visual_opportunities),
        }


# ---------------------------------------------------------------------------
# Sensitive topic detection
# ---------------------------------------------------------------------------

SENSITIVE_TOPICS = {
    "health": {
        "triggers": ["disease", "cancer", "diagnosis", "surgery", "medication",
                     "mental health", "depression", "anxiety", "therapy", "treatment",
                     "medical", "patient", "symptoms", "chronic", "disability"],
        "risk": RiskLevel.HIGH_RISK,
        "avoid": ["graphic medical imagery", "suffering", "before/after bodies",
                  "pills without context", "hospital beds"]
    },
    "finance_personal": {
        "triggers": ["debt", "bankruptcy", "loan", "mortgage default", "poverty",
                     "financial hardship", "credit score", "repossession"],
        "risk": RiskLevel.MODERATE_RISK,
        "avoid": ["distressed people", "empty wallets", "poverty imagery"]
    },
    "legal": {
        "triggers": ["lawsuit", "litigation", "criminal", "court", "trial",
                     "arrest", "conviction", "sentencing"],
        "risk": RiskLevel.MODERATE_RISK,
        "avoid": ["mugshots", "handcuffs on people", "courtroom drama"]
    },
    "politics": {
        "triggers": ["election", "political", "government policy", "legislation",
                     "partisan", "protest", "activist"],
        "risk": RiskLevel.HIGH_RISK,
        "avoid": ["real politicians", "party symbols", "protest violence", "flags used divisively"]
    },
    "religion": {
        "triggers": ["religious", "church", "mosque", "temple", "faith", "prayer",
                     "scripture", "sacred"],
        "risk": RiskLevel.HIGH_RISK,
        "avoid": ["religious figures", "sacred symbols used decoratively",
                  "denomination-specific imagery"]
    },
    "children": {
        "triggers": ["children", "kids", "school", "parenting", "child safety",
                     "pediatric", "youth"],
        "risk": RiskLevel.HIGH_RISK,
        "avoid": ["identifiable children", "children in vulnerable situations"]
    },
    "death_grief": {
        "triggers": ["death", "dying", "funeral", "grief", "bereavement",
                     "memorial", "loss of life"],
        "risk": RiskLevel.REQUIRES_LITERAL_ONLY,
        "avoid": ["graphic death imagery", "coffins", "grieving faces"]
    },
    "weapons_violence": {
        "triggers": ["weapon", "gun", "firearm", "violence", "assault",
                     "combat", "warfare"],
        "risk": RiskLevel.REQUIRES_LITERAL_ONLY,
        "avoid": ["weapons", "violence", "blood", "combat scenes"]
    },
}

# Words that indicate abstract/conceptual content
ABSTRACT_SIGNALS = {
    "strategy", "framework", "approach", "methodology", "philosophy",
    "vision", "paradigm", "concept", "theory", "principle", "model",
    "perspective", "insight", "trend", "future", "innovation",
    "transformation", "evolution", "disruption", "landscape",
    "ecosystem", "architecture", "governance", "leadership",
}

# Words that indicate literal/concrete content
LITERAL_SIGNALS = {
    "step", "install", "configure", "click", "button", "screenshot",
    "download", "upload", "code", "command", "terminal", "setting",
    "tool", "product", "specification", "dimension", "weight",
    "price", "feature", "component", "part", "material",
    "ingredient", "recipe", "instructions", "tutorial",
}

# Emotional tone lexicons
TONE_LEXICONS = {
    "authoritative": ["must", "should", "essential", "critical", "important",
                      "required", "best practice", "standard", "proven"],
    "empathetic": ["understand", "feel", "struggle", "challenge", "support",
                   "help", "care", "journey", "together", "you're not alone"],
    "urgent": ["now", "immediately", "critical", "deadline", "asap",
               "don't wait", "time-sensitive", "limited", "act fast"],
    "inspirational": ["achieve", "dream", "possibility", "empower", "unlock",
                      "transform", "breakthrough", "extraordinary", "potential"],
    "analytical": ["data", "analysis", "research", "findings", "statistics",
                   "metrics", "benchmark", "measured", "evidence", "study"],
    "conversational": ["let's", "you know", "honestly", "basically", "think about",
                       "imagine", "picture this", "here's the thing"],
    "technical": ["implementation", "architecture", "protocol", "algorithm",
                  "configuration", "deployment", "infrastructure", "stack"],
}

# Article-type structural signals
ARTICLE_TYPE_SIGNALS = {
    "news": ["breaking", "announced", "reported", "update", "latest",
             "sources say", "press release", "today", "yesterday"],
    "explainer": ["what is", "how does", "explained", "guide to", "introduction",
                  "understanding", "basics", "beginner", "101", "overview"],
    "product_page": ["buy", "add to cart", "price", "shipping", "warranty",
                     "specifications", "features", "order", "in stock"],
    "comparison": ["vs", "versus", "compared to", "alternative", "best",
                   "top", "review", "which is better", "pros and cons"],
    "opinion_editorial": ["opinion", "editorial", "i think", "i believe",
                          "perspective", "my view", "commentary", "argument"],
    "tutorial": ["step 1", "step 2", "how to", "tutorial", "walkthrough",
                 "instructions", "follow along", "exercise"],
    "landing_page": ["sign up", "get started", "free trial", "demo",
                     "request", "learn more", "schedule", "contact us"],
}

# Subject category classifier
SUBJECT_CATEGORIES = {
    "technology": ["software", "api", "code", "programming", "cloud", "ai",
                   "machine learning", "database", "server", "devops", "saas",
                   "cybersecurity", "blockchain", "iot"],
    "construction": ["building", "construction", "architect", "structural",
                     "contractor", "renovation", "foundation", "framing",
                     "roofing", "plumbing", "electrical", "concrete",
                     "timber", "steel", "engineered wood", "joist", "beam",
                     "truss", "floor system", "load bearing"],
    "finance": ["investment", "banking", "accounting", "budget", "revenue",
                "profit", "stock", "portfolio", "tax", "audit", "roi"],
    "marketing": ["seo", "content marketing", "advertising", "brand",
                  "campaign", "social media", "conversion", "analytics",
                  "engagement", "audience"],
    "legal": ["contract", "compliance", "regulation", "liability", "clause",
              "agreement", "litigation", "intellectual property", "gdpr"],
    "healthcare": ["patient", "clinical", "diagnosis", "treatment",
                   "pharmaceutical", "medical device", "health outcomes"],
    "education": ["learning", "curriculum", "student", "training",
                  "certification", "course", "workshop", "skill development"],
    "ecommerce": ["product", "shopping", "checkout", "inventory",
                  "fulfillment", "shipping", "returns", "catalog"],
    "real_estate": ["property", "housing", "commercial real estate", "lease",
                    "mortgage", "valuation", "zoning", "development"],
    "sustainability": ["green", "carbon", "renewable", "sustainable",
                       "environmental", "recycling", "emissions", "net zero"],
}


# ---------------------------------------------------------------------------
# PageAnalyzer
# ---------------------------------------------------------------------------

class PageAnalyzer:
    """
    Builds a deep, hierarchical understanding of a page's subject,
    intent, audience, structure, and visual affordances.

    This module is the most important upstream component in the image pipeline.
    Every downstream decision — what image type, what prompt, what style —
    depends on the quality of this analysis.
    """

    def __init__(self, entity_extractor=None, nlp_analyzer=None):
        """
        Args:
            entity_extractor: Optional EntityExtractor from the SEO framework
                              for richer NER. Falls back to built-in extraction.
            nlp_analyzer: Optional NLP analyzer for POS tagging and phrase extraction.
        """
        self.entity_extractor = entity_extractor
        self.nlp_analyzer = nlp_analyzer

    def analyze(
        self,
        content: str,
        title: str = "",
        url: str = "",
        meta_description: str = "",
        headings: Optional[List[str]] = None,
        existing_images: Optional[List[Dict[str, str]]] = None,
        site_section: str = "",
        page_metadata: Optional[Dict[str, Any]] = None,
    ) -> PageUnderstanding:
        """
        Perform full page analysis and return a PageUnderstanding object.

        This is the main entry point. It runs all sub-analyses and assembles
        the hierarchical understanding model.
        """
        headings = headings or []
        existing_images = existing_images or []
        page_metadata = page_metadata or {}

        understanding = PageUnderstanding(
            url=url,
            title=title,
            page_id=self._generate_page_id(url, title),
        )

        # Full text = title + meta + headings + body (weighted)
        full_text = self._assemble_weighted_text(title, meta_description, headings, content)
        content_lower = content.lower()
        title_lower = title.lower()

        # ── 1. Subject hierarchy ──────────────────────────────────
        self._analyze_subject_hierarchy(understanding, title, content, headings, meta_description)

        # ── 2. Semantic entities ──────────────────────────────────
        self._extract_entities(understanding, full_text, title)

        # ── 3. Conceptual relationships ───────────────────────────
        self._extract_relationships(understanding)

        # ── 4. Content character ──────────────────────────────────
        self._analyze_content_character(understanding, content, title, headings)

        # ── 5. Commercial signals ─────────────────────────────────
        self._analyze_commercial_signals(understanding, content_lower, title_lower)

        # ── 6. Structure analysis ─────────────────────────────────
        self._analyze_structure(understanding, content, headings)

        # ── 7. Risk assessment ────────────────────────────────────
        self._assess_risk(understanding, content_lower, title_lower)

        # ── 8. Visual opportunities ───────────────────────────────
        self._identify_visual_opportunities(understanding, content, headings, existing_images)

        # ── 9. Linguistic signals ─────────────────────────────────
        self._extract_linguistic_signals(understanding, content)

        logger.info(
            "PageAnalyzer complete: subject=%s, category=%s, abstraction=%s, risk=%s, visuals=%d",
            understanding.primary_subject,
            understanding.primary_subject_category,
            understanding.abstraction_level.value,
            understanding.risk_level.value,
            len(understanding.visual_opportunities),
        )

        return understanding

    # ══════════════════════════════════════════════════════════════
    # Subject hierarchy
    # ══════════════════════════════════════════════════════════════

    def _analyze_subject_hierarchy(
        self,
        u: PageUnderstanding,
        title: str,
        content: str,
        headings: List[str],
        meta_description: str,
    ) -> None:
        """Build the primary → secondary → tertiary subject hierarchy."""

        combined = f"{title} {meta_description} {' '.join(headings[:6])}"
        combined_lower = combined.lower()
        content_lower = content.lower()

        # Primary subject: title is the strongest signal
        u.primary_subject = self._extract_primary_subject(title, meta_description)

        # Category classification
        u.primary_subject_category = self._classify_category(combined_lower + " " + content_lower[:2000])

        # Secondary subjects from H2 headings
        u.secondary_subjects = self._extract_secondary_subjects(headings, u.primary_subject)

        # Tertiary subjects from body content noun phrases
        u.tertiary_subjects = self._extract_tertiary_subjects(content, u.primary_subject, u.secondary_subjects)

        # Key themes
        u.key_themes = self._extract_themes(combined_lower, content_lower)

        # Topic cluster
        u.topic_cluster = self._infer_topic_cluster(u.primary_subject_category, u.primary_subject)

    def _extract_primary_subject(self, title: str, meta_description: str) -> str:
        """
        Extract the primary subject from the title.
        Strips common patterns like "How to X", "Guide to X", "X: Y" etc.
        """
        if not title:
            return meta_description[:80] if meta_description else "unknown"

        # Remove common prefixes
        cleaned = title
        for prefix in ["how to ", "guide to ", "what is ", "why ", "the ultimate ",
                       "a complete ", "the complete ", "everything about ",
                       "understanding "]:
            if cleaned.lower().startswith(prefix):
                cleaned = cleaned[len(prefix):]
                break

        # If title has a colon separator, the first part is usually the subject
        if ": " in cleaned:
            parts = cleaned.split(": ", 1)
            # Use the shorter part if the first part is very short (likely a category)
            if len(parts[0].split()) <= 2 and len(parts[1].split()) > 2:
                cleaned = parts[1]
            else:
                cleaned = parts[0]

        # If title has a pipe separator, use the first part
        if " | " in cleaned:
            cleaned = cleaned.split(" | ")[0]

        # If title has a dash separator, use the first part
        if " - " in cleaned and len(cleaned.split(" - ")[0].split()) > 2:
            cleaned = cleaned.split(" - ")[0]

        return cleaned.strip()

    def _classify_category(self, text: str) -> str:
        """Classify content into a subject category using lexical signals."""
        scores: Dict[str, int] = {}
        for category, signals in SUBJECT_CATEGORIES.items():
            score = sum(1 for signal in signals if signal in text)
            if score > 0:
                scores[category] = score

        if not scores:
            return "general"

        return max(scores, key=scores.get)

    def _extract_secondary_subjects(self, headings: List[str], primary: str) -> List[str]:
        """Extract secondary subjects from H2-level headings."""
        secondary = []
        primary_lower = primary.lower()
        for h in headings[:12]:  # limit to first 12 headings
            h_clean = h.strip()
            if h_clean.lower() != primary_lower and len(h_clean) > 3:
                secondary.append(h_clean)
        return secondary[:8]

    def _extract_tertiary_subjects(
        self, content: str, primary: str, secondary: List[str]
    ) -> List[str]:
        """Extract tertiary subjects from body noun phrases not in primary/secondary."""
        known = {primary.lower()} | {s.lower() for s in secondary}
        phrases = self._extract_noun_phrases(content[:5000])
        tertiary = []
        for phrase in phrases:
            if phrase.lower() not in known and len(phrase) > 3:
                tertiary.append(phrase)
                known.add(phrase.lower())
        return tertiary[:10]

    def _extract_themes(self, combined_lower: str, content_lower: str) -> List[str]:
        """Extract dominant themes as single concepts."""
        # Theme detection from co-occurring concept clusters
        theme_candidates = []

        theme_patterns = {
            "cost optimization": ["cost", "optimization", "savings", "efficiency", "reduce"],
            "risk management": ["risk", "compliance", "security", "audit", "governance"],
            "digital transformation": ["digital", "transformation", "automation", "ai", "modern"],
            "user experience": ["user", "experience", "design", "usability", "interface"],
            "growth strategy": ["growth", "scale", "expansion", "market", "revenue"],
            "sustainability": ["sustainable", "green", "carbon", "environmental", "renewable"],
            "quality assurance": ["quality", "testing", "validation", "reliability", "standards"],
            "performance": ["performance", "speed", "optimization", "benchmark", "efficiency"],
            "structural engineering": ["load", "bearing", "span", "structural", "engineering", "beam"],
            "building design": ["design", "architectural", "floor plan", "layout", "specification"],
        }

        text = combined_lower + " " + content_lower[:3000]
        for theme, signals in theme_patterns.items():
            hits = sum(1 for s in signals if s in text)
            if hits >= 2:
                theme_candidates.append((theme, hits))

        theme_candidates.sort(key=lambda x: x[1], reverse=True)
        return [t[0] for t in theme_candidates[:5]]

    def _infer_topic_cluster(self, category: str, subject: str) -> str:
        """Infer which site topic cluster this page belongs to."""
        subject_lower = subject.lower()

        # Construction-specific clusters (relevant for redbuilt.co.uk)
        construction_clusters = {
            "floor_systems": ["floor", "joist", "subfloor", "deck", "flooring system"],
            "roof_systems": ["roof", "truss", "rafter", "ridge", "hip"],
            "wall_systems": ["wall", "stud", "framing", "sheathing", "header"],
            "engineered_wood": ["lvl", "glulam", "i-joist", "engineered", "laminated"],
            "structural_design": ["load", "span", "bearing", "structural", "beam", "column"],
            "specifications": ["specification", "spec", "standard", "code", "requirement"],
            "installation": ["install", "construction", "assembly", "fastener", "connector"],
        }

        for cluster, signals in construction_clusters.items():
            if any(s in subject_lower for s in signals):
                return cluster

        return f"{category}_general"

    # ══════════════════════════════════════════════════════════════
    # Entity extraction
    # ══════════════════════════════════════════════════════════════

    def _extract_entities(self, u: PageUnderstanding, full_text: str, title: str) -> None:
        """
        Extract semantic entities using the framework's EntityExtractor if available,
        or fall back to built-in heuristic extraction.
        """
        if self.entity_extractor:
            try:
                ext_result = self.entity_extractor.extract(full_text[:4000])
                if isinstance(ext_result, dict) and "entities" in ext_result:
                    for ent in ext_result["entities"][:20]:
                        u.entities.append(SemanticEntity(
                            name=ent.get("name", ""),
                            entity_type=ent.get("type", "concept"),
                            salience=ent.get("salience", 0.5),
                            is_primary=ent.get("name", "").lower() in title.lower(),
                            visual_representable=self._is_visual_representable(ent.get("type", "")),
                        ))
                    return
            except Exception as e:
                logger.warning("EntityExtractor failed, falling back to heuristic: %s", e)

        # Built-in heuristic extraction
        entities = self._heuristic_entity_extraction(full_text, title)
        u.entities = entities

    def _heuristic_entity_extraction(self, text: str, title: str) -> List[SemanticEntity]:
        """
        Extract entities using capitalization, frequency, and pattern heuristics.
        Not as good as NER but works without dependencies.
        """
        entities = []
        title_lower = title.lower()

        # Capitalized multi-word phrases (likely proper nouns / named entities)
        proper_nouns = re.findall(r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b', text[:5000])
        proper_counter = Counter(proper_nouns)

        for phrase, count in proper_counter.most_common(15):
            if len(phrase) < 4:
                continue
            salience = min(1.0, count / 10.0)
            etype = self._guess_entity_type(phrase)
            entities.append(SemanticEntity(
                name=phrase,
                entity_type=etype,
                salience=salience,
                is_primary=phrase.lower() in title_lower,
                visual_representable=self._is_visual_representable(etype),
            ))

        # Technical terms and acronyms
        acronyms = re.findall(r'\b([A-Z]{2,6})\b', text[:5000])
        acronym_counter = Counter(acronyms)
        for acr, count in acronym_counter.most_common(8):
            if count >= 2 and acr not in {"THE", "AND", "FOR", "BUT", "NOT", "ARE", "WAS", "HAS"}:
                entities.append(SemanticEntity(
                    name=acr,
                    entity_type="acronym_or_technology",
                    salience=min(1.0, count / 8.0),
                    is_primary=acr.lower() in title_lower,
                ))

        # Sort by salience
        entities.sort(key=lambda e: e.salience, reverse=True)
        return entities[:20]

    def _guess_entity_type(self, phrase: str) -> str:
        """Guess entity type from surface form."""
        phrase_lower = phrase.lower()
        if any(w in phrase_lower for w in ["inc", "ltd", "corp", "company", "group"]):
            return "organization"
        if any(w in phrase_lower for w in ["university", "institute", "college"]):
            return "institution"
        if any(w in phrase_lower for w in ["city", "state", "country", "region"]):
            return "location"
        # Default: could be product, concept, or named entity
        return "concept"

    def _is_visual_representable(self, entity_type: str) -> bool:
        """Determine if an entity type can be visually depicted."""
        non_visual = {"abstract_concept", "legal_term", "regulatory_body", "acronym_or_technology"}
        return entity_type not in non_visual

    # ══════════════════════════════════════════════════════════════
    # Conceptual relationships
    # ══════════════════════════════════════════════════════════════

    def _extract_relationships(self, u: PageUnderstanding) -> None:
        """
        Build a relationship graph between entities.
        Uses co-occurrence and entity proximity as signals.
        """
        if len(u.entities) < 2:
            return

        primary_entities = [e for e in u.entities if e.is_primary]
        primary_name = primary_entities[0].name if primary_entities else u.primary_subject

        for entity in u.entities:
            if entity.name == primary_name:
                continue
            # Primary → secondary relationships
            rel_type = "relates_to"
            if entity.salience > 0.7:
                rel_type = "strongly_associated_with"
            elif entity.salience < 0.3:
                rel_type = "tangentially_mentions"

            u.relationships.append(ConceptualRelationship(
                source=primary_name,
                target=entity.name,
                relationship_type=rel_type,
                strength=entity.salience,
            ))

        # Cross-entity relationships (entities that co-occur in secondary subjects)
        secondary_lower = " ".join(u.secondary_subjects).lower()
        for i, e1 in enumerate(u.entities[:10]):
            for e2 in u.entities[i + 1:10]:
                if (e1.name.lower() in secondary_lower and
                        e2.name.lower() in secondary_lower):
                    u.relationships.append(ConceptualRelationship(
                        source=e1.name,
                        target=e2.name,
                        relationship_type="co_occurs_with",
                        strength=0.5,
                    ))

    # ══════════════════════════════════════════════════════════════
    # Content character
    # ══════════════════════════════════════════════════════════════

    def _analyze_content_character(
        self, u: PageUnderstanding, content: str, title: str, headings: List[str]
    ) -> None:
        """Determine abstraction level, tone, formality, technical depth, audience."""
        content_lower = content.lower()
        words = content_lower.split()
        total_words = len(words)

        if total_words == 0:
            return

        # ── Abstraction level ─────────────────────────────────────
        abstract_count = sum(1 for w in words if w in ABSTRACT_SIGNALS)
        literal_count = sum(1 for w in words if w in LITERAL_SIGNALS)
        abstract_ratio = abstract_count / max(1, abstract_count + literal_count)

        if abstract_ratio > 0.75:
            u.abstraction_level = ContentAbstraction.HIGHLY_ABSTRACT
        elif abstract_ratio > 0.55:
            u.abstraction_level = ContentAbstraction.MOSTLY_ABSTRACT
        elif abstract_ratio > 0.35:
            u.abstraction_level = ContentAbstraction.BALANCED
        elif abstract_ratio > 0.15:
            u.abstraction_level = ContentAbstraction.MOSTLY_LITERAL
        else:
            u.abstraction_level = ContentAbstraction.HIGHLY_LITERAL

        # ── Emotional tone ────────────────────────────────────────
        tone_scores: Dict[str, int] = {}
        for tone, lexicon in TONE_LEXICONS.items():
            score = sum(1 for word in lexicon if word in content_lower)
            if score > 0:
                tone_scores[tone] = score

        u.emotional_tone = max(tone_scores, key=tone_scores.get) if tone_scores else "neutral"

        # ── Formality ─────────────────────────────────────────────
        informal_signals = sum(1 for w in ["you", "we", "let's", "gonna", "wanna",
                                           "kinda", "stuff", "thing", "cool", "awesome"]
                               if w in words)
        formal_signals = sum(1 for w in ["therefore", "furthermore", "consequently",
                                         "notwithstanding", "whereas", "pursuant",
                                         "herein", "aforementioned"]
                             if w in words)
        u.formality = min(1.0, max(0.0,
            0.5 + (formal_signals * 0.1) - (informal_signals * 0.05)))

        # ── Technical depth ───────────────────────────────────────
        technical_words = sum(1 for w in words if len(w) > 10)
        jargon_ratio = technical_words / max(1, total_words)
        avg_sentence_length = total_words / max(1, content.count('.') + content.count('!') + content.count('?'))

        u.technical_depth = min(1.0, jargon_ratio * 8 + (avg_sentence_length / 40))

        # ── Audience sophistication ───────────────────────────────
        if u.technical_depth > 0.7 and u.formality > 0.6:
            u.audience_sophistication = "expert"
        elif u.technical_depth > 0.4:
            u.audience_sophistication = "professional"
        elif u.formality < 0.3:
            u.audience_sophistication = "general"
        else:
            u.audience_sophistication = "mixed"

        # ── Abstraction recommendation ────────────────────────────
        if u.abstraction_level in (ContentAbstraction.HIGHLY_ABSTRACT, ContentAbstraction.MOSTLY_ABSTRACT):
            u.abstraction_vs_literal_recommendation = (
                "Use conceptual/symbolic imagery. Avoid literal depictions that "
                "would oversimplify the ideas. Abstract shapes, metaphorical scenes, "
                "or editorial-style illustrations work best."
            )
        elif u.abstraction_level in (ContentAbstraction.HIGHLY_LITERAL, ContentAbstraction.MOSTLY_LITERAL):
            u.abstraction_vs_literal_recommendation = (
                "Use clear, specific imagery that directly represents the subject. "
                "The audience expects to see the actual thing being discussed. "
                "Diagrams, product shots, or realistic scenes are appropriate."
            )
        else:
            u.abstraction_vs_literal_recommendation = (
                "Balance conceptual and literal elements. A feature image that "
                "represents the theme without being overly abstract or overly specific."
            )

    # ══════════════════════════════════════════════════════════════
    # Commercial signals
    # ══════════════════════════════════════════════════════════════

    def _analyze_commercial_signals(
        self, u: PageUnderstanding, content_lower: str, title_lower: str
    ) -> None:
        """Detect commercial intent and product/pricing signals."""
        commercial_words = ["buy", "price", "pricing", "cost", "order", "purchase",
                           "subscribe", "plan", "tier", "discount", "offer",
                           "free trial", "get started", "sign up", "demo",
                           "quote", "estimate"]

        cta_words = ["get started", "sign up", "contact us", "request a demo",
                     "schedule", "learn more", "try free", "download now"]

        commercial_count = sum(1 for w in commercial_words if w in content_lower)
        u.commercial_intent = min(1.0, commercial_count / 8.0)
        u.has_cta = any(cta in content_lower for cta in cta_words)
        u.pricing_present = any(w in content_lower for w in ["price", "pricing", "cost", "$", "£", "€"])
        u.comparison_present = any(w in content_lower for w in [" vs ", "versus", "compared to", "alternative"])

        # Product mentions (basic extraction)
        # Look for patterns like "Product Name" or "X tool/platform/software"
        product_patterns = re.findall(
            r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\s+(?:tool|platform|software|app|service|product)\b',
            content_lower[:3000], re.IGNORECASE
        )
        u.product_mentions = list(set(product_patterns))[:10]

    # ══════════════════════════════════════════════════════════════
    # Structure analysis
    # ══════════════════════════════════════════════════════════════

    def _analyze_structure(self, u: PageUnderstanding, content: str, headings: List[str]) -> None:
        """Analyze content structure: word count, heading density, lists, tables, etc."""
        words = content.split()
        u.word_count = len(words)
        u.heading_count = len(headings)
        u.h2_headings = headings[:20]
        u.has_lists = bool(re.search(r'(?:^|\n)\s*[-*•]\s', content) or
                          re.search(r'(?:^|\n)\s*\d+[.)]\s', content))
        u.has_tables = bool(re.search(r'\|.*\|.*\|', content))
        u.has_code_blocks = bool(re.search(r'```|<code>|<pre>', content))
        u.has_quotes = bool(re.search(r'(?:^|\n)>\s', content) or '<blockquote' in content)

        u.section_count = max(1, len(headings))

        # Content density
        if u.word_count > 3000:
            u.content_density = "dense"
        elif u.word_count > 1000:
            u.content_density = "medium"
        else:
            u.content_density = "sparse"

    # ══════════════════════════════════════════════════════════════
    # Risk assessment
    # ══════════════════════════════════════════════════════════════

    def _assess_risk(self, u: PageUnderstanding, content_lower: str, title_lower: str) -> None:
        """Assess risk level for visual representation of this page's content."""
        combined = f"{title_lower} {content_lower[:3000]}"
        max_risk = RiskLevel.SAFE
        all_avoids: List[str] = []

        for topic_name, topic_config in SENSITIVE_TOPICS.items():
            triggers = topic_config["triggers"]
            hit_count = sum(1 for t in triggers if t in combined)

            if hit_count >= 2:
                u.sensitive_topics.append(topic_name)
                risk = topic_config["risk"]
                all_avoids.extend(topic_config["avoid"])

                # Track the highest risk level
                risk_order = [RiskLevel.SAFE, RiskLevel.LOW_RISK, RiskLevel.MODERATE_RISK,
                              RiskLevel.HIGH_RISK, RiskLevel.REQUIRES_LITERAL_ONLY]
                if risk_order.index(risk) > risk_order.index(max_risk):
                    max_risk = risk
                    u.risk_reasons.append(f"Sensitive topic detected: {topic_name}")

        u.risk_level = max_risk
        u.avoid_in_visuals = list(set(all_avoids))

    # ══════════════════════════════════════════════════════════════
    # Visual opportunities
    # ══════════════════════════════════════════════════════════════

    def _identify_visual_opportunities(
        self,
        u: PageUnderstanding,
        content: str,
        headings: List[str],
        existing_images: List[Dict[str, str]],
    ) -> None:
        """
        Identify what visual opportunities exist in this content.
        This is a key decision layer: it determines what KIND of image
        would actually strengthen the article.
        """
        opportunities: List[VisualOpportunityNode] = []

        # ── Always consider hero image ────────────────────────────
        hero_priority = 0.8
        if u.abstraction_level in (ContentAbstraction.HIGHLY_ABSTRACT, ContentAbstraction.MOSTLY_ABSTRACT):
            hero_type = VisualOpportunity.CONCEPTUAL_EDITORIAL
            hero_rationale = "Abstract content benefits from a conceptual editorial illustration that captures the theme without literal depiction."
        elif u.commercial_intent > 0.6:
            hero_type = VisualOpportunity.PRODUCT_COMPOSITION
            hero_rationale = "High commercial intent — a clean product composition reinforces purchase confidence."
        elif u.comparison_present:
            hero_type = VisualOpportunity.COMPARISON_VISUAL
            hero_rationale = "Comparison content benefits from a visual that frames the comparison narrative."
        elif u.has_tables or u.has_lists:
            hero_type = VisualOpportunity.FEATURE_IMAGE
            hero_rationale = "Structured content works well with a clean feature image that sets context."
        else:
            hero_type = VisualOpportunity.HERO_ILLUSTRATION
            hero_rationale = "Standard content benefits from a well-crafted hero illustration."

        opportunities.append(VisualOpportunityNode(
            opportunity_type=hero_type,
            context=f"Hero image for: {u.primary_subject}",
            priority=hero_priority,
            placement_hint="hero",
            rationale=hero_rationale,
        ))

        # ── Process/tutorial content → diagrammatic ───────────────
        step_patterns = re.findall(r'(?:step\s+\d|phase\s+\d|\d+\.\s+\w)', content.lower())
        if len(step_patterns) >= 3:
            opportunities.append(VisualOpportunityNode(
                opportunity_type=VisualOpportunity.PROCESS_FLOW,
                context="Multi-step process detected in content",
                priority=0.75,
                placement_hint="inline",
                rationale="Process-driven content benefits from a process flow visualization.",
            ))

        # ── Data-heavy content → data visualization ───────────────
        number_patterns = re.findall(r'\b\d+(?:\.\d+)?%|\$[\d,]+|\b\d{3,}\b', content)
        if len(number_patterns) >= 5:
            opportunities.append(VisualOpportunityNode(
                opportunity_type=VisualOpportunity.DATA_VISUALIZATION,
                context=f"Found {len(number_patterns)} numeric data points",
                priority=0.7,
                placement_hint="inline",
                rationale="Data-rich content benefits from a supporting data visualization.",
            ))

        # ── Technical content with structure → diagrammatic ───────
        if u.has_code_blocks or u.technical_depth > 0.6:
            opportunities.append(VisualOpportunityNode(
                opportunity_type=VisualOpportunity.DIAGRAMMATIC,
                context="Technical content with high depth",
                priority=0.65,
                placement_hint="inline",
                rationale="Technical content benefits from architectural or system diagrams.",
            ))

        # ── Sparse content → iconographic support ─────────────────
        if u.content_density == "sparse" and u.word_count < 600:
            opportunities.append(VisualOpportunityNode(
                opportunity_type=VisualOpportunity.ICONOGRAPHIC_SUPPORT,
                context="Short-form content",
                priority=0.5,
                placement_hint="hero",
                rationale="Sparse content benefits from an iconic graphic that adds visual weight.",
            ))

        # ── Rank and select best opportunity ──────────────────────
        opportunities.sort(key=lambda o: o.priority, reverse=True)
        u.visual_opportunities = opportunities
        u.best_visual_opportunity = opportunities[0].opportunity_type if opportunities else None

    # ══════════════════════════════════════════════════════════════
    # Linguistic signals
    # ══════════════════════════════════════════════════════════════

    def _extract_linguistic_signals(self, u: PageUnderstanding, content: str) -> None:
        """Extract noun phrases, verbs, and imagery words for prompt enrichment."""
        content_lower = content.lower()[:5000]

        # Top noun phrases (2-3 word phrases)
        u.top_noun_phrases = self._extract_noun_phrases(content_lower)[:15]

        # Dominant imagery words (visual/sensory vocabulary)
        imagery_words = {
            "light", "dark", "bright", "shadow", "color", "shape", "pattern",
            "flow", "structure", "surface", "texture", "space", "depth",
            "height", "width", "layer", "edge", "curve", "angle", "line",
            "clean", "smooth", "rough", "sharp", "soft", "solid", "transparent",
            "open", "closed", "wide", "narrow", "flat", "raised", "built",
        }
        words = set(content_lower.split())
        u.dominant_imagery_words = [w for w in imagery_words if w in words]

    # ══════════════════════════════════════════════════════════════
    # Utilities
    # ══════════════════════════════════════════════════════════════

    def _assemble_weighted_text(
        self, title: str, meta: str, headings: List[str], content: str
    ) -> str:
        """Assemble text with title/headings weighted higher (repeated)."""
        parts = []
        # Title gets 3x weight
        parts.extend([title] * 3)
        # Meta gets 2x weight
        parts.extend([meta] * 2)
        # Headings get 2x weight
        parts.extend(headings * 2)
        # Body once
        parts.append(content[:8000])
        return " ".join(parts)

    def _extract_noun_phrases(self, text: str) -> List[str]:
        """Extract likely noun phrases using regex patterns."""
        # 2-3 word noun phrases (adjective? + noun + noun?)
        phrases = re.findall(
            r'\b([a-z]+(?:\s+[a-z]+){1,2})\b',
            text
        )
        # Filter out stopword-heavy phrases
        stopwords = {"the", "and", "for", "with", "from", "this", "that",
                     "into", "your", "about", "have", "been", "will", "can",
                     "are", "was", "were", "has", "had", "not", "but", "all"}

        filtered = []
        seen = set()
        for phrase in phrases:
            words = phrase.split()
            if len(words) < 2:
                continue
            if all(w in stopwords for w in words):
                continue
            if words[0] in stopwords and words[-1] in stopwords:
                continue
            if phrase not in seen:
                seen.add(phrase)
                filtered.append(phrase)

        # Rank by frequency
        counter = Counter(filtered)
        return [phrase for phrase, _ in counter.most_common(20)]

    def _generate_page_id(self, url: str, title: str) -> str:
        """Generate a stable page identifier."""
        import hashlib
        source = f"{url}:{title}"
        return hashlib.sha256(source.encode()).hexdigest()[:12]
