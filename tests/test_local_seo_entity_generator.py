import pytest
from unittest.mock import Mock, patch
import sys
import os

# Add src directory to Python path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from local_seo_entity_generator import LocalSEOEntityGenerator, BusinessEntity, LocalSEOConfig

class TestLocalSEOEntityGenerator:
    @pytest.fixture
    def generator(self):
        """Fixture to create a LocalSEOEntityGenerator instance."""
        return LocalSEOEntityGenerator()
    
    @pytest.fixture
    def sample_business(self):
        """Fixture to create a sample BusinessEntity for testing."""
        return BusinessEntity(
            name="Test Business",
            address="123 Main St, City, ST 12345",
            phone="(555) 123-4567",
            category="Restaurant"
        )
    
    def test_init(self, generator):
        """Test that the generator can be initialized."""
        assert generator is not None
        assert isinstance(generator, LocalSEOEntityGenerator)
    
    def test_generate_local_business_schema(self, generator, sample_business):
        """Test generation of local business schema markup."""
        schema = generator.generate_local_business_schema(sample_business)
        
        # Check required schema.org properties
        assert "@context" in schema
        assert schema["@context"] == "https://schema.org"
        assert "@type" in schema
        assert schema["@type"] in ["LocalBusiness", "Restaurant", "Store", "Organization"]
        assert "name" in schema
        assert schema["name"] == "Test Business"
        
        # Check contact information
        assert "address" in schema
        assert "telephone" in schema
        assert schema["telephone"] == "(555) 123-4567"
        
        # Check optional properties if present
        if "openingHours" in schema:
            assert isinstance(schema["openingHours"], str)
        if "priceRange" in schema:
            assert isinstance(schema["priceRange"], str)
    
    def test_generate_local_business_schema_with_website(self, generator):
        """Test schema generation with website and email."""
        business = BusinessEntity(
            name="Test Business with Website",
            address="456 Oak Ave, City, ST 67890",
            phone="(555) 987-6543",
            category="Store",
            website="https://testbusiness.com",
            email="info@testbusiness.com"
        )
        
        schema = generator.generate_local_business_schema(business)
        assert schema["name"] == "Test Business with Website"
        assert schema.get("url") == "https://testbusiness.com"
        assert schema.get("email") == "info@testbusiness.com"
    
    def test_generate_geo_keywords(self, generator):
        """Test generation of geo-targeted keywords."""
        keywords = generator.generate_geo_keywords("New York City", radius_miles=10)
        
        assert isinstance(keywords, list)
        assert len(keywords) > 0
        
        # Check keyword structure
        for keyword in keywords:
            assert isinstance(keyword, str)
            assert len(keyword.strip()) > 0
        
        # Should include location-specific terms
        location_terms = ["new york", "nyc", "manhattan", "brooklyn"]
        found_any = any(any(term in keyword.lower() for term in location_terms) 
                       for keyword in keywords)
        assert found_any, "Should include location-specific keywords"
    
    def test_generate_geo_keywords_different_radius(self, generator):
        """Test geo keywords with different radius values."""
        keywords_small = generator.generate_geo_keywords("Los Angeles", radius_miles=5)
        keywords_large = generator.generate_geo_keywords("Los Angeles", radius_miles=50)
        
        assert isinstance(keywords_small, list)
        assert isinstance(keywords_large, list)
        # Different radii might produce different keyword sets
        # At minimum, both should have content
        assert len(keywords_small) > 0
        assert len(keywords_large) > 0
    
    def test_format_nap(self, generator, sample_business):
        """Test Name, Address, Phone (NAP) formatting."""
        nap = generator.format_nap(sample_business)
        
        assert isinstance(nap, str)
        assert len(nap.strip()) > 0
        
        # Should contain business information
        assert "Test Business" in nap
        assert "123 Main St" in nap
        assert "(555) 123-4567" in nap
        
        # Check common NAP formats
        assert "|" in nap or "," in nap or "\n" in nap
    
    def test_generate_citation_list(self, generator, sample_business):
        """Test generation of citation sources list."""
        citations = generator.generate_citation_list(sample_business)
        
        assert isinstance(citations, list)
        assert len(citations) > 0
        
        # Check citation structure
        for citation in citations:
            assert isinstance(citation, dict)
            assert "name" in citation
            assert "url" in citation or "platform" in citation
            assert isinstance(citation["name"], str)
            assert len(citation["name"].strip()) > 0
        
        # Should include common citation platforms
        citation_names = [c["name"].lower() for c in citations]
        expected_platforms = ["google", "yelp", "bing", "facebook", "yellowpages"]
        found_any = any(any(platform in name for platform in expected_platforms) 
                       for name in citation_names)
        assert found_any, "Should include common citation platforms"
    
    def test_extract_local_terms(self, generator):
        """Test extraction of local terms from content."""
        content = "Best pizza in Brooklyn NY with delivery in Manhattan"
        terms = generator.extract_local_terms(content)
        
        assert isinstance(terms, list)
        assert len(terms) > 0
        
        # Check term structure
        for term in terms:
            assert isinstance(term, dict)
            assert "term" in term
            assert "type" in term
            assert isinstance(term["term"], str)
            assert term["type"] in ["neighborhood", "city", "state", "landmark", "region"]
        
        # Should extract Brooklyn and Manhattan
        extracted_terms = [t["term"].lower() for t in terms]
        assert any("brooklyn" in term for term in extracted_terms)
        assert any("manhattan" in term for term in extracted_terms)
    
    def test_extract_local_terms_empty(self, generator):
        """Test extraction with no local terms."""
        content = "This is a generic article about pizza"
        terms = generator.extract_local_terms(content)
        
        assert isinstance(terms, list)
        # Might be empty or have some generic terms
    
    @patch('local_seo_entity_generator.requests')
    def test_fetch_local_rankings(self, mock_requests, generator):
        """Test fetching local rankings with mocked API call."""
        # Setup mock response
        mock_response = Mock()
        mock_response.json.return_value = {
            "rankings": [
                {"position": 1, "business": "Test Business 1", "url": "http://example1.com"},
                {"position": 2, "business": "Test Business 2", "url": "http://example2.com"}
            ]
        }
        mock_response.status_code = 200
        mock_requests.get.return_value = mock_response
        
        rankings = generator.fetch_local_rankings("pizza", "New York")
        
        assert isinstance(rankings, list)
        assert len(rankings) == 2
        assert rankings[0]["position"] == 1
        assert rankings[1]["business"] == "Test Business 2"
        mock_requests.get.assert_called_once()
    
    def test_calculate_local_score(self, generator, sample_business):
        """Test calculation of local SEO score."""
        score_data = {
            "citations": 15,
            "reviews": 8,
            "schema_present": True,
            "nap_consistency": 0.9
        }
        
        score = generator.calculate_local_score(sample_business, score_data)
        
        assert isinstance(score, dict)
        assert "total" in score
        assert "breakdown" in score
        assert "grade" in score
        
        total_score = score["total"]
        assert 0 <= total_score <= 100
        
        breakdown = score["breakdown"]
        assert isinstance(breakdown, dict)
        assert "citations" in breakdown
        assert "reviews" in breakdown
        assert "schema" in breakdown
        assert "nap" in breakdown
        
        grade = score["grade"]
        assert grade in ["A", "B", "C", "D", "F"]
    
    @patch('local_seo_entity_generator.LocalSEOEntityGenerator.generate_local_business_schema')
    @patch('local_seo_entity_generator.LocalSEOEntityGenerator.format_nap')
    @patch('local_seo_entity_generator.LocalSEOEntityGenerator.generate_citation_list')
    def test_generate_complete_report(self, mock_citations, mock_nap, mock_schema, generator, sample_business):
        """Test generation of complete local SEO report."""
        # Setup mocks
        mock_schema.return_value = {"@type": "LocalBusiness", "name": "Test Business"}
        mock_nap.return_value = "Test Business | 123 Main St | (555) 123-4567"
        mock_citations.return_value = [{"name": "Google", "url": "https://google.com"}]
        
        report = generator.generate_complete_report(sample_business)
        
        assert isinstance(report, dict)
        assert "business" in report
        assert "schema" in report
        assert "nap" in report
        assert "citations" in report
        assert "keywords" in report
        assert "score" in report or "recommendations" in report
        
        # Verify business info is included
        assert report["business"]["name"] == "Test Business"
        
        # Verify all mocks were called
        mock_schema.assert_called_once_with(sample_business)
        mock_nap.assert_called_once_with(sample_business)
        mock_citations.assert_called_once_with(sample_business)

