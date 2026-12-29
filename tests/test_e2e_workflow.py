import unittest
from src.orchestrator import SEOGEOOrchestrator
from src.row_payload import RowPayloadTemplate

class TestEndToEndWorkflow(unittest.TestCase):
    def test_full_pipeline(self):
        orchestrator = SEOGEOOrchestrator()
        payload = RowPayloadTemplate(post_title="Test SEO Post", post_content="Content here")
        
        # Simulate phase 0-9
        results = orchestrator.run_pipeline(payload)
        
        self.assertIsNotNone(results)
        print("E2E Pipeline Test Completed Successfully")

if __name__ == '__main__':
    unittest.main()
