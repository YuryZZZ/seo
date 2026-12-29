import os
import re
import logging
from typing import List, Dict, Union

logger = logging.getLogger(__name__)

class MediaStudio:
    """
    Media Studio module for the SEO/GEO framework.
    Handles generating media prompts, optimized file naming, captions, and SRT creation.
    """

    def __init__(self):
        # Configure logging if not already set
        if not logger.handlers:
            logging.basicConfig(level=logging.INFO)

    def generate_image_prompts(self, topic: str, count: int = 3) -> List[str]:
        """
        Generate descriptive AI image prompts for a given topic.
        
        Args:
            topic (str): The subject of the image.
            count (int): Number of prompts to generate.
            
        Returns:
            List[str]: A list of detailed, descriptive AI image prompts.
        """
        prompts = []
        styles = [
            "photorealistic, 8k resolution, highly detailed, dramatic lighting",
            "digital art, vibrant colors, trending on artstation, modern corporate style",
            "cinematic composition, soft studio lighting, professional photography"
        ]
        
        for i in range(count):
            style = styles[i % len(styles)]
            prompts.append(f"A high-quality, professional image representing {topic}. {style}.")
            
        return prompts

    def create_seo_filenames(self, descriptions: List[str], extension: str = ".jpg") -> List[str]:
        """
        Create lowercase, hyphenated SEO-friendly filenames.
        
        Args:
            descriptions (List[str]): Natural language descriptions of the images.
            extension (str): The file extension to append (e.g., '.jpg', '.png').
            
        Returns:
            List[str]: Formatted filenames.
        """
        filenames = []
        for desc in descriptions:
            # Convert to lowercase and replace non-alphanumeric chars with hyphens
            clean_name = re.sub(r'[^a-z0-9]+', '-', desc.lower()).strip('-')
            
            # Ensure extension starts with a dot
            ext = extension if extension.startswith('.') else f".{extension}"
            filenames.append(f"{clean_name}{ext}")
            
        return filenames

    def generate_alt_text(self, description: str, max_chars: int = 125) -> str:
        """
        Generate descriptive alt text, avoiding keyword stuffing, 
        capped at a recommended optimal length (typically 125 chars for screen readers).
        
        Args:
            description (str): Raw description of the image.
            max_chars (int): Maximum characters allowed.
            
        Returns:
            str: Optimized alt text.
        """
        # Clean up whitespace and unnecessary filler words
        clean_text = re.sub(r'\s+', ' ', description.strip())
        filler_words = ['picture of', 'image of', 'photo of']
        for filler in filler_words:
            if clean_text.lower().startswith(filler):
                clean_text = clean_text[len(filler):].strip()

        # Truncate to max_chars without breaking words if possible
        if len(clean_text) > max_chars:
            truncated = clean_text[:max_chars]
            # Try to cut at the last space to avoid broken words
            if ' ' in truncated:
                clean_text = truncated.rsplit(' ', 1)[0]
            else:
                clean_text = truncated
                
        # Ensure it ends with a period for screen readers
        if clean_text and not clean_text.endswith('.'):
            clean_text += '.'
            
        return clean_text

    def create_srt_captions(self, text_segments: List[str], segment_duration: int = 3) -> str:
        """
        Create a valid SRT format string with timestamps for a video.
        
        Args:
            text_segments (List[str]): List of dialogue or script segments.
            segment_duration (int): Duration for each segment in seconds.
            
        Returns:
            str: Formatted SRT content.
        """
        srt_lines = []
        current_seconds = 0
        
        def format_timestamp(seconds: int) -> str:
            hours = seconds // 3600
            minutes = (seconds % 3600) // 60
            secs = seconds % 60
            return f"{hours:02d}:{minutes:02d}:{secs:02d},000"

        for i, segment in enumerate(text_segments, start=1):
            start_time = format_timestamp(current_seconds)
            current_seconds += segment_duration
            end_time = format_timestamp(current_seconds)
            
            srt_lines.append(str(i))
            srt_lines.append(f"{start_time} --> {end_time}")
            srt_lines.append(segment.strip())
            srt_lines.append("") # Blank line separates subtitle entries
            
        return "\n".join(srt_lines)

    def validate_image_width(self, width: int) -> bool:
        """
        Validate image dimensions. 
        Google Discover recommends large images to be at least 1200px wide.
        
        Args:
            width (int): Pixel width of the image.
            
        Returns:
            bool: True if width is >= 1200px, False otherwise.
        """
        is_valid = width >= 1200
        if not is_valid:
            logger.warning(f"Image width ({width}px) is below the 1200px threshold for Google Discover optimization.")
        return is_valid

    def generate_video_script(self, topic: str, duration_seconds: int = 60) -> List[Dict[str, str]]:
        """
        Generate text segments for an AI video.
        
        Args:
            topic (str): The video's primary topic.
            duration_seconds (int): Target duration of the video.
            
        Returns:
            List[Dict[str, str]]: A list of scenes with their corresponding narrative text.
        """
        # A simple template generating a basic narrative arc
        script = [
            {"scene": "Hook", "text": f"Are you maximizing the potential of {topic}?"},
            {"scene": "Introduction", "text": f"Today we dive deep into the core strategies behind {topic}."},
            {"scene": "Body", "text": "Understanding the metrics and user intent is crucial for success."},
            {"scene": "Call to Action", "text": "Apply these insights today and watch your engagement grow. Like and subscribe!"}
        ]
        return script

    def create_image_captions(self, description: str, context: str) -> str:
        """
        Create a narrative context/caption to be placed below the image in the content body.
        
        Args:
            description (str): Basic description of the image.
            context (str): The surrounding article context or narrative connection.
            
        Returns:
            str: A rich caption string.
        """
        return f"{description} — {context}"

    def detect_image_objects(self, image_path: str) -> List[str]:
        """
        Simulate detecting objects/labels via Vision API.
        In a production environment, this would integrate with Google Cloud Vision API 
        or AWS Rekognition to extract entities for schema markup and tagging.
        
        Args:
            image_path (str): File path to the image to analyze.
            
        Returns:
            List[str]: Mocked Vision API labels based on the filename.
        """
        logger.info(f"Analyzing image {image_path} for semantic objects...")
        filename = os.basename(image_path).lower()
        
        # Mock detection logic based on filename keywords
        labels = ["person", "technology", "document"] # Defaults
        if "nature" in filename or "landscape" in filename:
            labels = ["tree", "sky", "outdoor scenery", "environment"]
        elif "office" in filename or "corporate" in filename:
            labels = ["desk", "computer", "office chair", "business professional"]
        elif "data" in filename or "chart" in filename:
            labels = ["graph", "data visualization", "statistics", "analytics"]
            
        return labels

if __name__ == "__main__":
    # Quick test of the module
    studio = MediaStudio()
    print("SEO Filenames:", studio.create_seo_filenames(["Beautiful Sunset Over the Ocean", "DATA Analytics CHART 2026"]))
    print("Alt Text:", studio.generate_alt_text("A picture of a very long description that goes on and on and on and eventually hits the one hundred and twenty five character limit perfectly.", 125))
    print("Discover Validation (800px):", studio.validate_image_width(800))
    print("Discover Validation (1600px):", studio.validate_image_width(1600))
    print("SRT Example:\n" + studio.create_srt_captions(["Hook for the video", "Body segment", "Call to Action"], 4))
