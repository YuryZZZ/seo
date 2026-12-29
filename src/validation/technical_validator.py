"""
Technical SEO Validator Module
Validates technical SEO factors including Core Web Vitals and security.
"""
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class TechnicalValidationResult:
    valid: bool
    overall_score: float
    performance_score: float
    security_score: float
    mobile_score: float
    indexing_score: float
    errors: List[str]
    warnings: List[str]
    recommendations: List[str]

class TechnicalValidator:
    """
    Validates technical SEO factors.
    
    Checks:
    - Core Web Vitals (LCP, INP, CLS)
    - HTTPS/TLS security
    - Mobile-first readiness
    - Indexing directives
    - Page speed
    """
    
    def validate(self, content: Dict[str, Any]) -> TechnicalValidationResult:
        """Validate all technical SEO factors"""
        
        errors = []
        warnings = []
        recommendations = []
        
        # Validate performance
        perf_score, perf_errors, perf_warnings = self._validate_performance(content)
        errors.extend(perf_errors)
        warnings.extend(perf_warnings)
        
        # Validate security
        sec_score, sec_errors, sec_warnings = self._validate_security(content)
        errors.extend(sec_errors)
        warnings.extend(sec_warnings)
        
        # Validate mobile
        mobile_score, mobile_errors, mobile_warnings = self._validate_mobile(content)
        errors.extend(mobile_errors)
        warnings.extend(mobile_warnings)
        
        # Validate indexing
        index_score, index_errors, index_warnings = self._validate_indexing(content)
        errors.extend(index_errors)
        warnings.extend(index_warnings)
        
        # Calculate overall score
        overall = (
            perf_score * 0.35 +
            sec_score * 0.20 +
            mobile_score * 0.25 +
            index_score * 0.20
        )
        
        # Generate recommendations
        recommendations = self._generate_recommendations(
            perf_score, sec_score, mobile_score, index_score
        )
        
        return TechnicalValidationResult(
            valid=len(errors) == 0,
            overall_score=round(overall, 2),
            performance_score=round(perf_score, 2),
            security_score=round(sec_score, 2),
            mobile_score=round(mobile_score, 2),
            indexing_score=round(index_score, 2),
            errors=errors,
            warnings=warnings,
            recommendations=recommendations
        )
    
    def _validate_performance(self, content: Dict) -> tuple:
        errors = []
        warnings = []
        score = 100.0
        
        # LCP check
        lcp = content.get('lcp', 9999)
        if lcp > 4000:
            errors.append(f"LCP too slow: {lcp}ms (should be < 2500ms)")
            score -= 30
        elif lcp > 2500:
            warnings.append(f"LCP needs improvement: {lcp}ms")
            score -= 15
        
        # INP check
        inp = content.get('inp', 9999)
        if inp > 500:
            errors.append(f"INP too slow: {inp}ms (should be < 200ms)")
            score -= 30
        elif inp > 200:
            warnings.append(f"INP needs improvement: {inp}ms")
            score -= 15
        
        # CLS check
        cls = content.get('cls', 999)
        if cls > 0.25:
            errors.append(f"CLS too high: {cls} (should be < 0.1)")
            score -= 25
        elif cls > 0.1:
            warnings.append(f"CLS needs improvement: {cls}")
            score -= 10
        
        return max(0, score), errors, warnings
    
    def _validate_security(self, content: Dict) -> tuple:
        errors = []
        warnings = []
        score = 100.0
        
        # HTTPS check
        url = content.get('canonical_url', '')
        if not url.startswith('https://'):
            errors.append("Site must use HTTPS")
            score -= 50
        
        # TLS version
        tls = content.get('ssl_version', '')
        if tls and tls != 'TLS 1.3':
            warnings.append(f"Consider upgrading to TLS 1.3 (current: {tls})")
            score -= 10
        
        # Security headers
        headers = content.get('security_headers', {})
        if not headers.get('strict-transport-security'):
            warnings.append("Missing HSTS header")
            score -= 10
        if not headers.get('x-content-type-options'):
            warnings.append("Missing X-Content-Type-Options header")
            score -= 5
        
        return max(0, score), errors, warnings
    
    def _validate_mobile(self, content: Dict) -> tuple:
        errors = []
        warnings = []
        score = 100.0
        
        # Mobile-first score
        mobile_score = content.get('mobile_first_score', 0)
        if mobile_score < 50:
            errors.append("Mobile-first score critically low")
            score -= 40
        elif mobile_score < 70:
            warnings.append("Mobile-first score needs improvement")
            score -= 20
        
        # Viewport
        if not content.get('has_viewport_meta'):
            errors.append("Missing viewport meta tag")
            score -= 30
        
        # Font size
        if content.get('uses_small_fonts'):
            warnings.append("Font size may be too small for mobile")
            score -= 10
        
        return max(0, score), errors, warnings
    
    def _validate_indexing(self, content: Dict) -> tuple:
        errors = []
        warnings = []
        score = 100.0
        
        # Robots meta
        robots = content.get('meta_robots', '')
        if 'noindex' in robots.lower():
            errors.append("Page is set to noindex - will not be indexed")
            score -= 50
        
        # Canonical
        if not content.get('canonical_url'):
            warnings.append("Missing canonical URL")
            score -= 15
        
        # XML Sitemap
        if content.get('xml_sitemap_status') == 'not_submitted':
            warnings.append("Page not in XML sitemap")
            score -= 10
        
        return max(0, score), errors, warnings
    
    def _generate_recommendations(self, perf, sec, mobile, index) -> List[str]:
        recs = []
        
        if perf < 70:
            recs.append("Optimize Core Web Vitals: images, JavaScript, CSS")
        if sec < 80:
            recs.append("Enable HTTPS and add security headers")
        if mobile < 70:
            recs.append("Improve mobile experience and viewport setup")
        if index < 80:
            recs.append("Fix indexing issues: canonical, robots, sitemap")
        
        return recs