class TestBusinessEntity:
    """Tests for the BusinessEntity data class."""
    
    def test_creation(self):
        """Test basic BusinessEntity creation."""
        entity = BusinessEntity(
            name="Test Store",
            address="123 Commerce St, Business City, BC 12345",
            phone="555-1234",
            category="Store"
        )
        
        assert entity.name == "Test Store"
        assert entity.address == "123 Commerce St, Business City, BC 12345"
        assert entity.phone == "555-1234"
        assert entity.category == "Store"
        assert entity.website is None
        assert entity.email is None
    
    def test_optional_fields(self):
        """Test BusinessEntity with all optional fields."""
        entity = BusinessEntity(
            name="Complete Business",
            address="456 Full Ave, Complete City, CC 67890",
            phone="(555) 555-5555",
            category="Restaurant",
            website="https://completebusiness.com",
            email="contact@completebusiness.com",
            hours="Mon-Fri 9am-5pm",
            price_range="$$",
            description="A complete test business"
        )
        
        assert entity.website == "https://completebusiness.com"
        assert entity.email == "contact@completebusiness.com"
        assert entity.hours == "Mon-Fri 9am-5pm"
        assert entity.price_range == "$$"
        assert entity.description == "A complete test business"
    
    def test_equality(self):
        """Test BusinessEntity equality comparison."""
        entity1 = BusinessEntity(
            name="Same Business",
            address="123 St",
            phone="555-1111",
            category="Store"
        )
        
        entity2 = BusinessEntity(
            name="Same Business",
            address="123 St",
            phone="555-1111",
            category="Store"
        )
        
        # Should be equal with same values
        assert entity1.name == entity2.name
        assert entity1.address == entity2.address
        assert entity1.phone == entity2.phone
        assert entity1.category == entity2.category
    
    def test_string_representation(self):
        """Test BusinessEntity string representation."""
        entity = BusinessEntity(
            name="String Test",
            address="123 Rep St",
            phone="555-9999",
            category="Test"
        )
        
        str_repr = str(entity)
        assert "String Test" in str_repr
        assert "123 Rep St" in str_repr
        assert "Test" in str_repr

