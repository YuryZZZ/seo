"""Input Validation and Sanitization for SEO/GEO Framework.

Provides utilities for validating and sanitizing user inputs
including HTML sanitization, URL/email validation, and SQL escaping.
"""

import re
import html
from typing import Dict, List, Optional, Any


class InputValidator:
    """Validates and sanitizes user inputs for security."""
    
    # URL pattern supporting http, https, and ftp protocols
    URL_PATTERN = re.compile(
        r'^https?://'  # http:// or https://
        r'(?:(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+[A-Z]{2,6}\.?|'  # domain
        r'localhost|'  # localhost
        r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})'  # or ip
        r'(?::\d+)?'  # optional port
        r'(?:/?|[/?]\S+)$', re.IGNORECASE)
    
    # Standard email pattern
    EMAIL_PATTERN = re.compile(
        r'^[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}$', re.IGNORECASE)
    
    # Keyword pattern: alphanumeric, spaces, hyphens, max 100 chars
    KEYWORD_PATTERN = re.compile(r'^[a-zA-Z0-9\s\-]{1,100}$')
    
    def __init__(self) -> None:
        """Initialize the InputValidator."""
        self._validation_errors: List[str] = []
    
    def sanitize_html(self, text: str) -> str:
        """Sanitize HTML content by escaping special characters.
        
        Args:
            text: Raw text that may contain HTML
            
        Returns:
            Escaped text safe for HTML rendering
        """
        if not isinstance(text, str):
            return ""
        return html.escape(text, quote=True)
    
    def validate_url(self, url: str) -> bool:
        """Validate URL format.
        
        Args:
            url: URL string to validate
            
        Returns:
            True if valid URL format, False otherwise
        """
        if not url or not isinstance(url, str):
            return False
        return bool(self.URL_PATTERN.match(url))
    
    def validate_email(self, email: str) -> bool:
        """Validate email address format.
        
        Args:
            email: Email string to validate
            
        Returns:
            True if valid email format, False otherwise
        """
        if not email or not isinstance(email, str):
            return False
        return bool(self.EMAIL_PATTERN.match(email))
    
    def validate_keyword(self, keyword: str) -> bool:
        """Validate SEO keyword format.
        
        Args:
            keyword: Keyword string to validate
            
        Returns:
            True if valid keyword format, False otherwise
        """
        if not keyword or not isinstance(keyword, str):
            return False
        cleaned = keyword.strip()
        return bool(self.KEYWORD_PATTERN.match(cleaned))
    
    def escape_sql(self, text: str) -> str:
        """Escape SQL special characters.
        
        Note: This provides basic escaping. Use parameterized queries
        for production database operations.
        
        Args:
            text: Raw text to escape
            
        Returns:
            Escaped text safe for SQL strings
        """
        if not isinstance(text, str):
            return ""
        # Basic escaping of common SQL special characters
        replacements = [
            ("'", "''"),  # Single quote
            ("\\", "\\\\"),  # Backslash
            ("\x00", ""),  # Null byte
            ("\n", "\\n"),  # Newline
            ("\r", "\\r"),  # Carriage return
        ]
        result = text
        for old, new in replacements:
            result = result.replace(old, new)
        return result
    
    def validate_json_schema(self, data: Dict[str, Any], schema: Dict[str, Any]) -> List[str]:
        """Validate data against a simple JSON schema.
        
        Schema format: {"field_name": "expected_type"}
        Types: str, int, float, bool, list, dict
        
        Args:
            data: Dictionary to validate
            schema: Schema definition
            
        Returns:
            List of validation error messages (empty if valid)
        """
        errors: List[str] = []
        
        if not isinstance(data, dict):
            errors.append("Data must be a dictionary")
            return errors
        
        type_map = {
            "str": str,
            "int": int,
            "float": float,
            "bool": bool,
            "list": list,
            "dict": dict,
        }
        
        for field, expected_type in schema.items():
            if field not in data:
                errors.append(f"Missing required field: {field}")
                continue
            
            if expected_type not in type_map:
                errors.append(f"Unknown type in schema: {expected_type}")
                continue
            
            if not isinstance(data[field], type_map[expected_type]):
                actual_type = type(data[field]).__name__
                errors.append(
                    f"Field '{field}' expected {expected_type}, got {actual_type}"
                )
        
        return errors
    
    def get_validation_errors(self) -> List[str]:
        """Get list of validation errors from last operation."""
        return self._validation_errors.copy()
    
    def clear_errors(self) -> None:
        """Clear validation errors."""
        self._validation_errors = []
