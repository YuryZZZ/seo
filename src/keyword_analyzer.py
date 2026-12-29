import re
from collections import Counter
from typing import List, Dict, Any, Set
import math

class KeywordAnalyzer:
    """
    SEO/GEO Framework Module: Keyword Analyzer
    Provides advanced keyword extraction, density analysis, LSI suggestion,
    and competitor gap analysis.
    """
    
    STOP_WORDS = {
        'a', 'an', 'and', 'are', 'as', 'at', 'be', 'by', 'for', 'from', 'has', 'he',
        'in', 'is', 'it', 'its', 'of', 'on', 'that', 'the', 'to', 'was', 'were',
        'will', 'with', 'this', 'but', 'they', 'have', 'had', 'what', 'when', 'where',
        'who', 'which', 'why', 'how', 'all', 'any', 'both', 'each', 'few', 'more',
        'most', 'other', 'some', 'such', 'no', 'nor', 'not', 'only', 'own', 'same',
        'so', 'than', 'too', 'very', 'can', 'will', 'just', 'should', 'now'
    }

    def __init__(self):
        pass

    def _clean_text(self, content: str) -> str:
        """Removes HTML tags and non-alphanumeric characters."""
        # Remove HTML tags
        text = re.sub(r'<[^>]+>', ' ', content)
        # Remove special characters but keep spaces
        text = re.sub(r'[^\w\s]', ' ', text)
        # Collapse multiple spaces
        return re.sub(r'\s+', ' ', text).strip().lower()

    def _get_ngrams(self, text: str, n: int) -> List[str]:
        """Generates n-grams from cleaned text, filtering stop words at edges."""
        words = text.split()
        ngrams = []
        for i in range(len(words) - n + 1):
            ngram = words[i:i+n]
            # Don't start or end n-gram with a stop word for better quality
            if ngram[0] not in self.STOP_WORDS and ngram[-1] not in self.STOP_WORDS:
                ngrams.append(' '.join(ngram))
        return ngrams

    def analyze_keyword_density(self, content: str, keyword: str) -> float:
        """
        Calculates the density of a keyword within the content.
        Returns percentage (0.0 to 100.0).
        """
        clean_content = self._clean_text(content)
        clean_keyword = self._clean_text(keyword)
        
        if not clean_content or not clean_keyword:
            return 0.0

        words_in_content = len(clean_content.split())
        if words_in_content == 0:
            return 0.0

        # Count overlapping occurrences for phrase matches
        count = len(re.findall(r'\b' + re.escape(clean_keyword) + r'\b', clean_content))
        words_in_keyword = len(clean_keyword.split())
        
        density = (count * words_in_keyword) / words_in_content * 100
        return round(density, 2)

    def extract_lsi_keywords(self, content: str, top_n: int = 10) -> List[str]:
        """
        Extracts semantic variations and Latent Semantic Indexing (LSI) keywords
        by analyzing frequent bigrams and trigrams.
        """
        clean_content = self._clean_text(content)
        
        bigrams = self._get_ngrams(clean_content, 2)
        trigrams = self._get_ngrams(clean_content, 3)
        
        all_phrases = bigrams + trigrams
        phrase_counts = Counter(all_phrases)
        
        return [phrase for phrase, count in phrase_counts.most_common(top_n)]

    def find_keyword_opportunities(self, content: str, competitors: List[str], top_n: int = 5) -> List[str]:
        """
        Finds keyword gaps by comparing target content with competitor content.
        """
        my_phrases = set(self.extract_lsi_keywords(content, top_n=50))
        
        competitor_phrases = []
        for comp_content in competitors:
            competitor_phrases.extend(self.extract_lsi_keywords(comp_content, top_n=30))
            
        comp_counts = Counter(competitor_phrases)
        
        opportunities = []
        for phrase, count in comp_counts.most_common():
            if phrase not in my_phrases:
                opportunities.append(phrase)
            if len(opportunities) >= top_n:
                break
                
        return opportunities

    def analyze_keyword_difficulty(self, keyword: str) -> int:
        """
        Simulates a keyword difficulty score (0-100) based on heuristic factors
        such as keyword length and word commonness (long-tail = easier).
        """
        clean_keyword = self._clean_text(keyword)
        words = clean_keyword.split()
        word_count = len(words)
        
        if word_count == 0:
            return 0
            
        # Base difficulty: Shorter keywords are generally harder
        base_score = 90 - (word_count * 15)
        
        # Adjust based on characters (very short acronyms are highly competitive)
        if len(clean_keyword) < 5:
            base_score += 10
            
        return max(1, min(100, int(base_score)))

    def suggest_secondary_keywords(self, primary_keyword: str, content: str, top_n: int = 5) -> List[str]:
        """
        Suggests related secondary terms by finding phrases that frequently 
        co-occur near the primary keyword in the content.
        """
        clean_content = self._clean_text(content)
        clean_primary = self._clean_text(primary_keyword)
        
        # Get all words
        words = clean_content.split()
        primary_words = clean_primary.split()
        primary_len = len(primary_words)
        
        context_words = []
        for i in range(len(words) - primary_len + 1):
            if ' '.join(words[i:i+primary_len]) == clean_primary:
                # Grab context window (5 words before and after)
                start = max(0, i - 5)
                end = min(len(words), i + primary_len + 5)
                context = words[start:i] + words[i+primary_len:end]
                # Filter stop words
                context = [w for w in context if w not in self.STOP_WORDS and len(w) > 2]
                context_words.extend(context)
                
        if not context_words:
            # Fallback to general LSI if primary keyword not found
            return self.extract_lsi_keywords(content, top_n)
            
        counts = Counter(context_words)
        return [word for word, count in counts.most_common(top_n)]

    def calculate_keyword_prominence(self, content: str, keyword: str) -> Dict[str, bool]:
        """
        Checks if the keyword appears in prominent SEO positions:
        H1, H2, First Paragraph (approx first 100 words).
        """
        clean_keyword = self._clean_text(keyword)
        
        # Check H1
        h1_match = re.search(r'<h1[^>]*>(.*?)</h1>', content, re.IGNORECASE | re.DOTALL)
        in_h1 = h1_match and clean_keyword in self._clean_text(h1_match.group(1))
        
        # Check H2
        h2_matches = re.findall(r'<h2[^>]*>(.*?)</h2>', content, re.IGNORECASE | re.DOTALL)
        in_h2 = any(clean_keyword in self._clean_text(h2) for h2 in h2_matches)
        
        # Check first 100 words
        clean_content = self._clean_text(content)
        first_100_words = ' '.join(clean_content.split()[:100])
        in_first_100 = clean_keyword in first_100_words
        
        return {
            "in_h1": bool(in_h1),
            "in_h2": bool(in_h2),
            "in_first_100_words": bool(in_first_100)
        }

    def check_keyword_stuffing(self, content: str, threshold: float = 3.5) -> Dict[str, float]:
        """
        Detects over-optimization by finding any n-grams that exceed a 
        specified density threshold.
        """
        clean_content = self._clean_text(content)
        words = clean_content.split()
        total_words = len(words)
        
        if total_words < 50:
            return {}
            
        stuffed_keywords = {}
        
        # Check unigrams, bigrams, trigrams
        for n in [1, 2, 3]:
            ngrams = self._get_ngrams(clean_content, n)
            counts = Counter(ngrams)
            
            for phrase, count in counts.items():
                if len(phrase) < 4 and n == 1:
                    continue # Skip short unigrams
                    
                density = (count * n) / total_words * 100
                if density > threshold:
                    stuffed_keywords[phrase] = round(density, 2)
                    
        return stuffed_keywords

    def get_keyword_report(self, content: str, primary_keyword: str, competitors: List[str] = None) -> Dict[str, Any]:
        """
        Generates a comprehensive keyword analysis report.
        """
        competitors = competitors or []
        
        report = {
            "primary_keyword": primary_keyword,
            "difficulty_score": self.analyze_keyword_difficulty(primary_keyword),
            "density_percentage": self.analyze_keyword_density(content, primary_keyword),
            "prominence": self.calculate_keyword_prominence(content, primary_keyword),
            "lsi_keywords": self.extract_lsi_keywords(content, 5),
            "secondary_suggestions": self.suggest_secondary_keywords(primary_keyword, content, 5),
            "stuffing_warnings": self.check_keyword_stuffing(content),
            "competitor_gaps": []
        }
        
        if competitors:
            report["competitor_gaps"] = self.find_keyword_opportunities(content, competitors, 5)
            
        return report
