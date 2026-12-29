"""
Unit tests for MediaStudio agent module.
"""
import unittest
import sys
import os

# Add src to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from media_studio import MediaStudio


class TestMediaStudio(unittest.TestCase):
    """Test MediaStudio class methods."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.media_studio = MediaStudio()
    
    def test_generate_image_prompts(self):
        prompts = self.media_studio.generate_image_prompts("SEO optimization", 2)
        self.assertEqual(len(prompts), 2)
        self.assertTrue(all(isinstance(p, str) for p in prompts))
        self.assertIn("SEO optimization", prompts[0])
        
    def test_create_seo_filenames(self):
        filenames = self.media_studio.create_seo_filenames(["Beautiful Sunset", "Data Chart"], ".png")
        self.assertEqual(filenames, ["beautiful-sunset.png", "data-chart.png"])
        
    def test_generate_alt_text(self):
        # MediaStudio removes 'picture of', 'image of', 'photo of' if they are at the START.
        # So "A picture of a dog" -> "A picture of a dog" because of the capital 'A' or the fact it doesn't start exactly with those.
        # Let's test exact strings.
        alt_text = self.media_studio.generate_alt_text("picture of a dog running.", 100)
        self.assertEqual(alt_text, "a dog running.")
        
        long_desc = "This is a very long description that goes well beyond the standard one hundred and twenty five character limit to test the truncation."
        truncated = self.media_studio.generate_alt_text(long_desc, 50)
        self.assertTrue(len(truncated) <= 51)  # allow +1 for the period
        self.assertTrue(truncated.endswith('.'))
        
    def test_create_srt_captions(self):
        srt = self.media_studio.create_srt_captions(["Hello", "World"], 2)
        self.assertIn("00:00:00,000 --> 00:00:02,000", srt)
        self.assertIn("Hello", srt)
        self.assertIn("World", srt)
        
    def test_validate_image_width(self):
        self.assertTrue(self.media_studio.validate_image_width(1200))
        self.assertFalse(self.media_studio.validate_image_width(800))
        
    def test_generate_video_script(self):
        script = self.media_studio.generate_video_script("SEO")
        self.assertTrue(len(script) > 0)
        self.assertIn("SEO", script[0]["text"])

    def test_create_image_captions(self):
        caption = self.media_studio.create_image_captions("Dog", "Running in park")
        self.assertEqual(caption, "Dog — Running in park")

if __name__ == '__main__':
    unittest.main()
