from typing import Dict
from ..base_automator import BaseAutomator


class KeywordDensityAutomator(BaseAutomator):
    COLUMN_NAME = "keyword_density"
    
    def run(self, context: Dict) -> Dict:
        content = context.get("post_content", "")
        keyword = context.get("focus_keyword", "")
        words = content.lower().split()
        keyword_count = content.lower().count(keyword.lower())
        density = keyword_count / len(words) if words else 0
        return {"success": True, self.COLUMN_NAME: round(density, 4), "optimal": 0.01 <= density <= 0.03}


class LSIKeywordsAutomator(BaseAutomator):
    COLUMN_NAME = "lsi_keywords"
    
    def run(self, context: Dict) -> Dict:
        content = context.get("post_content", "")
        # Extract potential LSI keywords (nouns, adjectives)
        # Mock implementation - would use NLP in production
        words = set(w.lower() for w in content.split() if len(w) > 4)
        return {"success": True, self.COLUMN_NAME: list(words)[:10]}
