import pytest
from src.orchestrator import SEOGEOOrchestrator
from src.row_payload import RowPayloadTemplate
from src.geo_researcher import GEOResearcher
from src.ia_architect import IAArchitect
from src.master_copywriter import MasterCopywriter
from src.schema_engineer import SchemaEngineer
from src.media_studio import MediaStudio

class TestE2EPipeline:
    @pytest.mark.asyncio
    async def test_full_pipeline_populates_payload(self):
        orchestrator = SEOGEOOrchestrator()
        initial_data = {
            'target_url': 'https://example.com/seo-guide',
            'target_keywords': ['seo optimization', 'seo tips'],
            'focus_keyword': 'seo optimization'
        }
        results = await orchestrator.execute_full_pipeline(initial_data)
        assert results['overall_status'] == 'completed'
        assert results['phases_executed'] == 10
        payload = RowPayloadTemplate(post_title="Complete SEO Guide", url_slug="complete-seo-guide")
        for phase_name, phase_result in results['results'].items():
            if phase_result.get('status') == 'completed':
                payload.enrich({f'{phase_name}_status': 'completed'})
        assert payload.is_valid() or len(payload.validate()) < 3
    
    @pytest.mark.asyncio
    async def test_research_to_ia_integration(self):
        researcher = GEOResearcher()
        ia = IAArchitect(topic="SEO")
        paa = researcher.extract_paa_questions("seo optimization")
        h2s = ia.generate_h2_questions(paa[:3] + ["Introduction", "Conclusion"])
        question_count = sum(1 for h in h2s if '?' in h or h.lower().startswith(('what', 'how', 'why')))
        assert question_count / len(h2s) > 0.5
    
    @pytest.mark.asyncio
    async def test_content_to_schema_integration(self):
        writer = MasterCopywriter()
        qa = {"What is SEO?": "SEO context", "How to do SEO?": "Methods context"}
        snippet_blocks = writer.create_snippet_bait_blocks(qa)
        dom = f"""
        <html><body>
            <h1>SEO Guide</h1>
            <h2>{snippet_blocks[0]['question']}</h2>
            <p>{snippet_blocks[0]['answer']}</p>
        </body></html>
        """
        engineer = SchemaEngineer(dom, "https://example.com/seo")
        faq_schema = engineer.compile_faq_schema([
            {"question": block["question"], "answer": block["answer"]}
            for block in snippet_blocks
        ])
        assert faq_schema is not None
        assert faq_schema["@type"] == "FAQPage"
    
    @pytest.mark.asyncio
    async def test_media_pipeline_integration(self):
        studio = MediaStudio()
        payload = RowPayloadTemplate(post_title="Test Article")
        prompts = studio.generate_image_prompts("SEO", count=2)
        filenames = studio.create_seo_filenames(["Featured Image", "Discover Image"])
        alt_texts = [studio.generate_alt_text(p) for p in prompts]
        payload.enrich({
            'image_prompts': prompts,
            'featured_image_alt': alt_texts[0] if alt_texts else None,
            'discover_image_alt': alt_texts[1] if len(alt_texts) > 1 else None
        })
        assert len(payload.image_prompts) == 2
        assert payload.featured_image_alt is not None
    
    @pytest.mark.asyncio
    async def test_quality_score_calculation_e2e(self):
        payload = RowPayloadTemplate(
            post_title="Comprehensive SEO Guide",
            word_count=2500,
            flesch_reading_ease=65.0,
            e_e_a_t_score=0.75,
            citation_count=8,
            geo_relevance_score=0.8
        )
        score = payload.calculate_quality_score()
        assert score > 50
        assert isinstance(score, float)
    
    @pytest.mark.asyncio
    async def test_failure_mode_detection_e2e(self):
        payload = RowPayloadTemplate(
            processing_errors=["API timeout", "External service unavailable"]
        )
        failure_mode = payload.get_failure_mode()
        assert failure_mode in ["API_FAILURE", "TIMEOUT", "PROCESSING_ERROR"]
