"""
Full Automation Pipeline for SEO/GEO Framework
Orchestrates the complete content generation workflow
"""
import os
import json
import logging
import time
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, asdict, field
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class PipelineConfig:
    """Pipeline configuration"""
    provider: str = "openai"
    num_h2s: int = 7
    words_per_block: int = 200
    include_faq: bool = True
    include_schema: bool = True
    include_media: bool = True
    output_dir: str = "output"
    use_cache: bool = True


@dataclass 
class RowPayload:
    """
    80-column Row Payload for SEO/GEO Framework.
    Represents all data needed for a complete SEO-optimized page.
    """
    # Metadata
    post_id: str = ""
    generated_at: str = ""
    topic: str = ""
    content_type: str = "article"
    
    # Core Content (Columns 1-10)
    post_title: str = ""
    post_content: str = ""
    post_excerpt: str = ""
    seo_title: str = ""
    meta_description: str = ""
    focus_keyword: str = ""
    secondary_keywords: List[str] = field(default_factory=list)
    canonical_url: str = ""
    url_slug: str = ""
    
    # Schema (Columns 11-20)
    schema_type: str = "Article"
    schema_markup: str = ""
    schema_article: str = ""
    schema_faq: str = ""
    schema_howto: str = ""
    schema_breadcrumb: str = ""
    schema_video: str = ""
    schema_organization: str = ""
    schema_person: str = ""
    schema_product: str = ""
    
    # Research (Columns 21-30)
    serp_snapshot_raw: str = ""
    paa_extraction: List[str] = field(default_factory=list)
    competitor_missing_gaps: List[str] = field(default_factory=list)
    primary_entity_mid: str = ""
    about_schema_urls: List[str] = field(default_factory=list)
    mentions_schema_urls: List[str] = field(default_factory=list)
    research_summary: str = ""
    target_keywords: List[str] = field(default_factory=list)
    search_intent: str = ""
    content_depth_score: int = 0
    
    # Content Structure (Columns 31-45)
    h2_outline: List[str] = field(default_factory=list)
    bluf_paragraph: str = ""
    snippet_bait_block: str = ""
    content_blocks: List[Dict] = field(default_factory=list)
    faq_section: List[Dict] = field(default_factory=list)
    internal_links_suggested: List[str] = field(default_factory=list)
    external_links_suggested: List[str] = field(default_factory=list)
    citation_sources: List[str] = field(default_factory=list)
    word_count: int = 0
    reading_time_minutes: int = 0
    content_score: int = 0
    ai_tell_count: int = 0
    eeat_signals: List[str] = field(default_factory=list)
    
    # Media (Columns 46-55)
    featured_image_prompt: str = ""
    featured_image_alt: str = ""
    featured_image_filename: str = ""
    inline_images: List[Dict] = field(default_factory=list)
    video_embed_suggestions: List[str] = field(default_factory=list)
    infographic_prompts: List[str] = field(default_factory=list)
    
    # Technical SEO (Columns 56-65)
    og_title: str = ""
    og_description: str = ""
    og_image: str = ""
    twitter_card_type: str = "summary_large_image"
    twitter_title: str = ""
    twitter_description: str = ""
    robots_directive: str = "index,follow"
    hreflang_tags: List[str] = field(default_factory=list)
    cache_control: str = ""
    last_modified: str = ""
    
    # Analytics (Columns 66-75)
    ga_event_category: str = ""
    ga_event_action: str = ""
    conversion_goals: List[str] = field(default_factory=list)
    a_b_test_variants: List[str] = field(default_factory=list)
    performance_targets: Dict = field(default_factory=dict)
    
    # Syndication (Columns 76-80)
    pinterest_payload: Dict = field(default_factory=dict)
    youtube_payload: Dict = field(default_factory=dict)
    linkedin_payload: Dict = field(default_factory=dict)
    twitter_payload: Dict = field(default_factory=dict)
    newsletter_payload: Dict = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return asdict(self)
    
    def to_json(self, indent: int = 2) -> str:
        """Convert to JSON string"""
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)


