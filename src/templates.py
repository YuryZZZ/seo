from typing import List, Dict, TypedDict, Tuple, Optional

class ContentTemplate(TypedDict):
    """Template structure for SEO/GEO framework content generation."""
    name: str
    description: str
    schema_type: str
    target_word_count: Tuple[int, int]
    structure: List[str]
    required_elements: List[str]

ARTICLE_TEMPLATE: ContentTemplate = {
    "name": "Standard Article",
    "description": "A standard informational blog post covering a specific topic in depth.",
    "schema_type": "Article",
    "target_word_count": (1000, 2000),
    "structure": [
        "Introduction",
        "What is [Topic]?",
        "Why is [Topic] Important?",
        "Key Components / Features",
        "Best Practices",
        "Conclusion"
    ],
    "required_elements": [
        "bluf",  # Bottom Line Up Front
        "unordered_list",
        "internal_links",
        "snippet_bait_block"
    ]
}

LISTICLE_TEMPLATE: ContentTemplate = {
    "name": "Listicle",
    "description": "A numbered list highlighting top items, tips, or products.",
    "schema_type": "ItemList",
    "target_word_count": (1500, 2500),
    "structure": [
        "Introduction",
        "Top [X] [Topic] at a Glance",
        "1. [Item 1]",
        "2. [Item 2]",
        "3. [Item 3]",
        "How to Choose the Best [Topic]",
        "Conclusion"
    ],
    "required_elements": [
        "bluf",
        "ordered_list",
        "comparison_table",
        "snippet_bait_block"
    ]
}

HOWTO_TEMPLATE: ContentTemplate = {
    "name": "How-To Guide",
    "description": "A step-by-step guide explaining how to accomplish a specific task.",
    "schema_type": "HowTo",
    "target_word_count": (1200, 2500),
    "structure": [
        "Introduction",
        "Prerequisites / What You Need",
        "Step 1: [Action]",
        "Step 2: [Action]",
        "Step 3: [Action]",
        "Troubleshooting Common Issues",
        "Conclusion"
    ],
    "required_elements": [
        "bluf",
        "ordered_list",
        "step_by_step_instructions",
        "warning_or_tip_blocks",
        "snippet_bait_block"
    ]
}

REVIEW_TEMPLATE: ContentTemplate = {
    "name": "Product Review",
    "description": "An in-depth review of a single product, service, or software.",
    "schema_type": "Review",
    "target_word_count": (1500, 3000),
    "structure": [
        "Introduction & Verdict",
        "Key Features & Benefits",
        "Pros & Cons",
        "Performance Analysis / Hands-On Experience",
        "Pricing & Value",
        "Alternatives to Consider",
        "Final Conclusion"
    ],
    "required_elements": [
        "bluf",
        "pros_cons_list",
        "rating_block",
        "pricing_table"
    ]
}

COMPARISON_TEMPLATE: ContentTemplate = {
    "name": "Comparison Guide",
    "description": "A head-to-head comparison of two or more products or concepts.",
    "schema_type": "Article",
    "target_word_count": (1500, 3000),
    "structure": [
        "Introduction",
        "Quick Comparison Overview",
        "[Option A] Overview",
        "[Option B] Overview",
        "Head-to-Head: Feature Comparison",
        "Pricing Comparison",
        "Pros & Cons",
        "Which Should You Choose?"
    ],
    "required_elements": [
        "bluf",
        "comparison_table",
        "pros_cons_list",
        "winner_callout"
    ]
}

FAQ_TEMPLATE: ContentTemplate = {
    "name": "FAQ Page",
    "description": "A format dedicated to answering the most common questions about a topic.",
    "schema_type": "FAQPage",
    "target_word_count": (800, 1500),
    "structure": [
        "Introduction",
        "Core Question 1?",
        "Core Question 2?",
        "Core Question 3?",
        "Related Questions & Nuances",
        "Conclusion"
    ],
    "required_elements": [
        "faq_schema_blocks",
        "unordered_list",
        "direct_answers"
    ]
}

PILLAR_TEMPLATE: ContentTemplate = {
    "name": "Pillar Content Guide",
    "description": "A comprehensive, ultimate guide designed to be the definitive resource on a broad topic.",
    "schema_type": "Article",  # Often also uses CollectionPage or AboutPage elements
    "target_word_count": (3000, 5500),
    "structure": [
        "Introduction",
        "Chapter 1: The Basics of [Topic]",
        "Chapter 2: Core Concepts & Terminology",
        "Chapter 3: Advanced Strategies & Techniques",
        "Chapter 4: Case Studies & Examples",
        "Frequently Asked Questions",
        "Next Steps & Resources"
    ],
    "required_elements": [
        "bluf",
        "table_of_contents",
        "multiple_tables",
        "multiple_lists",
        "faq_section",
        "internal_links_to_clusters"
    ]
}

TEMPLATES: Dict[str, ContentTemplate] = {
    "article": ARTICLE_TEMPLATE,
    "listicle": LISTICLE_TEMPLATE,
    "howto": HOWTO_TEMPLATE,
    "review": REVIEW_TEMPLATE,
    "comparison": COMPARISON_TEMPLATE,
    "faq": FAQ_TEMPLATE,
    "pillar": PILLAR_TEMPLATE
}

def get_template(template_type: str) -> Optional[ContentTemplate]:
    """
    Retrieve a content template by its identifier.
    
    Args:
        template_type: The type of template (e.g., 'article', 'listicle', 'howto')
        
    Returns:
        The ContentTemplate dictionary or None if not found.
    """
    return TEMPLATES.get(template_type.lower())

def get_available_templates() -> List[str]:
    """Returns a list of all available template types."""
    return list(TEMPLATES.keys())
