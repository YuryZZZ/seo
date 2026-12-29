import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'src')))

import pytest
from prompts.dynamic_prompt_engine import DynamicPromptEngine, TopicContext, UserIntent

def test_dynamic_prompt_engine_sge_integration():
    engine = DynamicPromptEngine()
    context = TopicContext(
        keyword="test keyword",
        topic="Testing SGE Integration",
        service_or_product=None,
        target_audience="Developers",
        user_intent=UserIntent.INFORMATIONAL,
        min_word_count=500,
        target_word_count=1000
    )
    
    system_prompt = engine.generate_system_prompt(context)
    
    # Verify that SGE requirements are present in the system prompt
    assert "SGE AND AI OVERVIEWS OPTIMIZATION" in system_prompt
    assert "INFORMATION GAIN AND ORIGINALITY" in system_prompt
    assert "CITATION-FRIENDLY STRUCTURE" in system_prompt
    assert "ENTITY SALIENCE" in system_prompt
    assert "BLUF" in system_prompt
