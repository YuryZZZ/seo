from typing import Dict
from ..base_automator import BaseAutomator


class ContentLengthAutomator(BaseAutomator):
    COLUMN_NAME = "content_length"
    
    def run(self, context: Dict) -> Dict:
        content = context.get("post_content", "")
        return {"success": True, self.COLUMN_NAME: len(content)}


class ReadabilityAutomator(BaseAutomator):
    COLUMN_NAME = "readability_score"
    
    def run(self, context: Dict) -> Dict:
        content = context.get("post_content", "")
        # Flesch-Kincaid Grade Level
        score = self._calculate_flesch_kincaid(content)
        return {"success": True, self.COLUMN_NAME: score, "optimal": 7 <= score <= 9}
    
    def _calculate_flesch_kincaid(self, text: str) -> float:
        # Simplified FK calculation
        words = len(text.split())
        sentences = text.count('.') + text.count('!') + text.count('?')
        syllables = sum(self._count_syllables(w) for w in text.split())
        if sentences == 0 or words == 0:
            return 0
        return 0.39 * (words/sentences) + 11.8 * (syllables/words) - 15.59


class WordCountAutomator(BaseAutomator):
    COLUMN_NAME = "word_count"
    
    def run(self, context: Dict) -> Dict:
        content = context.get("post_content", "")
        count = len(content.split())
        is_cornerstone = context.get("is_cornerstone", False)
        min_words = 1000 if is_cornerstone else 300
        return {"success": True, self.COLUMN_NAME: count, "meets_minimum": count >= min_words}