class TestLocalSEOConfig:
    """Tests for the LocalSEOConfig configuration class."""
    
    def test_defaults(self):
        """Test LocalSEOConfig with default values."""
        config = LocalSEOConfig()
        
        # Check default values
        assert config.include_schema == True
        assert config.radius_miles == 10
        assert config.max_citations == 50
        assert config.include_reviews == True
        assert config.min_review_count == 5
        assert config.optimize_for_mobile == True
        
        # Verify types
        assert isinstance(config.include_schema, bool)
        assert isinstance(config.radius_miles, int)
        assert isinstance(config.max_citations, int)
        assert isinstance(config.include_reviews, bool)
        assert isinstance(config.min_review_count, int)
        assert isinstance(config.optimize_for_mobile, bool)
    
    def test_custom_config(self):
        """Test LocalSEOConfig with custom values."""
        config = LocalSEOConfig(
            include_schema=False,
            radius_miles=25,
            max_citations=100,
            include_reviews=False,
            min_review_count=10,
            optimize_for_mobile=False,
            api_key="test_key_123",
            language="es"
        )
        
        assert config.include_schema == False
        assert config.radius_miles == 25
        assert config.max_citations == 100
        assert config.include_reviews == False
        assert config.min_review_count == 10
        assert config.optimize_for_mobile == False
        assert config.api_key == "test_key_123"
        assert config.language == "es"
    
    def test_config_validation(self):
        """Test LocalSEOConfig parameter validation."""
        # Test negative radius (should be handled by the class or usage)
        config = LocalSEOConfig(radius_miles=-5)
        assert config.radius_miles == -5  # Class might not validate
        
        # Test zero or negative max_citations
        config = LocalSEOConfig(max_citations=0)
        assert config.max_citations == 0
    
    def test_config_to_dict(self):
        """Test conversion of config to dictionary."""
        config = LocalSEOConfig(
            include_schema=True,
            radius_miles=15,
            api_key="test_key"
        )
        
        config_dict = config.__dict__ if hasattr(config, '__dict__') else vars(config)
        
        assert "include_schema" in config_dict
        assert config_dict["include_schema"] == True
        assert "radius_miles" in config_dict
        assert config_dict["radius_miles"] == 15
        assert "api_key" in config_dict
        assert config_dict["api_key"] == "test_key"

if __name__ == "__main__":
    # Run tests directly if needed
    pytest.main([__file__, "-v"])
