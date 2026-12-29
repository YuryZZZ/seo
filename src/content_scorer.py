import re
import math
from typing import List, Dict, Any, Set

class ContentScorer:
    """
    Module for scoring SEO content based on various quality metrics.
    """

    def __init__(self):
        self.scores: Dict[str, float] = {}
        self.suggestions: List[str] = []

    def _count_syllables(self, word: str) -> int:
        word = word.lower()
        count = 0
        vowels = "aeiouy"
        if word == "":
            return 0
        if word[0] in vowels:
            count += 1
        for index in range(1, len(word)):
            if word[index] in vowels and word[index - 1] not in vowels:
                count += 1
        if word.endswith("e"):
            count -= 1
        if count == 0:
            count += 1
        return count

    def calculate_readability_score(self, text: str) -> float:
        """
        Calculates the Flesch Reading Ease score.
        Formula: 206.835 - 1.015 * (total_words / total_sentences) - 84.6 * (total_syllables / total_words)
        Returns a score typically between 0 and 100.
        """
        words = re.findall(r'\b\w+\b', text)
        sentences = [s for s in re.split(r'[.!?]+', text) if s.strip()]
        
        word_count = len(words)
        sentence_count = len(sentences)
        
        if word_count == 0 or sentence_count == 0:
            self.scores['readability'] = 0.0
            return 0.0
            
        syllable_count = sum(self._count_syllables(w) for w in words)
        
        score = 206.835 - 1.015 * (word_count / sentence_count) - 84.6 * (syllable_count / word_count)
        
        # Clamp between 0 and 100 for normalization
        final_score = max(0.0, min(100.0, score))
        self.scores['readability'] = final_score
        return final_score

    def calculate_seo_score(self, content: str, keywords: List[str]) -> float:
        """
        Calculates a 0-100 SEO score based on keyword presence and density.
        """
        content_lower = content.lower()
        words = re.findall(r'\b\w+\b', content_lower)
        word_count = len(words)
        
        if word_count == 0 or not keywords:
            self.scores['seo'] = 0.0
            return 0.0

        score = 0.0
        found_keywords = 0
        
        for kw in keywords:
            kw_lower = kw.lower()
            count = content_lower.count(kw_lower)
            
            if count > 0:
                found_keywords += 1
                density = count / word_count
                
                # Evaluate density
                if 0.005 <= density <= 0.025: # Optimal 0.5% - 2.5%
                    score += 20
                elif density > 0.03: # Keyword stuffing
                    score -= 10
                    self.suggestions.append(f"Keyword stuffing detected for '{kw}'. Reduce frequency.")
                else: # Under-optimized but present
                    score += 10
                    
        # Base score on how many of the target keywords are actually used
        coverage_score = (found_keywords / len(keywords)) * 40
        
        total = min(100.0, max(0.0, coverage_score + score))
        self.scores['seo'] = total
        return total

    def calculate_content_depth(self, content: str) -> int:
        """
        Calculates content depth on a 1-3 scale based on length and structure.
        3 = Comprehensive, 2 = Standard, 1 = Thin
        """
        word_count = len(re.findall(r'\b\w+\b', content))
        headings = len(re.findall(r'(?m)^#{2,4}\s', content))
        
        if word_count > 1500 and headings >= 5:
            depth = 3
        elif word_count > 600 and headings >= 2:
            depth = 2
        else:
            depth = 1
            
        self.scores['depth'] = depth
        return depth

    def calculate_scannability(self, content: str) -> int:
        """
        Calculates scannability on a 1-3 scale.
        Evaluates paragraph length, lists, and bolding.
        """
        paragraphs = [p for p in re.split(r'\n\s*\n', content) if p.strip()]
        if not paragraphs:
            return 1
            
        long_paragraphs = sum(1 for p in paragraphs if len(re.findall(r'\b\w+\b', p)) > 80)
        lists = len(re.findall(r'(?m)^[-*]\s', content))
        bolds = len(re.findall(r'\*\*.*?\*\*', content))
        
        score = 3
        if long_paragraphs > len(paragraphs) * 0.4:
            score -= 1
            self.suggestions.append("Too many long paragraphs. Keep paragraphs under 80 words.")
            
        if lists == 0 and bolds < 2:
            score -= 1
            self.suggestions.append("Lack of visual breaks. Add bulleted lists or bold text to improve scanning.")
            
        self.scores['scannability'] = max(1, score)
        return self.scores['scannability']

    def calculate_entity_density(self, content: str, entities: List[str]) -> float:
        """
        Calculates entity density (0.0 to 1.0) based on mention frequency of target entities.
        """
        words = re.findall(r'\b\w+\b', content.lower())
        total_words = len(words)
        
        if not total_words or not entities:
            self.scores['entity_density'] = 0.0
            return 0.0
            
        content_lower = content.lower()
        entity_count = sum(content_lower.count(e.lower()) for e in entities)
        
        # Target ~1.5% density for semantic entities collectively
        density = entity_count / total_words
        normalized = min(1.0, density / 0.015)
        
        self.scores['entity_density'] = normalized
        return normalized

    def calculate_information_gain(self, content: str, competitors: List[str]) -> float:
        """
        Calculates uniqueness/information gain compared to competitors (0.0 to 1.0).
        Uses n-gram overlap to proxy semantic uniqueness.
        """
        if not competitors:
            self.scores['information_gain'] = 1.0
            return 1.0
        
        def get_trigrams(text: str) -> Set[tuple]:
            words = re.findall(r'\b\w+\b', text.lower())
            return set(tuple(words[i:i+3]) for i in range(len(words)-2))
            
        content_trigrams = get_trigrams(content)
        if not content_trigrams:
            self.scores['information_gain'] = 0.0
            return 0.0
            
        competitor_trigrams = set()
        for comp in competitors:
            competitor_trigrams.update(get_trigrams(comp))
            
        unique_trigrams = content_trigrams - competitor_trigrams
        gain_score = len(unique_trigrams) / len(content_trigrams)
        
        normalized = min(1.0, max(0.0, gain_score))
        self.scores['information_gain'] = normalized
        
        if normalized < 0.3:
            self.suggestions.append("Low information gain. Content overlaps too much with competitors. Add unique insights.")
            
        return normalized

    def get_overall_score(self) -> float:
        """
        Returns a weighted average overall score from 0 to 100.
        """
        weights = {
            'seo': 0.35,              # 0-100 scale 
            'readability': 0.15,      # 0-100 scale
            'depth': 0.20,            # 1-3 scale
            'scannability': 0.10,     # 1-3 scale
            'entity_density': 0.10,   # 0.0-1.0 scale
            'information_gain': 0.10  # 0.0-1.0 scale
        }
        
        total = 0.0
        weight_sum = 0.0
        
        if 'seo' in self.scores:
            total += self.scores['seo'] * weights['seo']
            weight_sum += weights['seo']
        if 'readability' in self.scores:
            total += self.scores['readability'] * weights['readability']
            weight_sum += weights['readability']
        if 'depth' in self.scores:
            total += (self.scores['depth'] / 3.0 * 100) * weights['depth']
            weight_sum += weights['depth']
        if 'scannability' in self.scores:
            total += (self.scores['scannability'] / 3.0 * 100) * weights['scannability']
            weight_sum += weights['scannability']
        if 'entity_density' in self.scores:
            total += (self.scores['entity_density'] * 100) * weights['entity_density']
            weight_sum += weights['entity_density']
        if 'information_gain' in self.scores:
            total += (self.scores['information_gain'] * 100) * weights['information_gain']
            weight_sum += weights['information_gain']
            
        return round(total / weight_sum, 2) if weight_sum > 0 else 0.0

    def get_improvement_suggestions(self) -> List[str]:
        """
        Returns actionable feedback to improve the content.
        """
        dyn_suggestions = list(self.suggestions)
        
        if self.scores.get('readability', 100) < 50:
            dyn_suggestions.append("Readability is low (Hard to read). Use shorter sentences and simpler vocabulary.")
        if self.scores.get('seo', 100) < 60:
            dyn_suggestions.append("SEO score is sub-optimal. Ensure primary keywords are present and naturally distributed.")
        if self.scores.get('depth', 3) < 2:
            dyn_suggestions.append("Content depth is superficial. Expand the topic with more detailed sections and H2/H3 headers.")
        if self.scores.get('scannability', 3) < 2:
            dyn_suggestions.append("Improve scannability with bulleted lists, bold highlights, and shorter paragraphs.")
        if self.scores.get('entity_density', 1.0) < 0.4:
            dyn_suggestions.append("Low entity density. Mention relevant industry terms and semantic entities more frequently.")
            
        # Deduplicate while preserving order
        seen = set()
        return [x for x in dyn_suggestions if not (x in seen or seen.add(x))]
