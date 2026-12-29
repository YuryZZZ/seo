import pytest
from src.media_studio import MediaStudio

class TestMediaStudioInit:
    def test_init_creates_instance(self):
        studio = MediaStudio()
        assert studio is not None

class TestImagePrompts:
    def test_generate_image_prompts_returns_list(self):
        studio = MediaStudio()
        prompts = studio.generate_image_prompts("SEO", count=3)
        assert isinstance(prompts, list)
        assert len(prompts) == 3
    
    def test_generate_image_prompts_includes_topic(self):
        studio = MediaStudio()
        prompts = studio.generate_image_prompts("Python Programming", count=1)
        assert "Python Programming" in prompts[0]
    
    def test_generate_image_prompts_includes_style(self):
        studio = MediaStudio()
        prompts = studio.generate_image_prompts("Test", count=1)
        assert any(word in prompts[0].lower() for word in ['photorealistic', 'digital', 'cinematic'])

class TestSEOFilenames:
    def test_create_seo_filenames_lowercase(self):
        studio = MediaStudio()
        filenames = studio.create_seo_filenames(["My Image Title"])
        assert filenames[0] == filenames[0].lower()
    
    def test_create_seo_filenames_hyphenated(self):
        studio = MediaStudio()
        filenames = studio.create_seo_filenames(["My Image Title"])
        assert "-" in filenames[0]
        assert " " not in filenames[0]
    
    def test_create_seo_filenames_adds_extension(self):
        studio = MediaStudio()
        filenames = studio.create_seo_filenames(["Test Image"], extension=".png")
        assert filenames[0].endswith(".png")
    
    def test_create_seo_filenames_normalizes_special_chars(self):
        studio = MediaStudio()
        filenames = studio.create_seo_filenames(["Image!@#$%Title"])
        assert "!" not in filenames[0]
        assert "@" not in filenames[0]

class TestAltText:
    def test_generate_alt_text_truncates_long(self):
        studio = MediaStudio()
        long_desc = "This is a very long description that exceeds the maximum character limit for alt text"
        result = studio.generate_alt_text(long_desc, max_chars=50)
        assert len(result) <= 53
    
    def test_generate_alt_text_removes_filler(self):
        studio = MediaStudio()
        result = studio.generate_alt_text("Picture of a sunset over mountains")
        assert not result.lower().startswith("picture of")
    
    def test_generate_alt_text_adds_period(self):
        studio = MediaStudio()
        result = studio.generate_alt_text("A beautiful sunset")
        assert result.endswith(".")

class TestSRTCaptions:
    def test_create_srt_captions_format(self):
        studio = MediaStudio()
        segments = ["Hello world", "Welcome to the video"]
        srt = studio.create_srt_captions(segments, segment_duration=3)
        assert "1" in srt
        assert "-->" in srt
        assert "Hello world" in srt
    
    def test_create_srt_captions_timestamps(self):
        studio = MediaStudio()
        segments = ["First", "Second", "Third"]
        srt = studio.create_srt_captions(segments, segment_duration=5)
        assert "00:00:00,000" in srt
        assert "00:00:05,000" in srt
        assert "00:00:10,000" in srt

class TestImageWidthValidation:
    def test_validate_image_width_passes_1200_plus(self):
        studio = MediaStudio()
        assert studio.validate_image_width(1200) == True
        assert studio.validate_image_width(1600) == True
    
    def test_validate_image_width_fails_below_1200(self):
        studio = MediaStudio()
        assert studio.validate_image_width(800) == False
        assert studio.validate_image_width(1199) == False

class TestVideoScript:
    def test_generate_video_script_returns_list(self):
        studio = MediaStudio()
        script = studio.generate_video_script("SEO", 60)
        assert isinstance(script, list)
        assert len(script) > 0
    
    def test_generate_video_script_scene_structure(self):
        studio = MediaStudio()
        script = studio.generate_video_script("Test", 60)
        for scene in script:
            assert "scene" in scene
            assert "text" in scene

class TestImageCaptions:
    def test_create_image_captions_combines(self):
        studio = MediaStudio()
        result = studio.create_image_captions("A sunset", "Photo by John")
        assert "A sunset" in result
        assert "Photo by John" in result
