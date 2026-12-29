"""Color Contrast Validator for WCAG 2.1 AA/AAA compliance."""
from typing import Dict, Any, List, Tuple, Optional
from dataclasses import dataclass
import logging

from src.utils.color_utils import (
    hex_to_rgb,
    calculate_relative_luminance,
    calculate_contrast_ratio,
    get_wcag_requirements,
)

logger = logging.getLogger(__name__)


@dataclass
class ContrastResult:
    """Result of a contrast check operation."""
    foreground: str
    background: str
    ratio: float
    required_ratio: float
    is_compliant: bool
    level: str
    font_size: float
    bold: bool
    difference: float  # ratio - required_ratio


class ColorContrastValidator:
    """Validator for WCAG 2.1 color contrast compliance.
    
    Validates foreground/background color combinations against
    WCAG 2.1 AA and AAA contrast requirements.
    
    Example:
        validator = ColorContrastValidator()
        result = validator.validate('#000000', '#ffffff', level='AA')
        print(f'Contrast: {result.ratio}:1, Compliant: {result.is_compliant}')
    """
    
    def __init__(self, default_level: str = 'AA', default_font_size: float = 16):
        """Initialize the validator.
        
        Args:
            default_level: Default WCAG level ('AA' or 'AAA')
            default_font_size: Default font size in pixels
        """
        self.default_level = default_level
        self.default_font_size = default_font_size
    
    def check_contrast_ratio(self, foreground: str, background: str) -> float:
        """Calculate the contrast ratio between two colors.
        
        Args:
            foreground: Foreground color in hex (e.g., '#000000')
            background: Background color in hex (e.g., '#ffffff')
            
        Returns:
            Contrast ratio (1.0 to 21.0)
        """
        fg_rgb = hex_to_rgb(foreground)
        bg_rgb = hex_to_rgb(background)
        
        fg_lum = calculate_relative_luminance(*fg_rgb)
        bg_lum = calculate_relative_luminance(*bg_rgb)
        
        return calculate_contrast_ratio(fg_lum, bg_lum)
    
    def is_wcag_compliant(
        self,
        foreground: str,
        background: str,
        level: str = 'AA',
        font_size: float = 16,
        bold: bool = False
    ) -> bool:
        """Check if color combination meets WCAG requirements.
        
        Args:
            foreground: Foreground color in hex
            background: Background color in hex
            level: WCAG level ('AA' or 'AAA')
            font_size: Font size in pixels
            bold: Whether text is bold
            
        Returns:
            True if compliant, False otherwise
        """
        ratio = self.check_contrast_ratio(foreground, background)
        required = get_wcag_requirements(level, font_size, bold)
        return ratio >= required
    
    def validate(
        self,
        foreground: str,
        background: str,
        level: str = None,
        font_size: float = None,
        bold: bool = False
    ) -> ContrastResult:
        """Validate a color combination and return detailed result.
        
        Args:
            foreground: Foreground color in hex
            background: Background color in hex
            level: WCAG level (uses default if not specified)
            font_size: Font size in pixels (uses default if not specified)
            bold: Whether text is bold
            
        Returns:
            ContrastResult with detailed validation information
        """
        level = level or self.default_level
        font_size = font_size or self.default_font_size
        
        ratio = self.check_contrast_ratio(foreground, background)
        required = get_wcag_requirements(level, font_size, bold)
        is_compliant = ratio >= required
        
        return ContrastResult(
            foreground=foreground,
            background=background,
            ratio=ratio,
            required_ratio=required,
            is_compliant=is_compliant,
            level=level,
            font_size=font_size,
            bold=bold,
            difference=ratio - required
        )
    
    def validate_batch(
        self,
        color_pairs: List[Dict[str, Any]],
        level: str = 'AA'
    ) -> List[ContrastResult]:
        """Validate multiple color combinations.
        
        Args:
            color_pairs: List of dicts with 'foreground', 'background',
                        and optional 'font_size', 'bold' keys
            level: WCAG level for all checks
            
        Returns:
            List of ContrastResult objects
        """
        results = []
        for pair in color_pairs:
            result = self.validate(
                foreground=pair['foreground'],
                background=pair['background'],
                level=level,
                font_size=pair.get('font_size', self.default_font_size),
                bold=pair.get('bold', False)
            )
            results.append(result)
        return results
    
    def get_compliance_report(
        self,
        results: List[ContrastResult]
    ) -> Dict[str, Any]:
        """Generate a summary report from validation results.
        
        Args:
            results: List of ContrastResult objects
            
        Returns:
            Dict with summary statistics and details
        """
        total = len(results)
        compliant = sum(1 for r in results if r.is_compliant)
        non_compliant = total - compliant
        
        failing = [
            {
                'foreground': r.foreground,
                'background': r.background,
                'ratio': round(r.ratio, 2),
                'required': r.required_ratio,
                'difference': round(r.difference, 2)
            }
            for r in results if not r.is_compliant
        ]
        
        return {
            'total_checks': total,
            'compliant': compliant,
            'non_compliant': non_compliant,
            'compliance_rate': round(compliant / total * 100, 1) if total > 0 else 0,
            'failing_pairs': failing
        }
    
    def suggest_fix(
        self,
        foreground: str,
        background: str,
        level: str = 'AA',
        font_size: float = 16,
        bold: bool = False
    ) -> Dict[str, Any]:
        """Suggest color adjustments to meet WCAG requirements.
        
        Args:
            foreground: Current foreground color in hex
            background: Current background color in hex
            level: Target WCAG level
            font_size: Font size in pixels
            bold: Whether text is bold
            
        Returns:
            Dict with suggested colors and adjustments
        """
        result = self.validate(foreground, background, level, font_size, bold)
        
        if result.is_compliant:
            return {
                'is_compliant': True,
                'current_ratio': round(result.ratio, 2),
                'suggestion': None
            }
        
        required = result.required_ratio
        current_ratio = result.ratio
        
        # Determine if we should darken foreground or suggest alternatives
        fg_rgb = hex_to_rgb(foreground)
        bg_rgb = hex_to_rgb(background)
        fg_lum = calculate_relative_luminance(*fg_rgb)
        bg_lum = calculate_relative_luminance(*bg_rgb)
        
        suggestions = []
        
        # Suggest darker foreground if foreground is lighter
        if fg_lum > bg_lum:
            # Try black foreground
            black_ratio = self.check_contrast_ratio('#000000', background)
            if black_ratio >= required:
                suggestions.append({
                    'type': 'foreground',
                    'current': foreground,
                    'suggested': '#000000',
                    'new_ratio': round(black_ratio, 2)
                })
        else:
            # Try white foreground
            white_ratio = self.check_contrast_ratio('#ffffff', background)
            if white_ratio >= required:
                suggestions.append({
                    'type': 'foreground',
                    'current': foreground,
                    'suggested': '#ffffff',
                    'new_ratio': round(white_ratio, 2)
                })
        
        return {
            'is_compliant': False,
            'current_ratio': round(current_ratio, 2),
            'required_ratio': required,
            'deficit': round(required - current_ratio, 2),
            'suggestions': suggestions
        }
