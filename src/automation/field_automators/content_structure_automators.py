"""
Content Structure Automators
BLUF and Table of Contents automators for content structure fields.
Each automator follows BaseAutomator interface.
"""

import re
from typing import List, Dict, Any
from .base_automator import BaseAutomator, AutomatorResult


class BLUFAutomator(BaseAutomator):
    """
    Bottom Line Up Front automator.
    Extracts the first 60 words from content to create a BLUF paragraph.
    """
    
    def __init__(self):
        super().__init__()
        self.name = "BLUFAutomator"
    
    def automate(self, data: dict) -> AutomatorResult:
        """
        Generate BLUF from content.
        
        Args:
            data: Dictionary containing 'content' key with text content
            
        Returns:
            AutomatorResult with bluf text and word count
        """
        content = data.get("content", "")
        if not content:
            return AutomatorResult(
                success=False,
                data={},
                errors=["No content provided for BLUF generation"]
            )
        
        # Split into words and take first 60
        words = content.split()
        bluf_words = words[:60]
        bluf = ' '.join(bluf_words)
        
        return AutomatorResult(
            success=True,
            data={
                "bluf": bluf,
                "word_count": len(bluf_words)
            }
        )


class TableOfContentsAutomator(BaseAutomator):
    """
    Table of Contents automator.
    Extracts H2 and H3 headings from HTML content.
    """
    
    def __init__(self):
        super().__init__()
        self.name = "TableOfContentsAutomator"
    
    def automate(self, data: dict) -> AutomatorResult:
        """
        Extract headings for table of contents.
        
        Args:
            data: Dictionary containing 'content' key with HTML content
            
        Returns:
            AutomatorResult with list of headings
        """
        content = data.get("content", "")
        if not content:
            return AutomatorResult(
                success=False,
                data={},
                errors=["No content provided for TOC generation"]
            )
        
        headings = []
        # Match H2 and H3 tags and extract their content
        pattern = r'<h([23])[^>]*>(.*?)</h\1>'
        
        for match in re.finditer(pattern, content, re.IGNORECASE | re.DOTALL):
            level = int(match.group(1))
            heading_text = re.sub(r'<[^>]+>', '', match.group(2)).strip()
            if heading_text:
                headings.append({
                    "level": level,
                    "text": heading_text
                })
        
        return AutomatorResult(
            success=True,
            data={"headings": headings, "count": len(headings)}
        )
