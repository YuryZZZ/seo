"""
E-E-A-T & Brand Authority Evaluation Engine (TASK-086).
Evaluates content against Google's Search Quality Rater Guidelines & GEO requirements:
Experience, Expertise, Authoritativeness, and Trustworthiness with dynamic YMYL scaling.
"""

from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from src.api.schemas import (
    AuthorAuditRequest,
    AuthorAuditResponse,
    EEATBenchmarkResponse,
    EEATContentInput,
    EEATEvaluationResponse,
    EEATPillarScore,
    EEATPillarStatus,
    YMYLLevel,
)

# ---------------------------------------------------------------------------
# Authority Domain Catalogs & Entity Dictionaries
# ---------------------------------------------------------------------------

AUTHORITATIVE_TLDS = {".gov", ".edu", ".mil"}

AUTHORITATIVE_DOMAINS = {
    "doi.org",
    "nih.gov",
    "ncbi.nlm.nih.gov",
    "cdc.gov",
    "who.int",
    "fda.gov",
    "nature.com",
    "nejm.org",
    "thelancet.com",
    "sciencedirect.com",
    "ieee.org",
    "acm.org",
    "sec.gov",
    "federalreserve.gov",
    "reuters.com",
    "bloomberg.com",
    "wsj.com",
    "nytimes.com",
    "bbc.com",
    "bbc.co.uk",
    "wikipedia.org",
    "wikidata.org",
    "statista.com",
    "arxiv.org",
    "pubmed.ncbi.nlm.nih.gov",
    "mayoclinic.org",
    "webmd.com",
    "clevelandclinic.org",
    "ft.com",
    "economist.com",
    "forbes.com",
    "harvard.edu",
    "mit.edu",
    "stanford.edu",
}

VERIFIED_PROFILE_DOMAINS = {
    "linkedin.com": "LinkedIn",
    "scholar.google.com": "Google Scholar",
    "orcid.org": "ORCID",
    "researchgate.net": "ResearchGate",
    "wikidata.org": "Wikidata",
    "wikipedia.org": "Wikipedia",
    "crunchbase.com": "Crunchbase",
    "github.com": "GitHub",
    "twitter.com": "X/Twitter",
    "x.com": "X/Twitter",
}

ACCREDITED_CREDENTIALS = {
    "md", "phd", "jd", "do", "rn", "pharmd", "pe", "cpa", "cfa", "ms",
    "msc", "ma", "mba", "mph", "dds", "dvm", "esq", "dr", "professor",
    "facc", "facp", "chfc", "cfp", "pmp",
}

YMYL_KEYWORDS: Dict[str, Set[str]] = {
    "health": {
        "symptom", "diagnosis", "treatment", "medication", "dosage", "surgery",
        "disease", "clinical", "physician", "therapy", "vaccine", "cardiac",
        "oncology", "pediatric", "prescription", "cancer", "diabetes", "blood pressure",
        "side effects", "dosage", "infection", "mental health", "depression",
    },
    "finance": {
        "investment", "stock", "portfolio", "cryptocurrency", "mortgage",
        "interest rate", "retirement", "401k", "tax", "banking", "mutual fund",
        "loan", "debt", "financial advisor", "crypto", "dividend", "etf", "securities",
        "credit score", "ira", "insurance policy",
    },
    "legal": {
        "attorney", "lawsuit", "statute", "litigation", "court", "liability",
        "contract", "criminal", "custody", "bankruptcy", "legal advice", "plaintiff",
        "defendant", "settlement", "tort", "injunction", "arbitration",
    },
    "civics_safety": {
        "disaster", "emergency", "evacuation", "voting", "election", "government benefits",
        "passport", "public safety", "hazard", "social security", "medicare", "fema",
    },
}

FIRSTHAND_PROOF_PATTERNS = [
    r"\bin our testing\b",
    r"\bwe tested\b",
    r"\bwe evaluated\b",
    r"\bin my testing\b",
    r"\bhands-on\b",
    r"\bour test bench\b",
    r"\bin our lab\b",
    r"\bin our experience\b",
    r"\bwe measured\b",
    r"\bwe noticed\b",
    r"\bcase study\b",
    r"\bin our trials\b",
    r"\bin my clinical practice\b",
    r"\bwe found that\b",
    r"\bduring our evaluation\b",
    r"\bwe spent \d+ (?:hours|days|weeks)\b",
    r"\bour team tested\b",
    r"\bin our hands-on review\b",
]

