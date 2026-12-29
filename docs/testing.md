# SEO/GEO Framework Testing Guide

## Test Structure

```
tests/
├── test_master_registry.py    # Registry tests
├── test_sections.py           # Section automator tests
├── test_workflow_engine.py    # Workflow tests
├── test_validators.py         # Validator tests
└── fixtures/
    └── sample_data.py         # Test fixtures
```

## Running Tests

```powershell
# Run all tests
python -m pytest tests/ -v

# Run specific test file
python -m pytest tests/test_master_registry.py -v

# Run with coverage
python -m pytest tests/ --cov=src --cov-report=html

# Run specific test class
python -m pytest tests/test_sections.py::TestSectionA -v
```

## Writing Tests

### Test Fixtures
```python
# tests/fixtures/sample_data.py
import pytest

@pytest.fixture
def sample_post():
    return {
        "post_id": 1,
        "post_title": "Complete Guide to SEO in 2026",
        "post_content": "This is a comprehensive guide...",
        "post_excerpt": "Learn SEO best practices...",
        "focus_keyword": "SEO guide"
    }

@pytest.fixture
def sample_context():
    return {
        "target_audience": "marketers",
        "content_type": "guide"
    }
```

### Testing Automators
```python
# tests/test_sections.py
import pytest
from src.automators.section_a.slug_automator import SlugAutomator
from src.automators.section_a.keyword_density_automator import KeywordDensityAutomator

class TestSectionA:
    """Tests for Section A automators."""
    
    def test_slug_automator_creates_slug(self, sample_post):
        automator = SlugAutomator()
        result = automator.run(sample_post["post_title"])
        assert result.success
        assert result.value == "complete-guide-to-seo-in-2026"
    
    def test_keyword_density_calculates_correctly(self, sample_post):
        automator = KeywordDensityAutomator()
        result = automator.run(
            sample_post["post_content"],
            focus_keyword=sample_post["focus_keyword"]
        )
        assert result.success
        assert 0.0 <= result.value <= 1.0
```

### Testing Validators
```python
# tests/test_validators.py
import pytest
from src.validators import (
    TitleTagValidator,
    MetaDescriptionValidator,
    SchemaMarkupValidator
)

class TestValidators:
    def test_title_tag_validator(self):
        validator = TitleTagValidator()
        result = validator.validate("My SEO Title | Brand")
        assert result.is_valid
        assert result.score > 0
    
    def test_meta_description_length(self):
        validator = MetaDescriptionValidator()
        long_desc = "x" * 200
        result = validator.validate(long_desc)
        assert not result.is_valid
        assert "too long" in str(result.issues).lower()
```

### Testing Master Registry
```python
# tests/test_master_registry.py
import pytest
from src.automation.master_registry import master_registry

def test_registry_initialized():
    assert master_registry is not None

def test_get_registered_fields():
    fields = master_registry.get_registered_fields()
    assert isinstance(fields, list)
    assert len(fields) > 0

def test_automation_stats():
    stats = master_registry.get_automation_stats()
    assert "total_fields" in stats
    assert "registered_automators" in stats
    assert "coverage_percentage" in stats

def test_automate_field_returns_result():
    registered = master_registry.get_registered_fields()
    if registered:
        result = master_registry.automate_field(registered[0], {"test": "data"})
        assert result is not None
```

## CI/CD Integration

### GitHub Actions
```yaml
# .github/workflows/test.yml
name: Tests

on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      
      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      
      - name: Install dependencies
        run: |
          pip install -r requirements.txt
          pip install pytest pytest-cov
      
      - name: Run tests
        run: pytest tests/ -v --cov=src --cov-report=xml
      
      - name: Upload coverage
        uses: codecov/codecov-action@v3
        with:
          file: ./coverage.xml
```

## Test Coverage Goals

| Component | Target Coverage |
|-----------|-----------------|
| Automators | 80%+ |
| Validators | 90%+ |
| Registry | 95%+ |
| Workflow Engine | 85%+ |

## Debugging Tests

```powershell
# Run with verbose output and stop on first failure
python -m pytest tests/ -v -x

# Run with print statements visible
python -m pytest tests/ -v -s

# Run specific test by name
python -m pytest tests/ -v -k "test_slug_automator"
```
