"""
Image processing utilities for the SEO/GEO Framework.

Provides functions for image analysis, metadata extraction, and SEO-friendly
image handling.
"""

import re
import os
from pathlib import Path
from typing import Union, Dict, List, Optional
from collections import Counter

try:
    from PIL import Image

    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False
    Image = None


def slugify(text: str) -> str:
    """
    Convert text to a URL-safe slug for filenames.

    Args:
        text: Input text to convert

    Returns:
        URL-safe slug string

    Examples:
        >>> slugify("My Awesome Image!")
        'my-awesome-image'
        >>> slugify("Product Photo (2024)")
        'product-photo-2024'
    """
    if not text:
        return ""

    # Convert to lowercase
    text = text.lower()

    # Replace spaces and special characters with hyphens
    text = re.sub(r"[^\w\s-]", "", text)  # Remove non-word, non-space, non-hyphen chars
    text = re.sub(r"[-\s]+", "-", text)  # Replace spaces and multiple hyphens with single hyphen

    # Remove leading/trailing hyphens
    text = text.strip("-")

    return text


def get_dominant_colors(image_path: Union[str, Path], num_colors: int = 3) -> List[str]:
    """
    Extract dominant colors from an image using PIL/Pillow.

    Args:
        image_path: Path to the image file
        num_colors: Number of dominant colors to extract (default: 3)

    Returns:
        List of hex color strings like ["#FF5733", "#33FF57"]

    Raises:
        ImportError: If PIL/Pillow is not installed
        FileNotFoundError: If image file doesn't exist
        ValueError: If image cannot be processed
    """
    if not PIL_AVAILABLE:
        raise ImportError(
            "PIL/Pillow is required for image processing. Install with: pip install Pillow"
        )

    image_path = Path(image_path)
    if not image_path.exists():
        raise FileNotFoundError(f"Image file not found: {image_path}")

    try:
        with Image.open(image_path) as img:
            # Convert to RGB if necessary
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")

            # Resize for faster processing (max 100x100)
            img.thumbnail((100, 100))

            # Get pixel data
            pixels = list(img.getdata())

            # Simple color quantization: round colors to nearest 32 levels
            quantized = []
            for r, g, b in pixels:
                # Round to nearest 32 to reduce color space
                r_q = (r // 32) * 32
                g_q = (g // 32) * 32
                g_q = (g // 32) * 32
                b_q = (b // 32) * 32
                quantized.append((r_q, g_q, b_q))

            # Count color frequencies
            color_counts = Counter(quantized)

            # Get most common colors
            most_common = color_counts.most_common(num_colors)

            # Convert to hex strings
            hex_colors = []
            for (r, g, b), _ in most_common:
                hex_color = f"#{r:02x}{g:02x}{b:02x}".upper()
                hex_colors.append(hex_color)

            return hex_colors

    except Exception as e:
        raise ValueError(f"Failed to process image: {e}")


def calculate_aspect_ratio(width: int, height: int) -> str:
    """
    Calculate and return common aspect ratio name.

    Args:
        width: Image width in pixels
        height: Image height in pixels

    Returns:
        Aspect ratio name like "16:9", "4:3", "1:1", "2:3" or "custom"

    Examples:
        >>> calculate_aspect_ratio(1920, 1080)
        '16:9'
        >>> calculate_aspect_ratio(800, 600)
        '4:3'
        >>> calculate_aspect_ratio(500, 500)
        '1:1'
    """
    if width <= 0 or height <= 0:
        return "invalid"

    # Common aspect ratios with tolerance
    common_ratios = {
        (1, 1): "1:1",  # Square
        (4, 3): "4:3",  # Standard
        (3, 2): "3:2",  # 35mm film
        (16, 9): "16:9",  # Widescreen
        (16, 10): "16:10",  # Widescreen (alternative)
        (21, 9): "21:9",  # Ultrawide
        (2, 3): "2:3",  # Portrait
        (3, 4): "3:4",  # Portrait
        (9, 16): "9:16",  # Mobile portrait
    }

    # Calculate greatest common divisor
    def gcd(a, b):
        while b:
            a, b = b, a % b
        return a

    divisor = gcd(width, height)
    simplified = (width // divisor, height // divisor)

    # Check against common ratios with some tolerance
    for (ratio_w, ratio_h), name in common_ratios.items():
        # Allow small variations (within 5%)
        if (
            abs(simplified[0] / ratio_w - simplified[1] / ratio_h) < 0.05
            or abs(width / height - ratio_w / ratio_h) < 0.05
        ):
            return name

    # If no common ratio matches, return custom
    return f"{simplified[0]}:{simplified[1]}"


def estimate_alt_text(topic: str, style: str = "illustration") -> str:
    """
    Generate SEO-friendly alt text from topic and style.

    Args:
        topic: Main subject of the image
        style: Image style/type (e.g., "illustration", "photo", "diagram", "screenshot")

    Returns:
        Descriptive alt text string

    Examples:
        >>> estimate_alt_text("mountain landscape", "photo")
        'Photo of mountain landscape'
        >>> estimate_alt_text("data flow", "diagram")
        'Diagram showing data flow'
    """
    if not topic:
        return ""

    # Clean and capitalize topic
    topic = topic.strip()
    if topic:
        topic = topic[0].upper() + topic[1:]

    # Style mappings
    style_prefixes = {
        "illustration": "Illustration of",
        "photo": "Photo of",
        "photograph": "Photograph of",
        "picture": "Picture of",
        "image": "Image of",
        "diagram": "Diagram showing",
        "chart": "Chart showing",
        "graph": "Graph showing",
        "screenshot": "Screenshot of",
        "infographic": "Infographic about",
        "painting": "Painting of",
        "drawing": "Drawing of",
        "sketch": "Sketch of",
        "logo": "Logo for",
        "icon": "Icon representing",
    }

    prefix = style_prefixes.get(style.lower(), f"{style.title()} of")

    # Construct alt text
    alt_text = f"{prefix} {topic}"

    # Add context for better SEO
    if style.lower() in ["photo", "photograph", "picture"]:
        alt_text += " with detailed view"
    elif style.lower() in ["diagram", "chart", "graph"]:
        alt_text += " with labeled components"

    return alt_text


def generate_srcset(image_paths: Dict[str, str]) -> str:
    """
    Generate HTML srcset attribute value from image paths.

    Args:
        image_paths: Dictionary mapping size names to relative paths
            Format: {size_name: relative_path}
            Example: {"large": "img-large.webp", "medium": "img-medium.webp"}

    Returns:
        HTML srcset attribute value
        Example: "img-large.webp 1472w, img-medium.webp 768w, img-thumb.webp 300w"

    Examples:
        >>> paths = {"large": "hero-large.webp", "medium": "hero-medium.webp"}
        >>> generate_srcset(paths)
        'hero-large.webp 1472w, hero-medium.webp 768w'
    """
    if not image_paths:
        return ""

    # Default width mappings for common size names
    default_widths = {
        "thumb": 300,
        "small": 480,
        "medium": 768,
        "large": 1024,
        "xlarge": 1280,
        "xxlarge": 1472,
        "xxxlarge": 1920,
        "mobile": 375,
        "tablet": 768,
        "desktop": 1024,
        "retina": 2048,
    }

    srcset_parts = []

    for size_name, path in image_paths.items():
        # Get width for this size
        width = default_widths.get(size_name.lower())

        if width:
            srcset_parts.append(f"{path} {width}w")
        else:
            # Try to extract width from size name (e.g., "w800" -> 800)
            match = re.search(r"(\d+)", size_name)
            if match:
                width = int(match.group(1))
                srcset_parts.append(f"{path} {width}w")
            else:
                # Fallback: use size name as-is
                srcset_parts.append(path)

    return ", ".join(srcset_parts)


def get_image_metadata(image_path: Union[str, Path]) -> Dict:
    """
    Extract comprehensive metadata from an image file.

    Args:
        image_path: Path to the image file

    Returns:
        Dictionary with image metadata including:
        - width: Image width in pixels
        - height: Image height in pixels
        - format: Image format (JPEG, PNG, WEBP, etc.)
        - size_bytes: File size in bytes
        - aspect_ratio: Aspect ratio name
        - dominant_colors: List of dominant hex colors (max 3)
        - filename: Original filename
        - path: Full path to image

    Raises:
        ImportError: If PIL/Pillow is not installed
        FileNotFoundError: If image file doesn't exist
        ValueError: If image cannot be processed
    """
    if not PIL_AVAILABLE:
        raise ImportError(
            "PIL/Pillow is required for image processing. Install with: pip install Pillow"
        )

    image_path = Path(image_path)
    if not image_path.exists():
        raise FileNotFoundError(f"Image file not found: {image_path}")

    try:
        # Get file stats
        file_stats = image_path.stat()

        with Image.open(image_path) as img:
            # Basic image info
            width, height = img.size
            format_name = img.format or "unknown"

            # Calculate aspect ratio
            aspect_ratio = calculate_aspect_ratio(width, height)

            # Get dominant colors (max 3)
            dominant_colors = []
            try:
                dominant_colors = get_dominant_colors(image_path, num_colors=3)
            except Exception:
                # If color extraction fails, continue without colors
                pass

            # Build metadata dictionary
            metadata = {
                "width": width,
                "height": height,
                "format": format_name,
                "size_bytes": file_stats.st_size,
                "aspect_ratio": aspect_ratio,
                "dominant_colors": dominant_colors,
                "filename": image_path.name,
                "path": str(image_path.absolute()),
                "file_modified": file_stats.st_mtime,
            }

            # Add EXIF data if available
            try:
                exif_data = img._getexif()
                if exif_data:
                    metadata["exif"] = exif_data
            except Exception:
                # EXIF data not available or not readable
                pass

            return metadata

    except Exception as e:
        raise ValueError(f"Failed to extract image metadata: {e}")


# Optional: Helper function for bulk processing
def process_image_directory(
    directory_path: Union[str, Path], extensions: List[str] = None
) -> List[Dict]:
    """
    Process all images in a directory and extract metadata.

    Args:
        directory_path: Path to directory containing images
        extensions: List of file extensions to process (default: ['.jpg', '.jpeg', '.png', '.webp', '.gif'])

    Returns:
        List of metadata dictionaries for each image
    """
    if extensions is None:
        extensions = [".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tiff"]

    directory_path = Path(directory_path)
    if not directory_path.is_dir():
        raise ValueError(f"Not a directory: {directory_path}")

    results = []

    for ext in extensions:
        for image_file in directory_path.glob(f"*{ext}"):
            try:
                metadata = get_image_metadata(image_file)
                results.append(metadata)
            except Exception as e:
                # Log error but continue with other files
                print(f"Error processing {image_file}: {e}")

    return results