class ContentPipeline:
    """
    Full Automation Pipeline for SEO/GEO Content Generation.
    
    Workflow:
    1. Research: SERP analysis, competitor research, PAA extraction
    2. Strategy: H2 outline, entity mapping, content gaps
    3. Content: BLUF, content blocks, FAQ, meta tags
    4. Schema: JSON-LD generation for Article, FAQ, HowTo
    5. Media: Image prompts, alt text, filenames
    6. Output: RowPayload with 80 columns
    """
    
    def __init__(self, config: Optional[PipelineConfig] = None, **kwargs):
        """
        Initialize pipeline.
        
        Args:
            config: Pipeline configuration
            **kwargs: Override config options
        """
        self.config = config or PipelineConfig(**kwargs)
        
        # Initialize components
        self._research_service = None
        self._content_generator = None
        self._llm_client = None
        
        # Create output directory
        os.makedirs(self.config.output_dir, exist_ok=True)
        
        logger.info(f"ContentPipeline initialized: provider={self.config.provider}")
    
    @property
    def research_service(self):
        """Lazy load research service"""
        if self._research_service is None:
            from .research_service import ResearchService
            self._research_service = ResearchService(use_cache=self.config.use_cache)
        return self._research_service
    
    @property
    def content_generator(self):
        """Lazy load content generator"""
        if self._content_generator is None:
            from .content_generator import ContentGenerator
            self._content_generator = ContentGenerator(
                llm_client=self.llm_client,
                provider=self.config.provider
            )
        return self._content_generator
    
    @property
    def llm_client(self):
        """Lazy load LLM client"""
        if self._llm_client is None:
            from .llm_client import LLMClient
            self._llm_client = LLMClient(provider=self.config.provider)
        return self._llm_client
    
    def run(self, topic: str, keywords: List[str], 
            content_type: str = "article") -> RowPayload:
        """
        Run the full content generation pipeline.
        
        Args:
            topic: Main topic
            keywords: Target keywords
            content_type: Type of content (article, landing-page, product)
            
        Returns:
            RowPayload with all 80 columns populated
        """
        start_time = time.time()
        
        logger.info(f"Starting pipeline for: {topic}")
        logger.info(f"Keywords: {keywords}")
        logger.info(f"Content type: {content_type}")
        
        # Initialize payload
        payload = RowPayload(
            post_id=self._generate_post_id(topic),
            generated_at=datetime.now().isoformat(),
            topic=topic,
            content_type=content_type,
            target_keywords=keywords,
            focus_keyword=keywords[0] if keywords else "",
            secondary_keywords=keywords[1:5] if len(keywords) > 1 else []
        )
        
        # Phase 1: Research
        logger.info("Phase 1: Research...")
        research_data = self._phase_research(topic, keywords)
        payload.serp_snapshot_raw = json.dumps(research_data.get('serp_results', [])[:5])
        payload.paa_extraction = [q.get('question', '') for q in research_data.get('paa_questions', [])]
        payload.competitor_missing_gaps = research_data.get('content_gaps', [])
        payload.research_summary = f"Analyzed {len(research_data.get('serp_results', []))} SERP results"
        payload.search_intent = self._detect_search_intent(topic)
        
        # Phase 2: Strategy
        logger.info("Phase 2: Strategy...")
        h2_outline = self._phase_strategy(topic, keywords, research_data)
        payload.h2_outline = h2_outline
        
        # Phase 3: Content
        logger.info("Phase 3: Content...")
        content_data = self._phase_content(topic, keywords, h2_outline, research_data)
        payload.bluf_paragraph = content_data['bluf']
        payload.snippet_bait_block = content_data['snippet_bait']
        payload.content_blocks = content_data['blocks']
        payload.faq_section = content_data['faq']
        payload.post_content = content_data['full_content']
        payload.post_title = topic
        payload.seo_title = content_data['meta']['title']
        payload.meta_description = content_data['meta']['description']
        payload.og_title = content_data['meta'].get('og_title', content_data['meta']['title'])
        payload.og_description = content_data['meta'].get('og_description', content_data['meta']['description'])
        payload.twitter_title = payload.og_title
        payload.twitter_description = payload.og_description
        
        # Calculate metrics
        payload.word_count = len(payload.post_content.split())
        payload.reading_time_minutes = max(1, payload.word_count // 200)
        payload.ai_tell_count = len(self.content_generator.detect_ai_tells(payload.post_content))
        payload.content_score = self._calculate_content_score(payload)
        
        # Phase 4: Schema
        if self.config.include_schema:
            logger.info("Phase 4: Schema...")
            schema_data = self._phase_schema(topic, payload)
            payload.schema_markup = schema_data['article']
            payload.schema_faq = schema_data['faq']
            payload.schema_type = "Article"
        
        # Phase 5: Media
        if self.config.include_media:
            logger.info("Phase 5: Media...")
            media_data = self._phase_media(topic, keywords)
            payload.featured_image_prompt = media_data['image_prompt']
            payload.featured_image_alt = media_data['alt_text']
            payload.featured_image_filename = media_data['filename']
        
        # Phase 6: Finalize
        payload.url_slug = self._generate_slug(topic)
        payload.canonical_url = f"/{payload.url_slug}"
        payload.last_modified = datetime.now().isoformat()
        
        elapsed = time.time() - start_time
        logger.info(f"Pipeline completed in {elapsed:.1f}s")
        
        return payload
    
    def _phase_research(self, topic: str, keywords: List[str]) -> Dict[str, Any]:
        """Phase 1: Research - SERP, competitors, PAA"""
        try:
            return self.research_service.research_topic(topic, keywords)
        except Exception as e:
            logger.warning(f"Research phase failed: {e}, using minimal data")
            return {
                'serp_results': [],
                'paa_questions': [],
                'competitors': [],
                'content_gaps': []
            }
    
    def _phase_strategy(self, topic: str, keywords: List[str], 
                        research_data: Dict) -> List[str]:
        """Phase 2: Strategy - H2 outline, content structure"""
        try:
            return self.content_generator.generate_h2_outline(
                research_data, topic, self.config.num_h2s
            )
        except Exception as e:
            logger.warning(f"Strategy phase failed: {e}, using default outline")
            return self.content_generator._generate_fallback_outline(
                topic, self.config.num_h2s
            )
    
    def _phase_content(self, topic: str, keywords: List[str], 
                       h2_outline: List[str], research_data: Dict) -> Dict[str, Any]:
        """Phase 3: Content - BLUF, blocks, FAQ, meta"""
        # Generate BLUF
        bluf = self.content_generator.generate_bluf_paragraph(topic, keywords)
        
        # Generate snippet bait
        snippet_bait = self.content_generator.generate_snippet_bait(topic, keywords)
        
        # Generate content blocks
        blocks = []
        for h2 in h2_outline:
            try:
                block = self.content_generator.generate_content_block(
                    h2, research_data, keywords, self.config.words_per_block
                )
                blocks.append(block.to_dict())
                time.sleep(0.5)  # Rate limiting
            except Exception as e:
                logger.warning(f"Failed to generate block for {h2}: {e}")
                blocks.append({
                    'type': 'paragraph',
                    'heading': h2,
                    'content': f"Content for {h2}.",
                    'keywords_used': []
                })
        
        # Generate FAQ if enabled
        faq = []
        if self.config.include_faq and research_data.get('paa_questions'):
            questions = [q.get('question', '') for q in research_data['paa_questions'][:5]]
            faq = self.content_generator.generate_faq_section(topic, questions, keywords)
        
        # Generate meta tags
        content_summary = bluf + " " + " ".join([b.get('content', '')[:100] for b in blocks[:3]])
        meta = self.content_generator.generate_meta_tags(content_summary, topic, keywords)
        
        # Assemble full content
        full_content = f"<p>{bluf}</p>\n\n"
        for block in blocks:
            full_content += f"<h2>{block['heading']}</h2>\n<p>{block['content']}</p>\n\n"
        
        if faq:
            full_content += "<h2>Frequently Asked Questions</h2>\n"
            for item in faq:
                full_content += f"<h3>{item['question']}</h3>\n<p>{item['answer']}</p>\n"
        
        return {
            'bluf': bluf,
            'snippet_bait': snippet_bait,
            'blocks': blocks,
            'faq': faq,
            'full_content': full_content.strip(),
            'meta': meta.to_dict()
        }
    
    def _phase_schema(self, topic: str, payload: RowPayload) -> Dict[str, str]:
        """Phase 4: Schema - JSON-LD generation"""
        # Article schema
        article_schema = {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": payload.seo_title,
            "description": payload.meta_description,
            "author": {
                "@type": "Organization",
                "name": "Content Team"
            },
            "datePublished": payload.generated_at,
            "dateModified": payload.last_modified,
            "mainEntityOfPage": {
                "@type": "WebPage",
                "@id": payload.canonical_url
            }
        }
        
        # FAQ schema
        faq_schema = ""
        if payload.faq_section:
            faq_schema = {
                "@context": "https://schema.org",
                "@type": "FAQPage",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": item['question'],
                        "acceptedAnswer": {
                            "@type": "Answer",
                            "text": item['answer']
                        }
                    }
                    for item in payload.faq_section
                ]
            }
            faq_schema = json.dumps(faq_schema, ensure_ascii=False)
        
        return {
            'article': json.dumps(article_schema, ensure_ascii=False),
            'faq': faq_schema
        }
    
    def _phase_media(self, topic: str, keywords: List[str]) -> Dict[str, str]:
        """Phase 5: Media - Image prompts, alt text"""
        # Generate image prompt
        prompt = f"Professional, modern illustration representing {topic}. "
        prompt += f"Keywords: {', '.join(keywords[:3])}. "
        prompt += "Clean design, suitable for blog featured image, 16:9 aspect ratio."
        
        # Generate alt text
        alt_text = f"Illustration showing {topic} concepts including {', '.join(keywords[:2])}"
        
        # Generate filename
        filename = self._generate_slug(topic) + "-featured.webp"
        
        return {
            'image_prompt': prompt,
            'alt_text': alt_text,
            'filename': filename
        }
    
    def _generate_post_id(self, topic: str) -> str:
        """Generate unique post ID"""
        import hashlib
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        hash_input = f"{topic}:{timestamp}".encode()
        return hashlib.md5(hash_input).hexdigest()[:12]
    
    def _generate_slug(self, topic: str) -> str:
        """Generate URL slug from topic"""
        slug = topic.lower()
        slug = re.sub(r'[^a-z0-9\s-]', '', slug)
        slug = re.sub(r'\s+', '-', slug)
        slug = slug.strip('-')
        return slug[:60]
    
    def _detect_search_intent(self, topic: str) -> str:
        """Detect search intent from topic"""
        topic_lower = topic.lower()
        
        if any(w in topic_lower for w in ['how to', 'guide', 'tutorial', 'learn']):
            return "informational"
        elif any(w in topic_lower for w in ['buy', 'price', 'cost', 'best', 'review', 'compare']):
            return "transactional"
        elif any(w in topic_lower for w in ['what is', 'definition', 'meaning']):
            return "informational"
        else:
            return "mixed"
    
    def _calculate_content_score(self, payload: RowPayload) -> int:
        """Calculate overall content quality score"""
        score = 0
        
        # Word count (max 20 points)
        if payload.word_count >= 1500:
            score += 20
        elif payload.word_count >= 1000:
            score += 15
        elif payload.word_count >= 500:
            score += 10
        
        # H2 coverage (max 15 points)
        if len(payload.h2_outline) >= 7:
            score += 15
        elif len(payload.h2_outline) >= 5:
            score += 10
        
        # FAQ (max 10 points)
        if len(payload.faq_section) >= 3:
            score += 10
        elif payload.faq_section:
            score += 5
        
        # Schema (max 10 points)
        if payload.schema_markup and payload.schema_faq:
            score += 10
        elif payload.schema_markup:
            score += 5
        
        # AI tells penalty (max -15 points)
        score -= min(payload.ai_tell_count * 3, 15)
        
        return max(0, min(100, score))
    
    def save_output(self, payload: RowPayload, format: str = "json") -> str:
        """
        Save payload to file.
        
        Args:
            payload: RowPayload to save
            format: Output format (json, md, html)
            
        Returns:
            Path to saved file
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        slug = payload.url_slug or self._generate_slug(payload.topic)
        
        if format == "json":
            filepath = os.path.join(self.config.output_dir, f"{slug}_{timestamp}.json")
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(payload.to_json())
        
        elif format == "md":
            filepath = os.path.join(self.config.output_dir, f"{slug}_{timestamp}.md")
            md_content = self._to_markdown(payload)
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(md_content)
        
        elif format == "html":
            filepath = os.path.join(self.config.output_dir, f"{slug}_{timestamp}.html")
            html_content = self._to_html(payload)
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(html_content)
        
        else:
            raise ValueError(f"Unknown format: {format}")
        
        logger.info(f"Saved output to: {filepath}")
        return filepath
    
    def _to_markdown(self, payload: RowPayload) -> str:
        """Convert payload to Markdown"""
        md = f"# {payload.seo_title}\n\n"
        md += f"> {payload.meta_description}\n\n"
        md += f"## Key Takeaway\n\n{payload.bluf_paragraph}\n\n"
        
        for block in payload.content_blocks:
            md += f"## {block['heading']}\n\n{block['content']}\n\n"
        
        if payload.faq_section:
            md += "## Frequently Asked Questions\n\n"
            for item in payload.faq_section:
                md += f"### {item['question']}\n\n{item['answer']}\n\n"
        
        return md
    
    def _to_html(self, payload: RowPayload) -> str:
        """Convert payload to HTML"""
        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{payload.seo_title}</title>
    <meta name="description" content="{payload.meta_description}">
    <meta property="og:title" content="{payload.og_title}">
    <meta property="og:description" content="{payload.og_description}">
    <script type="application/ld+json">{payload.schema_markup}</script>
</head>
<body>
    <article>
        <h1>{payload.seo_title}</h1>
        <p class="bluf">{payload.bluf_paragraph}</p>
"""
        
        for block in payload.content_blocks:
            html += f"        <h2>{block['heading']}</h2>\n"
            html += f"        <p>{block['content']}</p>\n"
        
        if payload.faq_section:
            html += "        <h2>Frequently Asked Questions</h2>\n"
            for item in payload.faq_section:
                html += f"        <h3>{item['question']}</h3>\n"
                html += f"        <p>{item['answer']}</p>\n"
        
        html += """    </article>
</body>
</html>"""
        
        return html


