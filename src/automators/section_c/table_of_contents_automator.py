"""
Table of Contents Automator (C1)
Extracts and generates hierarchical TOC from HTML content.
"""
import re
from typing import Dict, Any, List, Optional
from bs4 import BeautifulSoup

from ..base_automator import BaseAutomator, AutomatorResult


class TableOfContentsAutomator(BaseAutomator):
    """
    C1: Table of Contents Automator
    
    Extracts H2-H4 headings from HTML content and generates
    a hierarchical table of contents with anchor IDs.
    """
    
    def analyze(self, content: str, max_depth: int = 4) -> AutomatorResult:
        """
        Parse HTML content and extract hierarchical TOC.
        
        Args:
            content: HTML content to analyze
            max_depth: Maximum heading depth to include (2-4)
            
        Returns:
            AutomatorResult with toc_items, anchor_map, depth_used, total_items
        """
        if not content:
            return AutomatorResult(
                success=False,
                data={"toc_items": [], "anchor_map": {}, "depth_used": 0, "total_items": 0},
                recommendations=["No content provided for TOC analysis"]
            )
        
        try:
            soup = BeautifulSoup(content, 'html.parser')
            toc_items = []
            anchor_map = {}
            heading_tags = [f'h{i}' for i in range(2, min(max_depth + 1, 5))]
            
            headings = soup.find_all(heading_tags)
            
            for heading in headings:
                text = heading.get_text(strip=True)
                if not text:
                    continue
                
                # Generate anchor ID
                anchor_id = re.sub(r'[^\w\s-]', '', text).lower().replace(' ', '-')
                anchor_id = re.sub(r'-+', '-', anchor_id).strip('-')
                
                # Ensure unique anchor
                base_anchor = anchor_id
                counter = 1
                while anchor_id in anchor_map:
                    anchor_id = f"{base_anchor}-{counter}"
                    counter += 1
                
                level = int(heading.name[1])  # h2 -> 2, h3 -> 3, etc.
                
                toc_item = {
                    "text": text,
                    "level": level,
                    "anchor": anchor_id,
                    "tag": heading.name
                }
                toc_items.append(toc_item)
                anchor_map[anchor_id] = text
            
            depth_used = max([item["level"] for item in toc_items]) if toc_items else 0
            
            recommendations = []
            if len(toc_items) == 0:
                recommendations.append("No headings found. Add H2-H4 headings for better structure.")
            elif len(toc_items) < 3:
                recommendations.append("Consider adding more headings to improve content structure.")
            
            return AutomatorResult(
                success=True,
                data={
                    "toc_items": toc_items,
                    "anchor_map": anchor_map,
                    "depth_used": depth_used,
                    "total_items": len(toc_items)
                },
                recommendations=recommendations
            )
            
        except Exception as e:
            return AutomatorResult(
                success=False,
                data={"toc_items": [], "anchor_map": {}, "depth_used": 0, "total_items": 0},
                recommendations=[f"Error parsing content: {str(e)}"]
            )