EDITORIAL_REVIEW_PATTERNS = [
    r"\bmedically reviewed by\b",
    r"\bfact-checked by\b",
    r"\breviewed by\b",
    r"\bedited by\b",
    r"\bverified by\b",
    r"\bexpert review\b",
    r"\bpeer reviewed\b",
]


class EEATEngine:
    """
    Automated E-E-A-T and Brand Authority Evaluation Engine.
    """

    # -----------------------------------------------------------------------
    # YMYL Detection & Dynamic Weights
    # -----------------------------------------------------------------------

    @classmethod
    def classify_ymyl(
        cls,
        text: str,
        category_hint: Optional[str] = None,
        title: Optional[str] = None,
    ) -> Tuple[YMYLLevel, List[str]]:
        """
        Classify content YMYL sensitivity level and return detected triggering keywords.
        """
        combined = f"{title or ''} {text}".lower()
        detected_keywords: List[str] = []

        # Check keyword presence
        for category, kws in YMYL_KEYWORDS.items():
            for kw in kws:
                if re.search(rf"\b{re.escape(kw)}\b", combined):
                    detected_keywords.append(kw)

        kw_count = len(detected_keywords)
        hint_lower = (category_hint or "").lower().strip()

        # Decision tree
        if hint_lower in ("health", "medical", "finance", "legal"):
            if kw_count >= 5:
                return YMYLLevel.CRITICAL, detected_keywords
            elif kw_count >= 2:
                return YMYLLevel.HIGH, detected_keywords
            else:
                return YMYLLevel.MODERATE, detected_keywords

        if kw_count >= 8:
            return YMYLLevel.CRITICAL, detected_keywords
        elif kw_count >= 4:
            return YMYLLevel.HIGH, detected_keywords
        elif kw_count >= 2:
            return YMYLLevel.MODERATE, detected_keywords
        elif kw_count == 1:
            return YMYLLevel.LOW, detected_keywords
        else:
            return YMYLLevel.NONE, detected_keywords

    @classmethod
    def get_weights_for_ymyl(cls, ymyl_level: YMYLLevel) -> Dict[str, float]:
        """
        Return pillar weight distribution scaled by YMYL sensitivity.
        """
        if ymyl_level == YMYLLevel.CRITICAL:
            return {
                "experience": 0.05,
                "expertise": 0.40,
                "authoritativeness": 0.25,
                "trustworthiness": 0.30,
            }
        elif ymyl_level == YMYLLevel.HIGH:
            return {
                "experience": 0.10,
                "expertise": 0.35,
                "authoritativeness": 0.25,
                "trustworthiness": 0.30,
            }
        elif ymyl_level == YMYLLevel.MODERATE:
            return {
                "experience": 0.15,
                "expertise": 0.30,
                "authoritativeness": 0.25,
                "trustworthiness": 0.30,
            }
        else:  # LOW or NONE
            return {
                "experience": 0.25,
                "expertise": 0.25,
                "authoritativeness": 0.25,
                "trustworthiness": 0.25,
            }

    # -----------------------------------------------------------------------
    # Pillar Evaluation Algorithms
    # -----------------------------------------------------------------------

    @classmethod
    def evaluate_experience(cls, input_data: EEATContentInput, ymyl_level: YMYLLevel) -> EEATPillarScore:
        """
        Evaluate Experience pillar (firsthand proof, original observations, test bench).
        """
        text = input_data.content_text.lower()
        score = 25.0  # baseline
        strengths: List[str] = []
        gaps: List[str] = []

        # 1. Firsthand proof phrases
        matched_proofs = [p for p in FIRSTHAND_PROOF_PATTERNS if re.search(p, text)]
        if matched_proofs:
            boost = min(40.0, len(matched_proofs) * 15.0)
            score += boost
            strengths.append(f"Contains {len(matched_proofs)} direct firsthand testing/observation signal(s)")
        else:
            gaps.append("Lacks explicit firsthand testing, hands-on trials, or case study phraseology")

        # 2. First-person narrative presence ("we", "our", "I", "my")
        fp_matches = re.findall(r"\b(we|our|i|my|us)\b", text)
        if len(fp_matches) >= 5:
            score += 15.0
            strengths.append("Strong first-person observational perspective")
        elif len(fp_matches) >= 2:
            score += 8.0
        else:
            gaps.append("Minimal first-person observational framing")

        # 3. Quantitative benchmark / measurement signals
        unit_matches = re.findall(r"\b\d+(?:\.\d+)?\s*(?:%|ms|fps|hours|days|times|dollars|\$|ghz|gb|mb)\b", text)
        if len(unit_matches) >= 4:
            score += 20.0
            strengths.append(f"Rich quantitative measurements and benchmark metrics ({len(unit_matches)} data points)")
        elif len(unit_matches) >= 1:
            score += 10.0
        else:
            gaps.append("No specific quantitative measurements or benchmark figures found")

        final_score = min(100.0, max(0.0, round(score, 1)))
        status = cls._determine_status(final_score)
        weights = cls.get_weights_for_ymyl(ymyl_level)

        return EEATPillarScore(
            pillar="Experience",
            score=final_score,
            status=status,
            weight=weights["experience"],
            strengths=strengths,
            gaps=gaps,
        )

    @classmethod
    def evaluate_expertise(cls, input_data: EEATContentInput, ymyl_level: YMYLLevel) -> EEATPillarScore:
        """
        Evaluate Expertise pillar (author qualifications, credentials, peer/editorial review).
        """
        text = input_data.content_text.lower()
        score = 20.0
        strengths: List[str] = []
        gaps: List[str] = []

        # 1. Author Credentials
        recognized_creds = []
        for cred in input_data.author_credentials:
            cleaned = cred.lower().replace(".", "").strip()
            if cleaned in ACCREDITED_CREDENTIALS or len(cleaned) >= 2:
                recognized_creds.append(cred)

        if recognized_creds:
            score += 35.0
            strengths.append(f"Verified author credentials present: {', '.join(recognized_creds)}")
        else:
            gaps.append("No professional degrees or accredited credentials/certifications listed for author")

        # 2. Editorial / Medical / Fact-check review attribution
        review_matches = [p for p in EDITORIAL_REVIEW_PATTERNS if re.search(p, text)]
        if review_matches:
            score += 25.0
            strengths.append("Explicit editorial, fact-checking, or professional review attribution present")
        elif input_data.has_editorial_policy:
            score += 12.0
            strengths.append("Published editorial review policy declared")
        else:
            gaps.append("No editorial fact-checking or secondary expert review attribution")

        # 3. Author Biography Depth
        bio = (input_data.author_bio or "").strip()
        bio_words = len(bio.split())
        if bio_words >= 40:
            score += 20.0
            strengths.append(f"Comprehensive author biography ({bio_words} words)")
        elif bio_words >= 15:
            score += 10.0
            strengths.append("Author bio snippet present")
        else:
            gaps.append("Author biography missing or lacks depth (< 15 words)")

        final_score = min(100.0, max(0.0, round(score, 1)))
        status = cls._determine_status(final_score)
        weights = cls.get_weights_for_ymyl(ymyl_level)

        return EEATPillarScore(
            pillar="Expertise",
            score=final_score,
            status=status,
            weight=weights["expertise"],
            strengths=strengths,
            gaps=gaps,
        )

    @classmethod
    def evaluate_authoritativeness(cls, input_data: EEATContentInput, ymyl_level: YMYLLevel) -> EEATPillarScore:
        """
        Evaluate Authoritativeness (outbound citations, .gov/.edu sources, sameAs profiles).
        """
        score = 20.0
        strengths: List[str] = []
        gaps: List[str] = []

        # 1. Outbound authoritative link citation analysis
        authoritative_links = []
        for link in input_data.outbound_links:
            try:
                parsed = urlparse(link)
                netloc = parsed.netloc.lower()
                # Check domain catalog
                if any(netloc == auth or netloc.endswith(f".{auth}") for auth in AUTHORITATIVE_DOMAINS):
                    authoritative_links.append(link)
                elif any(netloc.endswith(tld) for tld in AUTHORITATIVE_TLDS):
                    authoritative_links.append(link)
            except Exception:
                continue

        unique_auth_count = len(set(authoritative_links))
        if unique_auth_count >= 3:
            score += 35.0
            strengths.append(f"Strong citation profile with {unique_auth_count} authoritative external references (.gov/.edu/journals)")
        elif unique_auth_count >= 1:
            score += 20.0
            strengths.append(f"Contains {unique_auth_count} recognized authoritative external reference(s)")
        else:
            gaps.append("Lacks outbound citations to primary authority domains (.gov, .edu, peer-reviewed journals)")

        # 2. Citation density per 1,000 words
        word_count = len(input_data.content_text.split())
        if word_count > 0:
            citations_per_k = (len(input_data.outbound_links) / word_count) * 1000.0
            if citations_per_k >= 2.5:
                score += 20.0
                strengths.append(f"Optimal citation density ({citations_per_k:.1f} references per 1,000 words)")
            elif citations_per_k >= 1.0:
                score += 10.0
            else:
                gaps.append("Low overall citation density (< 1.0 references per 1,000 words)")

        # 3. Verified Author sameAs Authority Profiles
        verified_profiles = []
        for url in input_data.author_same_as:
            for domain, name in VERIFIED_PROFILE_DOMAINS.items():
                if domain in url.lower():
                    verified_profiles.append(name)
                    break

        if len(verified_profiles) >= 2:
            score += 25.0
            strengths.append(f"Author linked to authority platforms: {', '.join(set(verified_profiles))}")
        elif len(verified_profiles) == 1:
            score += 15.0
            strengths.append(f"Author linked to verified platform: {verified_profiles[0]}")
        else:
            gaps.append("No verified author entity authority profiles (Google Scholar, ORCID, LinkedIn, Wikidata)")

        final_score = min(100.0, max(0.0, round(score, 1)))
        status = cls._determine_status(final_score)
        weights = cls.get_weights_for_ymyl(ymyl_level)

        return EEATPillarScore(
            pillar="Authoritativeness",
            score=final_score,
            status=status,
            weight=weights["authoritativeness"],
            strengths=strengths,
            gaps=gaps,
        )

    @classmethod
    def evaluate_trustworthiness(cls, input_data: EEATContentInput, ymyl_level: YMYLLevel) -> EEATPillarScore:
        """
        Evaluate Trustworthiness (transparency, contact info, policies, affiliate disclosures, date freshness).
        """
        score = 15.0
        strengths: List[str] = []
        gaps: List[str] = []

        # 1. Author Name & Identity Transparency
        if input_data.author_name and len(input_data.author_name.strip()) >= 2:
            score += 15.0
            strengths.append(f"Clear author identity attribution: {input_data.author_name.strip()}")
        else:
            gaps.append("Anonymous publication or missing clear author attribution")

        # 2. Contact Page
        if input_data.has_contact_page:
            score += 15.0
            strengths.append("Accessible direct contact and organization support page")
        else:
            gaps.append("Missing or unverified direct contact page")

        # 3. Privacy Policy & Terms
        if input_data.has_privacy_policy:
            score += 15.0
            strengths.append("Published privacy policy and data governance terms")
        else:
            gaps.append("Missing published privacy policy or user terms")

        # 4. Editorial Policy
        if input_data.has_editorial_policy:
            score += 15.0
            strengths.append("Published editorial standards and correction guidelines")
        else:
            gaps.append("Missing public editorial guidelines or correction policies")

        # 5. Commercial / Affiliate Disclosure
        text_lower = input_data.content_text.lower()
        has_commercial_signals = any(w in text_lower for w in ["buy now", "affiliate", "price", "discount", "commission", "best price", "amazon"])
        if has_commercial_signals:
            if input_data.has_affiliate_disclosure:
                score += 15.0
                strengths.append("Transparent commercial and affiliate partnership disclosure")
            else:
                score -= 10.0
                gaps.append("Commercial intent detected without transparent affiliate/sponsorship disclosure")
        else:
            score += 15.0  # Non-commercial clean informational

        # 6. Published Date Freshness
        if input_data.published_date:
            score += 10.0
            strengths.append(f"Clear content publication or revision date ({input_data.published_date})")
        else:
            gaps.append("Missing explicit publication or last updated date")

        final_score = min(100.0, max(0.0, round(score, 1)))
        status = cls._determine_status(final_score)
        weights = cls.get_weights_for_ymyl(ymyl_level)

        return EEATPillarScore(
            pillar="Trustworthiness",
            score=final_score,
            status=status,
            weight=weights["trustworthiness"],
            strengths=strengths,
            gaps=gaps,
        )

    # -----------------------------------------------------------------------
    # Comprehensive Evaluation Orchestrator
    # -----------------------------------------------------------------------

    @classmethod
    def evaluate_content(cls, input_data: EEATContentInput) -> EEATEvaluationResponse:
        """
        Execute full multi-pillar E-E-A-T evaluation with dynamic YMYL scaling and recommendations.
        """
        ymyl_level, ymyl_kws = cls.classify_ymyl(
            text=input_data.content_text,
            category_hint=input_data.category_hint,
            title=input_data.title,
        )

        p_exp = cls.evaluate_experience(input_data, ymyl_level)
        p_exp_t = cls.evaluate_expertise(input_data, ymyl_level)
        p_auth = cls.evaluate_authoritativeness(input_data, ymyl_level)
        p_trust = cls.evaluate_trustworthiness(input_data, ymyl_level)

        pillars = {
            "Experience": p_exp,
            "Expertise": p_exp_t,
            "Authoritativeness": p_auth,
            "Trustworthiness": p_trust,
        }

        # Weighted composite score
        overall_score = round(
            p_exp.score * p_exp.weight
            + p_exp_t.score * p_exp_t.weight
            + p_auth.score * p_auth.weight
            + p_trust.score * p_trust.weight,
            1,
        )

        critical_issues: List[str] = []
        recommendations: List[str] = []

        # YMYL Enforcement Guardrails
        if ymyl_level in (YMYLLevel.HIGH, YMYLLevel.CRITICAL):
            if p_exp_t.score < 60.0:
                critical_issues.append("High YMYL content with deficient expertise credentials (< 60.0 score)")
            if p_trust.score < 60.0:
                critical_issues.append("High YMYL content lacking required trust signals (contact, privacy, editorial)")

        if not input_data.author_name:
            critical_issues.append("Unattributed author (anonymous publishing severely harms E-E-A-T)")

        # Compile Recommendations from Gaps
        for p in pillars.values():
            for gap in p.gaps:
                recommendations.append(f"[{p.pillar}] {gap}")

        # Suggested Schema.org Person JSON-LD
        suggested_schema = cls._generate_author_schema(
            author_name=input_data.author_name or "Editorial Staff",
            author_bio=input_data.author_bio,
            author_credentials=input_data.author_credentials,
            same_as=input_data.author_same_as,
        )

        return EEATEvaluationResponse(
            overall_score=overall_score,
            ymyl_level=ymyl_level,
            ymyl_detected_keywords=ymyl_kws,
            pillars=pillars,
            critical_issues=critical_issues,
            recommendations=recommendations[:8],  # Top prioritized recommendations
            suggested_author_schema=suggested_schema,
        )

    # -----------------------------------------------------------------------
    # Author Entity Audit
    # -----------------------------------------------------------------------

    @classmethod
    def audit_author(cls, request: AuthorAuditRequest) -> AuthorAuditResponse:
        """
        Deep entity audit for an individual content creator or organization.
        """
        score = 20.0
        verified_platforms: List[str] = []
        missing_signals: List[str] = []
        recommendations: List[str] = []

        # 1. Credentials
        valid_creds = [c for c in request.credentials if c.lower().replace(".", "").strip() in ACCREDITED_CREDENTIALS or len(c) >= 2]
        if valid_creds:
            score += 30.0
        else:
            missing_signals.append("No accredited professional credentials (MD, PhD, CFA, PE, etc.)")
            recommendations.append("Add accredited professional certifications and degrees to author profile")

        # 2. sameAs Links
        for link in request.same_as_links:
            for domain, name in VERIFIED_PROFILE_DOMAINS.items():
                if domain in link.lower():
                    verified_platforms.append(name)
                    break

        unique_platforms = list(set(verified_platforms))
        if len(unique_platforms) >= 3:
            score += 25.0
        elif len(unique_platforms) >= 1:
            score += 15.0
        else:
            missing_signals.append("No authoritative entity identity links (Google Scholar, ORCID, LinkedIn, Wikidata)")
            recommendations.append("Link author entity to verified scholarly or professional registries (ORCID, LinkedIn, Wikidata)")

        # 3. Publications
        if request.publications_count >= 5:
            score += 15.0
        elif request.publications_count >= 1:
            score += 8.0
        else:
            missing_signals.append("No documented peer-reviewed or industry publications")

        # 4. Bio Depth
        bio_len = len((request.bio or "").split())
        if bio_len >= 40:
            score += 10.0
        elif bio_len >= 15:
            score += 5.0
        else:
            missing_signals.append("Author bio is brief or absent (< 15 words)")
            recommendations.append("Expand author bio to detail industry background, years of experience, and domain expertise")

        authority_score = min(100.0, max(0.0, round(score, 1)))

        # Credential Level Classification
        if authority_score >= 80.0:
            cred_level = "ACADEMIC_AUTHORITATIVE"
        elif authority_score >= 60.0:
            cred_level = "EXPERT"
        elif authority_score >= 40.0:
            cred_level = "BASIC"
        else:
            cred_level = "NONE"

        json_schema = cls._generate_author_schema(
            author_name=request.author_name,
            author_bio=request.bio,
            author_credentials=request.credentials,
            same_as=request.same_as_links,
        )

        return AuthorAuditResponse(
            author_name=request.author_name,
            authority_score=authority_score,
            credential_level=cred_level,
            verified_same_as_platforms=unique_platforms,
            missing_signals=missing_signals,
            recommendations=recommendations,
            json_ld_schema=json_schema,
        )

    # -----------------------------------------------------------------------
    # Benchmarks & Schemas
    # -----------------------------------------------------------------------

    @classmethod
    def get_benchmarks(cls) -> EEATBenchmarkResponse:
        """
        Return target industry benchmark scores and YMYL weight allocations.
        """
        return EEATBenchmarkResponse(
            industry_benchmarks={
                "Health & Medical": 85.0,
                "Personal Finance & Investing": 82.0,
                "Legal & Civil Rights": 82.0,
                "Software & Technology Reviews": 75.0,
                "General B2B SaaS & Marketing": 70.0,
                "Lifestyle & Consumer Goods": 65.0,
            },
            weights_by_ymyl={
                "none": {"experience": 0.25, "expertise": 0.25, "authoritativeness": 0.25, "trustworthiness": 0.25},
                "low": {"experience": 0.25, "expertise": 0.25, "authoritativeness": 0.25, "trustworthiness": 0.25},
                "moderate": {"experience": 0.15, "expertise": 0.30, "authoritativeness": 0.25, "trustworthiness": 0.30},
                "high": {"experience": 0.10, "expertise": 0.35, "authoritativeness": 0.25, "trustworthiness": 0.30},
                "critical": {"experience": 0.05, "expertise": 0.40, "authoritativeness": 0.25, "trustworthiness": 0.30},
            },
            evaluation_rubric={
                "Experience": "Evaluates firsthand testing, hands-on trials, laboratory measurements, and direct observational proof.",
                "Expertise": "Measures author degrees, accredited certifications, technical terminology mastery, and secondary peer review.",
                "Authoritativeness": "Audits outbound citations to primary authority domains (.gov, .edu, journals) and citation density per 1,000 words.",
                "Trustworthiness": "Checks organizational transparency, direct contact, privacy governance, affiliate disclosures, and publication freshness.",
            },
        )

    @classmethod
    def _determine_status(cls, score: float) -> EEATPillarStatus:
        if score >= 80.0:
            return EEATPillarStatus.EXCELLENT
        elif score >= 55.0:
            return EEATPillarStatus.ADEQUATE
        elif score >= 35.0:
            return EEATPillarStatus.DEFICIENT
        else:
            return EEATPillarStatus.CRITICAL_RISK

    @classmethod
    def _generate_author_schema(
        cls,
        author_name: str,
        author_bio: Optional[str] = None,
        author_credentials: Optional[List[str]] = None,
        same_as: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        schema: Dict[str, Any] = {
            "@context": "https://schema.org",
            "@type": "Person",
            "name": author_name,
        }
        if author_bio:
            schema["description"] = author_bio
        if same_as:
            schema["sameAs"] = same_as
        if author_credentials:
            schema["hasCredential"] = [
                {"@type": "EducationalOccupationalCredential", "credentialCategory": cred}
                for cred in author_credentials
            ]
        return schema
