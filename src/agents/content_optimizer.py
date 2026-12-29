"""
Content Optimizer Agent for SEO/GEO Framework
Optimizes content for search engines and AI-generated overviews
"""
import re
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field


@dataclass
class ContentAnalysis:
    """Results of content analysis"""
    word_count: int = 0
    sentence_count: int = 0
    avg_sentence_length: float = 0.0
    flesch_reading_ease: float = 0.0
    keyword_density: Dict[str, float] = field(default_factory=dict)
    heading_structure: List[Dict[str, str]] = field(default_factory=list)
    links: Dict[str, List[str]] = field(default_factory=dict)
    issues: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)


class ContentOptimizer:
    """Agent for optimizing content for SEO and GEO"""
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.min_word_count = self.config.get('min_word_count', 300)
        self.target_keyword_density = self.config.get('keyword_density', 0.02)
        self.max_sentence_length = self.config.get('max_sentence_length', 25)
    
    def analyze_content(self, content: str, focus_keywords: List[str] = None) -> ContentAnalysis:
        """Analyze content for SEO factors"""
        analysis = ContentAnalysis()
        
        # Basic metrics
        words = re.findall(r'\b\w+\b', content.lower())
        analysis.word_count = len(words)
        
        sentences = re.split(r'[.!?]+', content)
        sentences = [s.strip() for s in sentences if s.strip()]
        analysis.sentence_count = len(sentences)
        
        if analysis.sentence_count > 0:
            analysis.avg_sentence_length = analysis.word_count / analysis.sentence_count
        
        # Flesch Reading Ease approximation
        if analysis.word_count > 0:
            syllable_count = sum(self._count_syllables(w) for w in words)
            avg_syllables = syllable_count / analysis.word_count
            analysis.flesch_reading_ease = max(0, min(100, 
                206.835 - 1.015 * analysis.avg_sentence_length - 84.6 * avg_syllables))
        
        # Keyword density
        if focus_keywords:
            for kw in focus_keywords:
                kw_words = kw.lower().split()
                if len(kw_words) == 1:
                    count = words.count(kw.lower())
                else:
                    count = len(re.findall(re.escape(kw.lower()), content.lower()))
                density = count / analysis.word_count if analysis.word_count > 0 else 0
                analysis.keyword_density[kw] = density
        
        # Heading structure
        headings = re.findall(r'<h([1-6])[^>]*>(.*?)</h\1>', content, re.IGNORECASE)
        for level, text in headings:
            analysis.heading_structure.append({
                'level': int(level),
                'text': text.strip()
            })
        
        # Also check markdown headings
        md_headings = re.findall(r'^(#{1,6})\s+(.+)$', content, re.MULTILINE)
        for prefix, text in md_headings:
            analysis.heading_structure.append({
                'level': len(prefix),
                'text': text.strip()
            })
        
        # Links
        analysis.links['internal'] = re.findall(r'href=["\']([^"\']+)["\']', content)
        
        # Issues and recommendations
        self._identify_issues(analysis, focus_keywords)
        
        return analysis
    
    def _count_syllables(self, word: str) -> int:
        """Approximate syllable count"""
        word = word.lower()
        if len(word) <= 3:
            return 1
        vowels = 'aeiouy'
        count = 0
        prev_is_vowel = False
        for char in word:
            is_vowel = char in vowels
            if is_vowel and not prev_is_vowel:
                count += 1
            prev_is_vowel = is_vowel
        return max(1, count)
    
    def _identify_issues(self, analysis: ContentAnalysis, focus_keywords: List[str] = None):
        """Identify SEO issues and generate recommendations"""
        if analysis.word_count < self.min_word_count:
            analysis.issues.append(f"Content too short: {analysis.word_count} words (min: {self.min_word_count})")
            analysis.recommendations.append(f"Add more content to reach at least {self.min_word_count} words")
        
        if analysis.avg_sentence_length > self.max_sentence_length:
            analysis.issues.append(f"Sentences too long: avg {analysis.avg_sentence_length:.1f} words")
            analysis.recommendations.append("Break up long sentences for better readability")
        
        if focus_keywords:
            for kw, density in analysis.keyword_density.items():
                if density < 0.005:
                    analysis.issues.append(f"Keyword '{kw}' underused: {density*100:.2f}%")
                    analysis.recommendations.append(f"Increase usage of '{kw}' in content")
                elif density > 0.03:
                    analysis.issues.append(f"Keyword '{kw}' overused: {density*100:.2f}% (keyword stuffing risk)")
                    analysis.recommendations.append(f"Reduce usage of '{kw}' to avoid keyword stuffing")
        
        if analysis.flesch_reading_ease < 60:
            analysis.issues.append(f"Content may be difficult to read (Flesch: {analysis.flesch_reading_ease:.1f})")
            analysis.recommendations.append("Simplify language for better readability")
        
        h1_count = sum(1 for h in analysis.heading_structure if h['level'] == 1)
        if h1_count == 0:
            analysis.issues.append("Missing H1 heading")
            analysis.recommendations.append("Add an H1 heading with your target keyword")
        elif h1_count > 1:
            analysis.issues.append(f"Multiple H1 headings ({h1_count})")
            analysis.recommendations.append("Use only one H1 heading per page")
    
    def optimize_for_snippet(self, content: str, target_keyword: str) -> Dict[str, Any]:
        """Optimize content for featured snippets"""
        result = {
            'original_content': content,
            'optimized_content': content,
            'snippet_candidates': [],
            'recommendations': []
        }
        
        # Find potential snippet candidates (paragraphs with keyword)
        paragraphs = re.split(r'\n\n+', content)
        for para in paragraphs:
            if target_keyword.lower() in para.lower() and 40 <= len(para.split()) <= 60:
                result['snippet_candidates'].append({
                    'type': 'paragraph',
                    'content': para.strip(),
                    'word_count': len(para.split())
                })
        
        # Find definition-style sentences
        definition_pattern = rf'{re.escape(target_keyword)}\s+(is|are|refers to|means|can be defined as)'
        definitions = re.findall(rf'([^.]*{definition_pattern}[^.]*\.)', content, re.IGNORECASE)
        for defn in definitions:
            if 40 <= len(defn.split()) <= 60:
                result['snippet_candidates'].append({
                    'type': 'definition',
                    'content': defn.strip(),
                    'word_count': len(defn.split())
                })
        
        if not result['snippet_candidates']:
            result['recommendations'].append(
                f"Add a 40-60 word paragraph defining '{target_keyword}' for snippet optimization"
            )
        
        return result
    
    def optimize_for_geo(self, content: str, entity_name: str, facts: List[str] = None) -> Dict[str, Any]:
        """Optimize content for AI-generated overviews (GEO)"""
        result = {
            'optimized_content': content,
            'citable_statements': [],
            'fact_blocks': [],
            'recommendations': []
        }
        
        # Identify citable statements
        sentences = re.split(r'(?<=[.!?])\s+', content)
        for sentence in sentences:
            # Look for statements with numbers, dates, or specific claims
            if re.search(r'\d+%|\d+\s*(percent|million|billion|thousand)|in\s+\d{4}|since\s+\d{4}', sentence):
                result['citable_statements'].append({
                    'statement': sentence.strip(),
                    'type': 'statistical',
                    'needs_citation': True
                })
        
        # Create fact blocks if provided
        if facts:
            for fact in facts:
                result['fact_blocks'].append({
                    'fact': fact,
                    'placement_recommendation': 'After introduction or in dedicated facts section'
                })
        
        # GEO-specific recommendations
        if not result['citable_statements']:
            result['recommendations'].append(
                "Add specific statistics, dates, or quantifiable claims to improve AI citation potential"
            )
        
        result['recommendations'].append(
            "Structure content with clear Q&A format for AI extraction"
        )
        
        return result
    
    def generate_bluf_paragraph(self, content: str, max_sentences: int = 3) -> str:
        """Generate BLUF (Bottom Line Up Front) paragraph"""
        # Extract key sentences
        sentences = re.split(r'(?<=[.!?])\s+', content)
        
        # Prioritize first sentences and those with keywords
        bluf_sentences = []
        for i, sentence in enumerate(sentences[:max_sentences * 2]):
            if len(bluf_sentences) < max_sentences and len(sentence.split()) >= 10:
                bluf_sentences.append(sentence.strip())
        
        return ' '.join(bluf_sentences)
    
    def create_snippet_bait_block(self, content: str, target_keyword: str) -> str:
        """Create a snippet bait block optimized for featured snippets"""
        # Find the best paragraph
        paragraphs = re.split(r'\n\n+', content)
        
        best_para = None
        best_score = 0
        
        for para in paragraphs:
            words = para.split()
            if 40 <= len(words) <= 60:
                score = 0
                if target_keyword.lower() in para.lower():
                    score += 10
                # Check for definition pattern
                if re.search(rf'{re.escape(target_keyword)}\s+(is|are|means)', para, re.IGNORECASE):
                    score += 5
                if score > best_score:
                    best_score = score
                    best_para = para
        
        if best_para:
            return f"""<!-- SNIPPET BAIT START -->
<div class="snippet-bait">
<p><strong>{target_keyword}</strong> {best_para}</p>
</div>
<!-- SNIPPET BAIT END -->"""
        
        return f"<!-- Add a 40-60 word definition of '{target_keyword}' here -->"
