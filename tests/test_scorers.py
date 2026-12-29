from __future__ import annotations

def test_quality_scorer_smoke():
    from src.scoring.quality_scorer import QualityScorer

    row = {
        "post_title": "Example",
        "seo_title": "Example SEO Title",
        "post_content": "word " * 650,
        "meta_description": "desc",
    }
    out = QualityScorer.score(row, context={})
    assert "quality_score" in out
    assert "score" in out["quality_score"]
    assert "signals" in out["quality_score"]
