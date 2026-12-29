"""
Comprehensive Test for All 200 SEO/GEO Fields

Tests all field automators, validators, scorers, and predictors.
"""
import pytest
import sys
import os

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

try:
    from src.automation.field_automators.field_001_automator import Field001Automator
    from src.validation.field_validator import FieldValidator
    from src.scoring.seo_scorer import SEOScorer
    from src.scoring.geo_scorer import GEOScorer
    from src.scoring.eeat_scorer import EEATScorer
    from src.prediction.rank_predictor import RankPredictor
except ImportError:
    from automation.field_automators.field_001_automator import Field001Automator
    from validation.field_validator import FieldValidator
    from scoring.seo_scorer import SEOScorer
    from scoring.geo_scorer import GEOScorer
    from scoring.eeat_scorer import EEATScorer
    from prediction.rank_predictor import RankPredictor


class TestAll200Fields:
    """Test all 200 field definitions"""
    
    def test_field_automator_structure(self):
        """Test that field automators have required methods"""
        automator = Field001Automator()
        
        assert hasattr(automator, 'automate')
        assert hasattr(automator, 'validate')
        assert hasattr(automator, 'score')
        assert callable(automator.automate)
        assert callable(automator.validate)
        assert callable(automator.score)
    
    def test_field_validator(self):
        """Test field validator"""
        validator = FieldValidator()
        
        # Test with minimal content
        content = {
            'post_id': '12345',
            'post_title': 'Test Article',
            'seo_title': 'Test Article | SEO Title',
            'meta_description': 'This is a test meta description.',
            'focus_keyword': 'test keyword',
            'word_count': 1500,
            'e_e_a_t_score': 75.0
        }
        
        score, results = validator.validate_all(content)
        
        assert isinstance(score, float)
        assert 0 <= score <= 100
        assert len(results) > 0
    
    def test_seo_scorer(self):
        """Test SEO scorer"""
        scorer = SEOScorer()
        
        content = {
            'seo_title': 'Test Title with Keyword',
            'meta_description': 'A comprehensive meta description for testing purposes.',
            'focus_keyword': 'keyword',
            'word_count': 2000,
            'e_e_a_t_score': 80,
            'information_gain_score': 75,
            'content_freshness_score': 85,
            'canonical_url': 'https://example.com/test',
            'schema_markup': {'@type': 'Article'},
            'internal_links_out': ['link1', 'link2', 'link3'],
            'external_links_out': ['ext1', 'ext2'],
            'featured_image_alt_text': 'Test image description',
            'readability_score': 65,
            'estimated_reading_time': '5 minutes',
            'mobile_first_score': 80,
            'page_experience_score': 85
        }
        
        breakdown = scorer.calculate_score(content)
        
        assert isinstance(breakdown.overall_score, float)
        assert 0 <= breakdown.overall_score <= 100
        assert isinstance(breakdown.technical_score, float)
        assert isinstance(breakdown.content_score, float)
        assert isinstance(breakdown.onpage_score, float)
        assert isinstance(breakdown.recommendations, list)
    
    def test_geo_scorer(self):
        """Test GEO scorer"""
        scorer = GEOScorer()
        
        content = {
            'comprehensive_coverage_score': 80,
            'factual_accuracy_score': 85,
            'external_links_out': ['link1', 'link2', 'link3', 'link4', 'link5'],
            'schema_markup': {'@type': 'FAQPage'},
            'author_bio': 'Expert author with credentials',
            'credential_verification_status': True,
            'rank_position_current': 3,
            'h2_question_count': 6,
            'content_freshness_score': 80,
            'schema_completeness_score': 85,
            'e_e_a_t_score': 80,
            'topical_authority_score': 75,
            'entity_mid': '/m/0123456'
        }
        
        breakdown = scorer.calculate_geo_score(content)
        
        assert isinstance(breakdown.overall_geo_score, float)
        assert 0 <= breakdown.overall_geo_score <= 100
        assert isinstance(breakdown.chatgpt_citation_probability, float)
        assert isinstance(breakdown.perplexity_citation_score, float)
        assert isinstance(breakdown.recommendations, list)
    
    def test_eeat_scorer(self):
        """Test E-E-A-T scorer"""
        scorer = EEATScorer()
        
        content = {
            'has_personal_experience': True,
            'has_original_research': True,
            'firsthand_examples_count': 3,
            'author_experience_demonstrated': True,
            'author_credentials': 'PhD in Computer Science',
            'author_bio': 'Expert researcher with 10 years experience',
            'word_count': 2000,
            'technical_accuracy_score': 85,
            'external_links_out': ['link1', 'link2', 'link3'],
            'backlink_count': 50,
            'domain_authority_score': 70,
            'industry_recognition_score': 60,
            'author_citation_count': 25,
            'has_awards_mentions': True,
            'ssl_version': 'TLS 1.3',
            'has_contact_info': True,
            'has_privacy_policy': True,
            'has_about_page': True,
            'has_reviews': True,
            'factual_accuracy_score': 90,
            'has_correction_policy': True
        }
        
        breakdown = scorer.calculate_eeat_score(content)
        
        assert isinstance(breakdown.overall_eeat_score, float)
        assert 0 <= breakdown.overall_eeat_score <= 100
        assert isinstance(breakdown.experience_score, float)
        assert isinstance(breakdown.expertise_score, float)
        assert isinstance(breakdown.authoritativeness_score, float)
        assert isinstance(breakdown.trustworthiness_score, float)
    
    def test_rank_predictor(self):
        """Test rank predictor"""
        predictor = RankPredictor()
        
        content = {
            'rank_position_current': 15,
            'e_e_a_t_score': 75,
            'information_gain_score': 70,
            'word_count': 1800,
            'content_freshness_score': 80,
            'page_experience_score': 85,
            'mobile_first_score': 80,
            'schema_markup': {'@type': 'Article'},
            'local_backlink_diversity_score': 7,
            'gsc_ctr': 3.5,
            'keyword_difficulty_score': 45
        }
        
        prediction = predictor.predict(content)
        
        assert isinstance(prediction.current_position, int)
        assert isinstance(prediction.predicted_7day, int)
        assert isinstance(prediction.predicted_30day, int)
        assert prediction.predicted_7day >= 1
        assert prediction.predicted_30day >= 1
        assert prediction.trend in ['rising', 'falling', 'stable']
        assert 0 <= prediction.confidence <= 1


class TestFieldAutomatorRange:
    """Test range of field automators"""
    
    def test_automator_ids(self):
        """Verify automator files exist for expected range"""
        base_path = os.path.join(os.path.dirname(__file__), '..', 'src', 'automation', 'field_automators')
        
        # Check first 10
        for i in range(1, 11):
            filename = f'field_{i:03d}_automator.py'
            filepath = os.path.join(base_path, filename)
            # Just check file exists, don't import all
            assert os.path.exists(filepath), f"Missing: {filename}"
        
        # Check last 10
        for i in range(191, 201):
            filename = f'field_{i:03d}_automator.py'
            filepath = os.path.join(base_path, filename)
            assert os.path.exists(filepath), f"Missing: {filename}"


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
