"""
EEAT 2025 Research Module
Analyzes E-E-A-T (Experience, Expertise, Authoritativeness, Trustworthiness) signals.
"""
from typing import Dict, Any, List
from dataclasses import dataclass
from .base import BaseResearcher, ResearchResult

@dataclass
class EEATSignals:
    experience_score: int  # 0-100
    expertise_score: int   # 0-100
    authoritativeness_score: int  # 0-100
    trustworthiness_score: int  # 0-100
    overall_eeat_score: float
    author_credentials: List[str]
    citation_count: int
    backlink_quality: float

class EEAT2025Researcher(BaseResearcher):
    topic = "eeat_2025"
    
    # 2025 EEAT Criteria
    EXPERIENCE_INDICATORS = [
        "first_person_account", "case_study", "original_research",
        "personal_testing", "user_testimonials", "behind_the_scenes"
    ]
    
    EXPERTISE_INDICATORS = [
        "author_bio", "credentials", "certifications", "years_experience",
        "published_works", "speaking_engagements", "academic_background"
    ]
    
    AUTHORITY_INDICATORS = [
        "domain_authority", "page_authority", "backlinks", "mentions",
        "social_followers", "industry_recognition"
    ]
    
    TRUST_INDICATORS = [
        "https", "contact_page", "about_page", "privacy_policy",
        "terms_of_service", "reviews", "corrections_policy"
    ]
    
    def run(self, row: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze EEAT signals for content."""
        
        content = row.get("post_content", "")
        author_bio = row.get("author_bio", "")
        url = row.get("canonical_url", "")
        
        # Calculate scores
        experience = self._score_experience(content)
        expertise = self._score_expertise(author_bio, content)
        authority = self._score_authority(row)
        trust = self._score_trust(url, row)
        
        overall = (experience + expertise + authority + trust) / 4
        
        signals = EEATSignals(
            experience_score=experience,
            expertise_score=expertise,
            authoritativeness_score=authority,
            trustworthiness_score=trust,
            overall_eeat_score=round(overall, 2),
            author_credentials=self._extract_credentials(author_bio),
            citation_count=row.get("external_citations_count", 0),
            backlink_quality=row.get("backlink_quality_score", 0.0)
        )
        
        recommendations = self._generate_recommendations(signals)
        
        return ResearchResult(
            topic=self.topic,
            status="analyzed",
            signals=signals.__dict__,
            recommendations=recommendations,
            sources=[{"type": "google_quality_guidelines", "version": "2025"}]
        ).to_dict()
    
    def _score_experience(self, content: str) -> int:
        score = 0
        content_lower = content.lower()
        for indicator in self.EXPERIENCE_INDICATORS:
            if indicator.replace("_", " ") in content_lower:
                score += 15
        return min(100, score)
    
    def _score_expertise(self, author_bio: str, content: str) -> int:
        score = 30  # Base score
        combined = (author_bio + " " + content).lower()
        for indicator in self.EXPERTISE_INDICATORS:
            if indicator.replace("_", " ") in combined:
                score += 10
        return min(100, score)
    
    def _score_authority(self, row: Dict) -> int:
        score = row.get("domain_authority", 30)
        backlinks = row.get("backlinks_count", 0)
        score += min(30, backlinks // 10)
        return min(100, score)
    
    def _score_trust(self, url: str, row: Dict) -> int:
        score = 0
        if url.startswith("https"):
            score += 25
        if row.get("has_contact_page", False):
            score += 20
        if row.get("has_about_page", False):
            score += 20
        if row.get("has_privacy_policy", False):
            score += 15
        if row.get("has_reviews", False):
            score += 20
        return min(100, score)
    
    def _extract_credentials(self, author_bio: str) -> List[str]:
        credentials = []
        keywords = ["PhD", "MD", "MBA", "CPA", "certified", "award", "expert"]
        for kw in keywords:
            if kw.lower() in author_bio.lower():
                credentials.append(kw)
        return credentials
    
    def _generate_recommendations(self, signals: EEATSignals) -> List[str]:
        recs = []
        if signals.experience_score < 50:
            recs.append("Add first-person experience examples or case studies")
        if signals.expertise_score < 50:
            recs.append("Enhance author bio with credentials and expertise")
        if signals.authoritativeness_score < 50:
            recs.append("Build high-quality backlinks from authoritative sources")
        if signals.trustworthiness_score < 50:
            recs.append("Add contact page, about page, and privacy policy")
        return recs
