"""
Unit tests for IAArchitect agent module.
"""
import unittest
import sys
import os

# Add src to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from ia_architect import IAArchitect


class TestIAArchitect(unittest.TestCase):
    """Test IAArchitect class methods."""
    
    def setUp(self):
        self.architect = IAArchitect("SEO Strategy")

    def test_generate_h2_questions(self):
        # Empty input
        self.assertEqual(self.architect.generate_h2_questions(None), [])
        self.assertTrue(len(self.architect.generate_h2_questions([])) > 0)
        self.assertEqual(self.architect.generate_h2_questions(""), [])
        
        # Converts non-questions to questions if too few
        result = self.architect.generate_h2_questions(["Intro", "Conclusion"])
        self.assertTrue(len(result) > 2)
        self.assertTrue(any(q.endswith('?') for q in result))
        
    def test_design_citable_blocks(self):
        # Empty input
        self.assertEqual(self.architect.design_citable_blocks([]), [])
        
        # Dict input
        self.assertEqual(self.architect.design_citable_blocks({"h2": "content"}), ["h2"])
        
        # Valid list
        blocks = self.architect.design_citable_blocks(["H2 One", "H2 Two"])
        self.assertIn("H2 One", blocks)
        self.assertEqual(blocks["H2 One"]["type"], "table")
        self.assertIn("H2 Two", blocks)
        self.assertEqual(blocks["H2 Two"]["type"], "list")

    def test_build_hub_spoke_graph(self):
        graph = self.architect.build_hub_spoke_graph("hub.com", ["spoke1.com"])
        self.assertEqual(graph["hub"], "hub.com")
        self.assertIn("spoke1.com", graph["spokes"])
        self.assertTrue(len(graph["internal_links"]) == 2)
        
    def test_create_breadcrumb_structure(self):
        schema = self.architect.create_breadcrumb_structure("/blog/seo", "https://site.com")
        self.assertIn("BreadcrumbList", schema)
        self.assertIn("https://site.com/blog/seo", schema)
        
    def test_generate_table_of_contents(self):
        toc = self.architect.generate_table_of_contents(["First Point", "Second Point"])
        self.assertIn("first-point", toc)
        self.assertIn("Second Point", toc)
        
    def test_plan_anchor_text_strategy(self):
        strategy = self.architect.plan_anchor_text_strategy(["site.com"], ["seo"])
        self.assertEqual(len(strategy), 1)
        self.assertEqual(strategy[0]["exact_match_anchor"], "seo")

    def test_set_primary_term(self):
        result = self.architect.set_primary_term("seo", {"seo": "Marketing"})
        self.assertEqual(result["mapped_category"], "Marketing")
        self.assertEqual(result["taxonomy_tag"], "seo")
        
    def test_set_cornerstone_content(self):
        result = self.architect.set_cornerstone_content(True)
        self.assertTrue(result["is_cornerstone"])
        self.assertTrue(result["is_hub_page"])

if __name__ == '__main__':
    unittest.main()
