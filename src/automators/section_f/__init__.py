"""
Section F: Image Automators
F1-F16: Image URL, filename, alt text, and caption automators for 4 image sets.
"""

from .image_automators import (
    ImageURLAutomator,
    ImageFilenameAutomator,
    ImageAltAutomator,
    ImageCaptionAutomator,
    AutomatorResult,
    AutomationLevel,
    create_image_url_automator,
    create_image_filename_automator,
    create_image_alt_automator,
    create_image_caption_automator,
)

__all__ = [
    # Core classes
    "ImageURLAutomator",
    "ImageFilenameAutomator",
    "ImageAltAutomator",
    "ImageCaptionAutomator",
    # Result types
    "AutomatorResult",
    "AutomationLevel",
    # Factory functions
    "create_image_url_automator",
    "create_image_filename_automator",
    "create_image_alt_automator",
    "create_image_caption_automator",
]
