import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'src')))

import pytest
from ai_overview_optimizer import AIOverviewOptimizer

def test_generate_overview_summary_block_with_explicit_definition():
    optimizer = AIOverviewOptimizer()
    content = """# Title
> **Definition**: Search Engine Optimization is the process of improving site visibility.

- Takeaway 1
- Takeaway 2
- Takeaway 3

We got 50% increase in clicks and $10k revenue.
"""
    result = optimizer.generate_overview_summary_block(content, "Search Engine Optimization")
    assert result["definition"] == "Search Engine Optimization is the process of improving site visibility."
    assert len(result["takeaways"]) == 3
    assert "Takeaway 1" in result["takeaways"]
    assert "50%" in result["statistics"] or "$10k" in result["statistics"]
    assert '<div class="sge-summary-block"' in result["html"]

def test_generate_overview_summary_block_fallback():
    optimizer = AIOverviewOptimizer()
    content = """# Title
Generative engine optimization refers to the strategy of ranking in AI summaries.
Some other text here without lists or stats.
"""
    result = optimizer.generate_overview_summary_block(content, "generative engine optimization")
    assert "ranking in AI summaries" in result["definition"]
    # Fallback takeaways should kick in
    assert len(result["takeaways"]) == 3
    assert "generative engine optimization" in result["takeaways"][0].lower()