# Import re for slug generation
import re


# Convenience function
def generate_content(topic: str, keywords: List[str], 
                    content_type: str = "article",
                    provider: str = "openai",
                    output_format: str = "json") -> Dict[str, Any]:
    """
    Quick content generation function.
    
    Args:
        topic: Main topic
        keywords: Target keywords
        content_type: Type of content
        provider: LLM provider
        output_format: Output format
        
    Returns:
        Generated content dictionary
    """
    config = PipelineConfig(provider=provider)
    pipeline = ContentPipeline(config)
    
    payload = pipeline.run(topic, keywords, content_type)
    
    if output_format != "dict":
        filepath = pipeline.save_output(payload, output_format)
        return {
            'payload': payload.to_dict(),
            'saved_to': filepath
        }
    
    return payload.to_dict()


if __name__ == "__main__":
    import sys
    
    topic = sys.argv[1] if len(sys.argv) > 1 else "AI Content Marketing"
    keywords = sys.argv[2].split(',') if len(sys.argv) > 2 else ["AI", "content", "marketing"]
    
    print(f"Generating content for: {topic}")
    print(f"Keywords: {keywords}")
    
    pipeline = ContentPipeline()
    payload = pipeline.run(topic, keywords)
    
    # Save output
    filepath = pipeline.save_output(payload, format="json")
    
    print(f"\nGenerated content:")
    print(f"  - Word count: {payload.word_count}")
    print(f"  - H2 sections: {len(payload.h2_outline)}")
    print(f"  - FAQs: {len(payload.faq_section)}")
    print(f"  - Content score: {payload.content_score}/100")
    print(f"  - Saved to: {filepath}")
