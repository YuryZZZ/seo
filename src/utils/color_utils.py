"""Color utility functions for WCAG contrast calculations."""
from typing import Tuple


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    """Convert hex color string to RGB tuple.
    
    Args:
        hex_color: Hex color string (e.g., '#ffffff' or 'ffffff')
        
    Returns:
        Tuple of (r, g, b) values (0-255)
    """
    hex_color = hex_color.lstrip('#')
    return tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))


def rgb_to_hex(r: int, g: int, b: int) -> str:
    """Convert RGB values to hex color string.
    
    Args:
        r: Red value (0-255)
        g: Green value (0-255)
        b: Blue value (0-255)
        
    Returns:
        Hex color string (e.g., '#ffffff')
    """
    return f'#{r:02x}{g:02x}{b:02x}'


def calculate_relative_luminance(r: int, g: int, b: int) -> float:
    """Calculate relative luminance per WCAG 2.1 specification.
    
    Uses sRGB gamma correction formula from WCAG 2.1.
    
    Args:
        r: Red value (0-255)
        g: Green value (0-255)
        b: Blue value (0-255)
        
    Returns:
        Relative luminance value (0.0-1.0)
    """
    def adjust(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    
    return 0.2126 * adjust(r) + 0.7152 * adjust(g) + 0.0722 * adjust(b)


def calculate_contrast_ratio(lum1: float, lum2: float) -> float:
    """Calculate contrast ratio between two luminance values.
    
    WCAG formula: (L1 + 0.05) / (L2 + 0.05) where L1 >= L2
    
    Args:
        lum1: First luminance value
        lum2: Second luminance value
        
    Returns:
        Contrast ratio (1:1 to 21:1)
    """
    lighter = max(lum1, lum2)
    darker = min(lum1, lum2)
    return (lighter + 0.05) / (darker + 0.05)


def get_wcag_requirements(level: str = 'AA', font_size: float = 16, bold: bool = False) -> float:
    """Get required contrast ratio based on WCAG level and text properties.
    
    WCAG 2.1 requirements:
    - AA: 4.5:1 for normal text, 3:1 for large text
    - AAA: 7:1 for normal text, 4.5:1 for large text
    
    Large text is defined as:
    - 18pt (24px) or larger
    - 14pt (18.67px) bold or larger
    
    Args:
        level: WCAG level ('AA' or 'AAA')
        font_size: Font size in pixels
        bold: Whether text is bold
        
    Returns:
        Required minimum contrast ratio
    """
    # Determine if text is "large" per WCAG definition
    is_large = font_size >= 18 or (font_size >= 14 and bold)
    
    if level.upper() == 'AAA':
        return 4.5 if is_large else 7.0
    else:  # AA (default)
        return 3.0 if is_large else 4.5
