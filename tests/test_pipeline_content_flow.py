"""Regression tests for the reusable website-content pipeline flow."""

from pathlib import Path

from src.pipeline import ContentPipeline, PipelineConfig


class _StubResearchService:
    def research_topic(self, topic, keywords):
        return {
            "serp_results": [{"title": f"{topic} result"}],
            "paa_questions": [{"question": "What is SEO automation?"}, {"question": "How does it help?"}],
            "competitors": [{"h2_tags": ["Overview", "Benefits"]}],
            "content_gaps": ["Missing FAQ coverage", "Need implementation steps"],
        }


class _StubContentGenerator:
    def generate_h2_outline(self, research_data, topic, num_h2s=7):
        return [
            "What is SEO automation?",
            "How does content automation work?",
            "Why does workflow reliability matter?",
        ][:num_h2s]

    def _generate_fallback_outline(self, topic, num_h2s):
        return [f"What is {topic}?"][:num_h2s]

    def generate_bluf_paragraph(self, topic, keywords, max_sentences=3):
        return f"{topic} helps teams publish clear, reusable website content faster."

    def generate_snippet_bait(self, topic, keywords):
        return f"{topic} works best when the workflow is reliable and easy to validate."

    def generate_content_block(self, h2, context, keywords, word_count=200):
        from src.content_generator import ContentBlock

        return ContentBlock(
            type="paragraph",
            heading=h2,
            content=f"{h2} content that references {keywords[0] if keywords else 'seo'}.",
            keywords_used=keywords[:1],
        )

    def generate_faq_section(self, topic, questions, keywords):
        return [{"question": q, "answer": f"Answer for {q}"} for q in questions[:2]]

    def generate_meta_tags(self, content_summary, topic, keywords):
        from src.content_generator import MetaTags

        return MetaTags(
            title=f"{topic} Guide",
            description=f"{topic} workflow guidance for content teams.",
            keywords=keywords,
            og_title=f"{topic} Guide",
            og_description=f"{topic} workflow guidance for content teams.",
        )

    def detect_ai_tells(self, text):
        return []


def test_pipeline_run_populates_content_payload_and_saves_output(tmp_path: Path):
    pipeline = ContentPipeline(PipelineConfig(output_dir=str(tmp_path), provider="stub"))
    pipeline._research_service = _StubResearchService()
    pipeline._content_generator = _StubContentGenerator()

    payload = pipeline.run("SEO Website Content Automation", ["seo automation", "content workflow"])

    assert payload.post_title == "SEO Website Content Automation"
    assert payload.h2_outline
    assert payload.bluf_paragraph
    assert payload.content_blocks
    assert payload.faq_section
    assert payload.schema_markup
    assert payload.word_count > 0
    assert payload.content_score >= 0

    saved = pipeline.save_output(payload, format="json")
    assert Path(saved).exists()
