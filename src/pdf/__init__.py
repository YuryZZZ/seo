"""PDF Accessibility module for SEO/GEO Framework.
Provides PDF accessibility validation and compliance checking.
"""
from .accessibility_validator import PDFAccessibilityValidator, PDFAccessibilityIssue

__all__ = [
    "PDFAccessibilityValidator",
    "PDFAccessibilityIssue",
]
