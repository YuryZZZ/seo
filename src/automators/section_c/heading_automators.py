from typing import Dict
from ..base_automator import BaseAutomator
import re


class H1Automator(BaseAutomator):
    COLUMN_NAME = "h1_tag"
    
    def run(self, context: Dict) -> Dict:
        title = context.get("post_title", "")
        # Generate H1 from title, ensure only 1 per page
        h1 = title[:60] if len(title) > 60 else title
        return {"success": True, self.COLUMN_NAME: h1, "count": 1}
    
    def validate(self, value: str) -> tuple:
        if not value:
            return False, "H1 tag is required"
        if len(value) > 70:
            return False, "H1 too long (max 70 chars)"
        return True, ""


class H2CountAutomator(BaseAutomator):
    COLUMN_NAME = "h2_tags_count"
    
    def run(self, context: Dict) -> Dict:
        content = context.get("post_content", "")
        count = len(re.findall(r'<h2[^>]*>', content, re.I))
        word_count = len(content.split())
        recommended = max(3, min(10, word_count // 200))
        return {"success": True, self.COLUMN_NAME: count, "recommended": recommended}


class H3CountAutomator(BaseAutomator):
    COLUMN_NAME = "h3_tags_count"
    
    def run(self, context: Dict) -> Dict:
        content = context.get("post_content", "")
        count = len(re.findall(r'<h3[^>]*>', content, re.I))
        return {"success": True, self.COLUMN_NAME: count}
