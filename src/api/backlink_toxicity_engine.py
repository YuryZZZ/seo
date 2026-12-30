"""Backlink Toxicity, Anchor Diversity & Automated Google Disavow Engine (TASK-093)."""

from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from src.api.schemas import (
    AnchorCategory,
    BacklinkAuditRequest,
    BacklinkAuditResponse,
    BacklinkItem,
    BacklinkPatternCatalogResponse,
    DisavowGenerateRequest,
    DisavowGenerateResponse,
    ToxicityRiskLevel,
    ToxicLinkFlag,
    ToxicSignalType,
)


class BacklinkToxicityEngine:
    """Enterprise engine for auditing inbound backlink toxicity, anchor distribution, and disavow generation."""

    HIGH_RISK_TLDS: List[str] = [
        ".xyz",
        ".top",
        ".click",
        ".buzz",
        ".win",
        ".loan",
        ".stream",
        ".gq",
        ".cf",
        ".tk",
        ".ml",
        ".ga",
        ".work",
        ".date",
        ".racing",
        ".party",
        ".review",
        ".trade",
        ".bid",
        ".download",
        ".vip",
    ]

    TOXIC_ANCHOR_PATTERNS: List[str] = [
        "casino",
        "viagra",
        "cialis",
        "poker",
        "slot",
        "slots",
        "betting",
        "gambling",
        "payday loan",
        "essay writer",
        "fake rolex",
        "cheap replica",
        "hack",
        "crack",
        "porn",
        "adult dating",
        "crypto pump",
        "buy followers",
        "pharma",
        "weight loss pill",
    ]

    GENERIC_ANCHOR_PATTERNS: List[str] = [
        "click here",
        "read more",
        "visit website",
        "learn more",
        "here",
        "source",
        "link",
        "website",
        "this site",
        "view post",
        "homepage",
        "article",
        "check this out",
        "page",
    ]

    RECOMMENDED_ANCHOR_RATIOS: Dict[str, str] = {
        "branded": "40% - 60% (Optimal for brand authority & algorithmic trust)",
        "naked_url": "15% - 25% (Natural user reference citations)",
        "generic": "10% - 20% (Natural reading flow anchors)",
        "partial_match": "10% - 20% (Topical relevance reinforcement)",
        "exact_match": "< 10% (Strictly cap below 15-20% to prevent Penguin / SpamBrain penalty)",
        "empty": "< 5% (Image links without alt tags)",
    }

    HEALTH_SCORE_BANDS: Dict[str, str] = {
        "low": "Score 80.0 - 100.0: Healthy natural backlink profile; no immediate penalty risk.",
        "moderate": "Score 60.0 - 79.9: Moderate toxicity or slight anchor clustering; proactive monitoring recommended.",
        "high": "Score 40.0 - 59.9: High risk; significant spam links or manipulative anchors; disavow recommended.",
        "severe": "Score 0.0 - 39.9: Severe toxicity; extensive link farm or negative SEO exposure; immediate disavow mandatory.",
    }

    @classmethod
    def extract_root_domain(cls, url: str) -> str:
        """Extract root domain without protocol, path, port, or leading 'www.'."""
        if not isinstance(url, str):
            return ""
        cleaned = url.strip()
        if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
            return ""
        try:
            parsed = urlparse(cleaned if "://" in cleaned else f"http://{cleaned}")
            _ = parsed.port
        except ValueError:
            return ""
        host = (parsed.netloc or parsed.path).lower().strip()
        # Strip port
        if ":" in host:
            host = host.split(":")[0]
        if host.startswith("www."):
            host = host[4:]
        return host

    @classmethod
    def categorize_anchor(
        cls,
        anchor: Optional[str],
        brand_names: List[str],
        target_keywords: List[str],
    ) -> AnchorCategory:
        """Classify anchor text into branded, exact match, partial match, generic, naked URL, or empty."""
        if not anchor or not anchor.strip():
            return AnchorCategory.EMPTY

        cleaned = anchor.strip().lower()

        # Check for Naked URL
        if cleaned.startswith("http://") or cleaned.startswith("https://") or cleaned.startswith("www.") or (re.search(r"\.[a-z]{2,}(/|$)", cleaned) and " " not in cleaned):
            return AnchorCategory.NAKED_URL

        # Check for Branded
        normalized_brands = [b.lower().strip() for b in brand_names if b.strip()]
        for brand in normalized_brands:
            if brand and brand in cleaned:
                return AnchorCategory.BRANDED

        # Check for Exact Match commercial keyword
        normalized_keywords = [k.lower().strip() for k in target_keywords if k.strip()]
        for kw in normalized_keywords:
            if kw and cleaned == kw:
                return AnchorCategory.EXACT_MATCH

        # Check for Partial Match commercial keyword
        for kw in normalized_keywords:
            if kw and (kw in cleaned or any(word in cleaned for word in kw.split() if len(word) > 3)):
                return AnchorCategory.PARTIAL_MATCH

        # Check for Generic anchor
        for gen in cls.GENERIC_ANCHOR_PATTERNS:
            if cleaned == gen or cleaned.startswith(f"{gen} ") or cleaned.endswith(f" {gen}"):
                return AnchorCategory.GENERIC

        # Fallback to generic if short or partial
        return AnchorCategory.GENERIC

    @classmethod
    def evaluate_link_toxicity(
        cls,
        link: BacklinkItem,
        spam_threshold: int = 50,
        domain_link_counts: Optional[Dict[str, int]] = None,
    ) -> Optional[ToxicLinkFlag]:
        """Evaluate an individual backlink and flag if toxic patterns or spam thresholds are met."""
        source_domain = cls.extract_root_domain(link.source_url)
        signals: List[ToxicSignalType] = []
        rationales: List[str] = []
        toxicity_score = 0.0

        # 1. Suspicious TLD
        if any(source_domain.endswith(tld) for tld in cls.HIGH_RISK_TLDS):
            signals.append(ToxicSignalType.SUSPICIOUS_TLD)
            rationales.append(f"Originates from high-risk spam TLD ({source_domain.split('.')[-1]})")
            toxicity_score += 35.0

        # 2. Toxic Anchor Pattern
        anchor_lower = (link.anchor_text or "").lower()
        matched_toxic_anchor = next((p for p in cls.TOXIC_ANCHOR_PATTERNS if p in anchor_lower), None)
        if matched_toxic_anchor:
            signals.append(ToxicSignalType.TOXIC_ANCHOR_PATTERN)
            rationales.append(f"Anchor contains toxic pattern '{matched_toxic_anchor}'")
            toxicity_score += 45.0

        # 3. Third-party Spam Score
        if link.spam_score is not None and link.spam_score >= spam_threshold:
            signals.append(ToxicSignalType.HIGH_SPAM_SCORE)
            rationales.append(f"High spam score ({link.spam_score}% >= {spam_threshold}%)")
            toxicity_score += max(30.0, float(link.spam_score))

        # 4. Zero/Low Authority Link Farm
        if link.domain_authority is not None and link.domain_authority <= 5:
            if (link.spam_score is not None and link.spam_score >= 30) or signals:
                signals.append(ToxicSignalType.ZERO_AUTHORITY_FARM)
                rationales.append(f"Near-zero domain authority ({link.domain_authority}) with spam indicators")
                toxicity_score += 25.0

        # 5. Sitewide Blast / High Volume Domain Blast
        if domain_link_counts and domain_link_counts.get(source_domain, 0) >= 15:
            signals.append(ToxicSignalType.SITEWIDE_BLAST)
            rationales.append(f"High-frequency sitewide backlink blast ({domain_link_counts[source_domain]} links)")
            toxicity_score += 20.0

        # If link is dofollow, penalty is amplified
        if link.is_dofollow and signals:
            toxicity_score = min(100.0, toxicity_score * 1.15)
        elif not link.is_dofollow and signals:
            # Nofollow dampens toxicity since Google does not pass direct PageRank
            toxicity_score = max(10.0, toxicity_score * 0.70)

        toxicity_score = round(min(100.0, toxicity_score), 1)

        # Flag threshold: any toxic signal triggered or toxicity_score >= 35.0
        if signals or toxicity_score >= 35.0:
            # Recommend domain disavow if TLD is suspicious, spam score is high, or multiple toxic signals
            scope = "domain" if (
                ToxicSignalType.SUSPICIOUS_TLD in signals
                or ToxicSignalType.HIGH_SPAM_SCORE in signals
                or len(signals) >= 2
            ) else "url"

            return ToxicLinkFlag(
                source_url=link.source_url,
                source_domain=source_domain,
                anchor_text=link.anchor_text or "(empty)",
                toxicity_score=toxicity_score,
                signals=signals,
                recommended_disavow_scope=scope,
                rationale="; ".join(rationales) or "Flagged due to elevated backlink risk score.",
            )

        return None

    @classmethod
    def audit_backlinks(cls, request: BacklinkAuditRequest) -> BacklinkAuditResponse:
        """Run full backlink toxicity audit, compute anchor distribution, and compile disavow candidates."""
        domain = request.domain.strip()
        backlinks = request.backlinks
        total_links = len(backlinks)

        if total_links == 0:
            return BacklinkAuditResponse(
                domain=domain,
                total_backlinks_analyzed=0,
                unique_domains_count=0,
                backlink_health_score=100.0,
                risk_level=ToxicityRiskLevel.LOW,
                dofollow_ratio=1.0,
                anchor_distribution={cat.value: 0.0 for cat in AnchorCategory},
                exact_match_overoptimized=False,
                toxic_links_count=0,
                toxic_links=[],
                disavow_candidate_domains=[],
                recommendations=["No backlinks provided for audit. Profile is baseline clean."],
            )

        # Count referring domains and frequencies
        domain_counts: Dict[str, int] = {}
        for link in backlinks:
            root = cls.extract_root_domain(link.source_url)
            domain_counts[root] = domain_counts.get(root, 0) + 1

        unique_domains_count = len(domain_counts)

        # Classify Anchors
        anchor_counts: Dict[str, int] = {cat.value: 0 for cat in AnchorCategory}
        dofollow_count = 0
        exact_match_dofollow_count = 0

        for link in backlinks:
            if link.is_dofollow:
                dofollow_count += 1
            cat = cls.categorize_anchor(
                anchor=link.anchor_text,
                brand_names=request.brand_names,
                target_keywords=request.target_keywords,
            )
            anchor_counts[cat.value] += 1
            if cat == AnchorCategory.EXACT_MATCH and link.is_dofollow:
                exact_match_dofollow_count += 1

        dofollow_ratio = round(dofollow_count / total_links, 3)
        anchor_distribution = {
            k: round((v / total_links) * 100.0, 1) for k, v in anchor_counts.items()
        }

        # Check over-optimization: exact-match > 15% of dofollow or > 20% overall
        exact_ratio_overall = anchor_distribution.get(AnchorCategory.EXACT_MATCH.value, 0.0)
        exact_ratio_dofollow = (exact_match_dofollow_count / dofollow_count * 100.0) if dofollow_count > 0 else 0.0
        exact_match_overoptimized = exact_ratio_overall > 20.0 or exact_ratio_dofollow > 15.0

        # Evaluate individual link toxicity
        toxic_links: List[ToxicLinkFlag] = []
        disavow_domains: Set[str] = set()

        for link in backlinks:
            flag = cls.evaluate_link_toxicity(
                link=link,
                spam_threshold=request.spam_score_threshold,
                domain_link_counts=domain_counts,
            )
            if flag:
                toxic_links.append(flag)
                if flag.recommended_disavow_scope == "domain" and flag.source_domain:
                    disavow_domains.add(flag.source_domain)

        toxic_links_count = len(toxic_links)
        toxic_ratio = toxic_links_count / total_links

        # Calculate Backlink Health Score (0 - 100)
        # Start at 100.0
        health_score = 100.0
        # Deduct up to 60 points based on toxic link ratio
        health_score -= min(60.0, toxic_ratio * 100.0 * 0.75)
        # Deduct for exact-match commercial anchor over-optimization
        if exact_match_overoptimized:
            health_score -= 15.0
        # Deduct if multiple toxic links are dofollow
        toxic_dofollow = sum(1 for tl in toxic_links if any(l.is_dofollow for l in backlinks if l.source_url == tl.source_url))
        if toxic_dofollow > 0:
            health_score -= min(15.0, (toxic_dofollow / total_links) * 30.0)

        health_score = round(max(0.0, min(100.0, health_score)), 1)

        # Categorize Risk Level
        if health_score >= 80.0:
            risk_level = ToxicityRiskLevel.LOW
        elif health_score >= 60.0:
            risk_level = ToxicityRiskLevel.MODERATE
        elif health_score >= 40.0:
            risk_level = ToxicityRiskLevel.HIGH
        else:
            risk_level = ToxicityRiskLevel.SEVERE

        # Generate Strategic Recommendations
        recommendations = cls.generate_recommendations(
            health_score=health_score,
            risk_level=risk_level,
            exact_overoptimized=exact_match_overoptimized,
            exact_ratio=exact_ratio_overall,
            toxic_count=toxic_links_count,
            disavow_domains_count=len(disavow_domains),
        )

        return BacklinkAuditResponse(
            domain=domain,
            total_backlinks_analyzed=total_links,
            unique_domains_count=unique_domains_count,
            backlink_health_score=health_score,
            risk_level=risk_level,
            dofollow_ratio=dofollow_ratio,
            anchor_distribution=anchor_distribution,
            exact_match_overoptimized=exact_match_overoptimized,
            toxic_links_count=toxic_links_count,
            toxic_links=toxic_links,
            disavow_candidate_domains=sorted(list(disavow_domains)),
            recommendations=recommendations,
        )

    @classmethod
    def generate_recommendations(
        cls,
        health_score: float,
        risk_level: ToxicityRiskLevel,
        exact_overoptimized: bool,
        exact_ratio: float,
        toxic_count: int,
        disavow_domains_count: int,
    ) -> List[str]:
        """Formulate tailored remediation actions based on audit findings."""
        recs: List[str] = []

        if risk_level == ToxicityRiskLevel.SEVERE:
            recs.append(
                f"CRITICAL DISAVOW REQUIRED: Backlink health is at {health_score}/100. Immediate submission of disavow.txt to Google Search Console is required to prevent or recover from manual/algorithmic link spam penalties."
            )
        elif risk_level == ToxicityRiskLevel.HIGH:
            recs.append(
                f"ELEVATED TOXICITY WARNING: Identified {toxic_count} suspicious backlinks across {disavow_domains_count} domains. Generate and submit a disavow file."
            )
        elif risk_level == ToxicityRiskLevel.MODERATE:
            recs.append(
                "MONITORING ADVISORY: Minor toxic link patterns detected. Review candidate domains and purge low-grade scraper referrals."
            )
        else:
            recs.append(
                "CLEAN BACKLINK PROFILE: Profile shows high natural authority and negligible spam signals."
            )

        if exact_overoptimized:
            recs.append(
                f"ANCHOR TEXT REBALANCING: Exact-match commercial anchors represent {exact_ratio}% of the profile (healthy ceiling is < 10%). Diversify new link acquisition with branded, naked URL, and topical conversational phrases."
            )

        if disavow_domains_count > 0:
            recs.append(
                f"DOMAIN-LEVEL DISAVOW: Add {disavow_domains_count} root domains using the 'domain:' directive rather than individual URLs for comprehensive scraper neutralization."
            )

        recs.append(
            "NATURAL LINK ACQUISITION: Focus future digital PR and authority building on editorial mentions, unique research data, and high-trust topical publications."
        )

        return recs

    @classmethod
    def generate_disavow_file(cls, request: DisavowGenerateRequest) -> DisavowGenerateResponse:
        """Create RFC-compliant Google Search Console disavow.txt format."""
        domain = cls.extract_root_domain(request.domain) or request.domain.strip()
        now_utc = datetime.now(timezone.utc)
        timestamp_str = now_utc.strftime("%Y-%m-%d %H:%M:%S UTC")

        # Clean and deduplicate domains
        clean_domains: List[str] = []
        seen_domains: Set[str] = set()
        for d in request.disavow_domains:
            root = cls.extract_root_domain(d)
            if root and root not in seen_domains and root != domain:
                seen_domains.add(root)
                clean_domains.append(root)

        clean_domains.sort()

        # Clean and deduplicate URLs
        clean_urls: List[str] = []
        seen_urls: Set[str] = set()
        for u in request.disavow_urls:
            url_str = u.strip()
            if url_str and url_str not in seen_urls:
                seen_urls.add(url_str)
                clean_urls.append(url_str)

        clean_urls.sort()

        # Build Google Disavow Text Lines
        lines: List[str] = [
            "# Google Search Console Disavow File",
            f"# Target Domain: {domain}",
            f"# Generated at: {timestamp_str}",
            f"# Directives: {len(clean_domains)} domain rules, {len(clean_urls)} URL rules",
        ]

        if request.comments:
            lines.append(f"# Notes: {request.comments.strip()}")

        lines.append("#")
        lines.append("# Instructions: Upload this file directly to Google Search Console Disavow Tool.")
        lines.append("# Syntax: lines beginning with '#' are ignored. Use 'domain:example.com' for domain-level disavow.")
        lines.append("")

        if clean_domains:
            lines.append("# --- Domain Directives ---")
            for d in clean_domains:
                lines.append(f"domain:{d}")
            lines.append("")

        if clean_urls:
            lines.append("# --- Exact URL Directives ---")
            for u in clean_urls:
                lines.append(u)
            lines.append("")

        content = "\n".join(lines).strip() + "\n"
        date_stamp = now_utc.strftime("%Y%m%d")
        filename = f"disavow-{domain.replace('.', '-')}-{date_stamp}.txt"

        return DisavowGenerateResponse(
            domain=domain,
            filename=filename,
            disavow_content=content,
            total_rules=len(clean_domains) + len(clean_urls),
            domain_rules_count=len(clean_domains),
            url_rules_count=len(clean_urls),
            generated_at=now_utc,
        )

    @classmethod
    def get_catalog(cls) -> BacklinkPatternCatalogResponse:
        """Return catalog of high-risk TLDs, toxic anchor patterns, and safety guidelines."""
        return BacklinkPatternCatalogResponse(
            high_risk_tlds=cls.HIGH_RISK_TLDS,
            toxic_anchor_patterns=cls.TOXIC_ANCHOR_PATTERNS,
            recommended_anchor_ratios=cls.RECOMMENDED_ANCHOR_RATIOS,
            health_score_bands=cls.HEALTH_SCORE_BANDS,
        )
