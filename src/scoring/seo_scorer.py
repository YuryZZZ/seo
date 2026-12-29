"""
SEO Scorer Module
Calculates comprehensive SEO scores for content.
"""
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class SEOScoreBreakdown:
    overall_score: float
    technical_score: float
    content_score: float
    onpage_score: float
    offpage_score: float
    ux_score: float
    recommendations: List[str]

class SEOScorer:
    """Calculates comprehensive SEO scores"""
    
    def __init__(self):
        self.weights = {
            'technical': 0.20,
            'content': 0.30,
            'onpage': 0.25,
            'offpage': 0.15,
            'ux': 0.10
        }
    
    def calculate_score(self, content: Dict[str, Any]) -> SEOScoreBreakdown:
        """Calculate comprehensive SEO score"""
        
        technical = self._calculate_technical_score(content)
        content_score = self._calculate_content_score(content)
        onpage = self._calculate_onpage_score(content)
        offpage = self._calculate_offpage_score(content)
        ux = self._calculate_ux_score(content)
        
        overall = (
            technical * self.weights['technical'] +
            content_score * self.weights['content'] +
            onpage * self.weights['onpage'] +
            offpage * self.weights['offpage'] +
            ux * self.weights['ux']
        )
        
        recommendations = self._generate_recommendations(
            technical, content_score, onpage, offpage, ux
        )
        
        return SEOScoreBreakdown(
            overall_score=round(overall, 2),
            technical_score=round(technical, 2),
            content_score=round(content_score, 2),
            onpage_score=round(onpage, 2),
            offpage_score=round(offpage, 2),
            ux_score=round(ux, 2),
            recommendations=recommendations
        )
    
    def _calculate_technical_score(self, content: Dict) -> float:
        """Calculate technical SEO score"""
        score = 50.0
        
        # Schema markup
        if content.get('schema_markup'):
            score += 15.0
        
        # Canonical URL
        if content.get('canonical_url'):
            score += 10.0
        
        # Core Web Vitals
        cwv = content.get('core_web_vitals_score', {})
        if cwv.get('lcp', 999) < 2.5:
            score += 8.0
        if cwv.get('inp', 999) < 200:
            score += 7.0
        if cwv.get('cls', 999) < 0.1:
            score += 5.0
        
        # SSL/Security
        if content.get('ssl_version') == 'TLS 1.3':
            score += 5.0
        
        return min(100.0, score)
    
    def _calculate_content_score(self, content: Dict) -> float:
        """Calculate content quality score"""
        score = 50.0
        
        # Word count
        word_count = content.get('word_count', 0)
        if word_count >= 1500:
            score += 15.0
        elif word_count >= 1000:
            score += 10.0
        elif word_count >= 500:
            score += 5.0
        
        # E-E-A-T score
        eeat = content.get('e_e_a_t_score', 0)
        score += eeat * 0.15
        
        # Information gain
        info_gain = content.get('information_gain_score', 0)
        score += info_gain * 0.10
        
        # Content freshness
        freshness = content.get('content_freshness_score', 0)
        score += freshness * 0.10
        
        return min(100.0, score)
    
    def _calculate_onpage_score(self, content: Dict) -> float:
        """Calculate on-page SEO score"""
        score = 50.0
        
        # SEO Title optimization
        seo_title = content.get('seo_title', '')
        if 50 <= len(seo_title) <= 60:
            score += 10.0
        if content.get('focus_keyword', '').lower() in seo_title.lower():
            score += 5.0
        
        # Meta description
        meta_desc = content.get('meta_description', '')
        if 150 <= len(meta_desc) <= 160:
            score += 10.0
        
        # URL slug
        slug = content.get('url_slug', '')
        if slug and content.get('focus_keyword', '').lower() in slug.lower():
            score += 5.0
        
        # Internal links
        internal_links = content.get('internal_links_out', [])
        if len(internal_links) >= 3:
            score += 10.0
        
        # External links
        external_links = content.get('external_links_out', [])
        if len(external_links) >= 2:
            score += 5.0
        
        # Image alt text
        if content.get('featured_image_alt_text'):
            score += 5.0
        
        return min(100.0, score)
    
    def _calculate_offpage_score(self, content: Dict) -> float:
        """Calculate off-page SEO score"""
        score = 50.0
        
        # Backlink diversity
        backlink_score = content.get('local_backlink_diversity_score', 0)
        score += backlink_score * 0.20
        
        # Social signals (placeholder)
        # Would integrate with social media APIs
        
        # Domain authority (placeholder)
        # Would integrate with Moz/Ahrefs APIs
        
        return min(100.0, score)
    
    def _calculate_ux_score(self, content: Dict) -> float:
        """Calculate UX/engagement score"""
        score = 50.0
        
        # Readability
        readability = content.get('readability_score', 0)
        if readability >= 60:
            score += 15.0
        
        # Reading time
        reading_time = content.get('estimated_reading_time', '0')
        try:
            minutes = int(reading_time.split()[0])
            if 3 <= minutes <= 10:
                score += 10.0
        except:
            pass
        
        # Mobile-first score
        mobile_score = content.get('mobile_first_score', 0)
        score += mobile_score * 0.15
        
        # Page experience
        page_exp = content.get('page_experience_score', 0)
        score += page_exp * 0.10
        
        return min(100.0, score)
    
    def _generate_recommendations(self, tech: float, content: float, 
                                   onpage: float, offpage: float, ux: float) -> List[str]:
        """Generate improvement recommendations"""
        recs = []
        
        if tech < 70:
            recs.append("Improve technical SEO: Add schema markup, optimize Core Web Vitals")
        if content < 70:
            recs.append("Enhance content quality: Increase word count, improve E-E-A-T signals")
        if onpage < 70:
            recs.append("Optimize on-page elements: Improve title, meta description, internal linking")
        if offpage < 70:
            recs.append("Build authority: Increase backlink diversity and quality")
        if ux < 70:
            recs.append("Improve user experience: Enhance readability, optimize for mobile")
        
        return recs
