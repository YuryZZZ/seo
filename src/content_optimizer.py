"""
Content Optimizer for SEO/GEO Framework
Optimizes content for search engines and user engagement
"""

import re
import json
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from collections import Counter


@dataclass
class OptimizationResult:
    """Results from content optimization analysis"""
    readability_score: float
    keyword_density: Dict[str, float]
    heading_structure: Dict[str, int]
    internal_links_count: int
    external_links_count: int
    content_length: int
    optimization_suggestions: List[str]
    seo_score: float

    def to_dict(self) -> Dict[str, object]:
        return {
            "readability_score": self.readability_score,
            "keyword_density": self.keyword_density,
            "heading_structure": self.heading_structure,
            "internal_links_count": self.internal_links_count,
            "external_links_count": self.external_links_count,
            "content_length": self.content_length,
            "optimization_suggestions": self.optimization_suggestions,
            "seo_score": self.seo_score,
            "optimized_content": "",
        }

    def __contains__(self, key: str) -> bool:
        return key in self.to_dict()

    def __getitem__(self, key: str):
        return self.to_dict()[key]


class ContentOptimizer:
    """Optimizes content for SEO and user engagement"""
    
    def __init__(self, config: Optional[Dict] = None):
        """Initialize ContentOptimizer with configuration"""
        self.config = config or {}
        self.ideal_keyword_density = self.config.get('ideal_keyword_density', 1.5)
        self.min_content_length = self.config.get('min_content_length', 1500)
        self.max_heading_depth = self.config.get('max_heading_depth', 3)
        
    def analyze_readability(self, content: str) -> float:
        """
        Calculate Flesch Reading Ease score
        Higher score = easier to read (0-100)
        """
        sentences = re.split(r'[.!?]+', content)
        words = re.findall(r'\b\w+\b', content)
        syllables = sum(self._count_syllables(word) for word in words)
        
        if not sentences or not words:
            return 0.0
            
        avg_sentence_length = len(words) / len(sentences)
        avg_syllables_per_word = syllables / len(words)
        
        # Flesch Reading Ease formula
        score = 206.835 - (1.015 * avg_sentence_length) - (84.6 * avg_syllables_per_word)
        return max(0.0, min(100.0, score))
    
    def _count_syllables(self, word: str) -> int:
        """Count syllables in a word (approximate)"""
        word = word.lower()
        if len(word) <= 3:
            return 1
            
        vowels = 'aeiouy'
        count = 0
        prev_char_vowel = False
        
        for char in word:
            is_vowel = char in vowels
            if is_vowel and not prev_char_vowel:
                count += 1
            prev_char_vowel = is_vowel
            
        # Adjust for silent e
        if word.endswith('e'):
            count -= 1
            
        return max(1, count)
    
    def analyze_keyword_density(self, content: str, target_keywords: List[str]) -> Dict[str, float]:
        """Calculate keyword density for target keywords"""
        words = re.findall(r'\b\w+\b', content.lower())
        total_words = len(words)
        
        if total_words == 0:
            return {kw: 0.0 for kw in target_keywords}
            
        keyword_counts = Counter(words)
        densities = {}
        
        for keyword in target_keywords:
            kw_lower = keyword.lower()
            # Count exact matches and partial matches
            exact_count = keyword_counts.get(kw_lower, 0)
            
            # Also count keyword variations (for multi-word keywords)
            if ' ' in keyword:
                # Count phrase occurrences
                phrase_count = content.lower().count(kw_lower)
                total_count = phrase_count
            else:
                total_count = exact_count
                
            density = (total_count / total_words) * 100 if total_words > 0 else 0
            densities[keyword] = round(density, 2)
            
        return densities
    
    def analyze_heading_structure(self, content: str) -> Dict[str, int]:
        """Analyze heading structure (H1, H2, H3, etc.)"""
        heading_patterns = {
            'h1': r'<h1[^>]*>(.*?)</h1>',
            'h2': r'<h2[^>]*>(.*?)</h2>',
            'h3': r'<h3[^>]*>(.*?)</h3>',
            'h4': r'<h4[^>]*>(.*?)</h4>',
        }
        
        structure = {}
        for heading, pattern in heading_patterns.items():
            matches = re.findall(pattern, content, re.IGNORECASE | re.DOTALL)
            structure[heading] = len(matches)
            
        return structure
    
    def count_links(self, content: str) -> Tuple[int, int]:
        """Count internal and external links"""
        link_pattern = r'<a[^>]*href=["\']([^"\']*)["\'][^>]*>'
        links = re.findall(link_pattern, content, re.IGNORECASE)
        
        internal_count = 0
        external_count = 0
        
        for link in links:
            if link.startswith(('#', '/', '?')) or self._is_internal_domain(link):
                internal_count += 1
            else:
                external_count += 1
                
        return internal_count, external_count
    
    def _is_internal_domain(self, url: str) -> bool:
        """Check if URL belongs to internal domain"""
        # This would be configured based on site settings
        internal_domains = self.config.get('internal_domains', [])
        for domain in internal_domains:
            if domain in url:
                return True
        return False
    
    def generate_optimization_suggestions(self, analysis: OptimizationResult) -> List[str]:
        """Generate actionable optimization suggestions"""
        suggestions = []
        
        # Readability suggestions
        if analysis.readability_score < 60:
            suggestions.append("Improve readability: Use shorter sentences and simpler words.")
        elif analysis.readability_score > 80:
            suggestions.append("Content may be too simple for some audiences.")
        
        # Keyword density suggestions
        for keyword, density in analysis.keyword_density.items():
            if density < 0.5:
                suggestions.append(f"Increase usage of target keyword: '{keyword}'")
            elif density > 3.0:
                suggestions.append(f"Reduce over-optimization of keyword: '{keyword}'")
        
        # Content length suggestions
        if analysis.content_length < self.min_content_length:
            suggestions.append(f"Add more content. Current length: {analysis.content_length}, Minimum recommended: {self.min_content_length}")
        
        # Heading structure suggestions
        if analysis.heading_structure.get('h1', 0) != 1:
            suggestions.append("Ensure exactly one H1 heading is present.")
        
        if analysis.heading_structure.get('h2', 0) < 3:
            suggestions.append("Add more H2 headings to improve content structure.")
        
        # Link suggestions
        if analysis.internal_links_count < 3:
            suggestions.append("Add more internal links to improve site structure.")
        
        if analysis.external_links_count < 2:
            suggestions.append("Add authoritative external links to improve credibility.")
        
        return suggestions
    
    def calculate_seo_score(self, analysis: OptimizationResult) -> float:
        """Calculate overall SEO score (0-100)"""
        score = 0.0
        max_score = 100.0
        
        # Readability (20 points)
        readability_weight = 0.2
        readability_score = min(analysis.readability_score / 100, 1.0) * 100
        score += readability_score * readability_weight
        
        # Keyword optimization (30 points)
        keyword_weight = 0.3
        keyword_scores = []
        for density in analysis.keyword_density.values():
            if 0.5 <= density <= 2.5:
                keyword_scores.append(100)
            elif density < 0.5:
                keyword_scores.append(density / 0.5 * 100)
            else:
                keyword_scores.append(max(0, 100 - (density - 2.5) * 50))
        
        avg_keyword_score = sum(keyword_scores) / len(keyword_scores) if keyword_scores else 0
        score += avg_keyword_score * keyword_weight
        
        # Content length (20 points)
        length_weight = 0.2
        length_score = min(analysis.content_length / self.min_content_length, 1.0) * 100
        score += length_score * length_weight
        
        # Heading structure (15 points)
        heading_weight = 0.15
        heading_score = 0
        if analysis.heading_structure.get('h1', 0) == 1:
            heading_score += 40
        if analysis.heading_structure.get('h2', 0) >= 3:
            heading_score += 40
        if analysis.heading_structure.get('h3', 0) >= 2:
            heading_score += 20
        score += heading_score * heading_weight
        
        # Links (15 points)
        link_weight = 0.15
        link_score = 0
        if analysis.internal_links_count >= 3:
            link_score += 50
        else:
            link_score += analysis.internal_links_count / 3 * 50
            
        if analysis.external_links_count >= 2:
            link_score += 50
        else:
            link_score += analysis.external_links_count / 2 * 50
            
        score += link_score * link_weight
        
        return round(min(score, 100.0), 1)
    
    def optimize_content(self, content: str, target_keywords: List[str]) -> OptimizationResult:
        """Complete content optimization analysis"""
        # Basic analysis
        readability_score = self.analyze_readability(content)
        keyword_density = self.analyze_keyword_density(content, target_keywords)
        heading_structure = self.analyze_heading_structure(content)
        internal_links, external_links = self.count_links(content)
        content_length = len(re.findall(r'\b\w+\b', content))
        
        # Create result object
        result = OptimizationResult(
            readability_score=readability_score,
            keyword_density=keyword_density,
            heading_structure=heading_structure,
            internal_links_count=internal_links,
            external_links_count=external_links,
            content_length=content_length,
            optimization_suggestions=[],
            seo_score=0.0
        )
        
        # Generate suggestions and calculate SEO score
        result.optimization_suggestions = self.generate_optimization_suggestions(result)
        result.seo_score = self.calculate_seo_score(result)
        
        result_dict = result.to_dict()
        result_dict["optimized_content"] = content
        return result_dict
    
    def generate_optimized_version(self, content: str, suggestions: List[str]) -> str:
        """Generate an optimized version of content based on suggestions"""
        optimized = content
        
        # Apply readability improvements
        if any("readability" in s.lower() for s in suggestions):
            # Split long sentences
            sentences = re.split(r'([.!?]+)', optimized)
            optimized_sentences = []
            
            for i in range(0, len(sentences)-1, 2):
                sentence = sentences[i] + sentences[i+1] if i+1 < len(sentences) else sentences[i]
                words = sentence.split()
                if len(words) > 25:
                    # Split very long sentences
                    midpoint = len(words) // 2
                    first_part = ' '.join(words[:midpoint]) + '.'
                    second_part = ' '.join(words[midpoint:])
                    optimized_sentences.extend([first_part, second_part])
                else:
                    optimized_sentences.append(sentence)
                    
            optimized = ' '.join(optimized_sentences)
        
        return optimized
