"""Bulk tests for generated field automators 121-200."""

import importlib
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))


BASE_CONTEXT = {
    "post_title": "Complete SEO Automation Playbook",
    "focus_keyword": "seo automation",
    "post_content": """
<h1>Complete SEO Automation Playbook</h1>
<h2>What is SEO automation?</h2>
<h2>How to implement automation</h2>
<h3>Step one</h3>
<p>SEO automation helps teams scale repetitive optimization tasks and improve consistency.</p>
<p>This guide includes examples, metrics, and implementation checklists.</p>
<a href="/internal-guide">Internal</a>
<a href="https://example.org/reference">External</a>
<img src="/img/chart.png" alt="SEO automation chart" />
""",
    "country": "United Kingdom",
    "city": "London",
    "language": "en",
}


def test_all_generated_field_automators_121_200_execute_contract():
    for num in range(121, 201):
        field_id = f"{num:03d}"
        module_name = f"automation.field_automators.field_{field_id}_automator"
        class_name = f"Field{field_id}Automator"

        module = importlib.import_module(module_name)
        cls = getattr(module, class_name)
        automator = cls()

        value = automator.automate(BASE_CONTEXT)
        is_valid, error = automator.validate(value)
        score = automator.score(value)

        assert isinstance(is_valid, bool), f"{class_name}: validate() did not return bool"
        assert isinstance(error, str), f"{class_name}: validate() did not return str error"
        assert is_valid, f"{class_name} invalid output: {error}"
        assert 0.0 <= score <= 1.0, f"{class_name}: score out of bounds"
