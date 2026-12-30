import math
import difflib
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Any, Optional
import logging

logger = logging.getLogger(__name__)


def _parse_utc_iso(iso_str: str) -> datetime:
    """Parse an ISO-8601 timestamp (naive, `Z`, or offset-aware) into UTC-aware datetime."""
    cleaned = iso_str.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class ContentDecayAnalyzer:
    """
    Analyzes historical search performance metrics to identify decay trends
    and calculate freshness/traffic loss scores.
    """
    def __init__(self, time_decay_half_life_days: float = 180.0):
        # lambda = ln(2) / half_life
        self.decay_lambda = math.log(2.0) / time_decay_half_life_days

    def calculate_time_decay(self, last_modified_iso: str) -> float:
        """
        Calculates freshness decay score using an exponential decay model:
        Decay = 1.0 - exp(-lambda * days_elapsed)
        """
        now_dt = datetime.now(timezone.utc)
        try:
            last_mod = _parse_utc_iso(last_modified_iso)
        except Exception:
            # Fallback to current date minus 1 year if invalid format
            last_mod = now_dt - timedelta(days=365)

        elapsed_days = (now_dt - last_mod).days
        elapsed_days = max(0, elapsed_days)
        
        # Exponential decay factor: 0.0 at day 0, approaches 1.0 as time passes
        decay_factor = 1.0 - math.exp(-self.decay_lambda * elapsed_days)
        return round(decay_factor, 4)

    def calculate_traffic_drop(self, current_30_clicks: int, baseline_90_clicks: int) -> float:
        """
        Calculates the percentage traffic drop relative to the baseline.
        The baseline is adjusted to 30-day equivalents.
        """
        if baseline_90_clicks <= 0:
            return 0.0
            
        # Adjust 90-day baseline to a 30-day equivalent
        baseline_30_equiv = baseline_90_clicks / 3.0
        
        if current_30_clicks >= baseline_30_equiv:
            return 0.0
            
        drop = (baseline_30_equiv - current_30_clicks) / baseline_30_equiv
        return round(drop, 4)

    def calculate_decay_score(self, last_modified_iso: str,
                              current_30_clicks: int,
                              baseline_90_clicks: int,
                              weight_traffic: float = 0.7,
                              weight_time: float = 0.3) -> float:
        """
        Computes a combined normalized decay score between 0.0 and 1.0.
        """
        time_decay = self.calculate_time_decay(last_modified_iso)
        traffic_drop = self.calculate_traffic_drop(current_30_clicks, baseline_90_clicks)
        
        score = (traffic_drop * weight_traffic) + (time_decay * weight_time)
        return round(min(1.0, max(0.0, score)), 4)


class ContentRefreshStrategy:
    """
    Formulates strategies and prompts for refreshing decaying pages.
    """
    def __init__(self, llm_client=None):
        self.llm = llm_client

    def generate_refresh_prompt(self, current_content: str,
                                 focus_keyword: str,
                                 missing_lsi: List[str],
                                 target_year: int = 2026) -> str:
        """
        Builds an optimized LLM system prompt requesting a refresh of the page content.
        """
        lsi_str = ", ".join(missing_lsi) if missing_lsi else "None"
        prompt = f"""You are an expert SEO Copywriter. Review and refresh the content below.

OBJECTIVES:
1. Update any obsolete statistics, claims, or old dates/years (e.g. replace "2024" or "2025" references with "{target_year}").
2. Naturally integrate these missing LSI entities/keywords to improve semantic coverage: {lsi_str}.
3. Maintain the exact same voice, tone, and formatting (keep markdown headings and HTML tags intact).
4. Do NOT drop the overall word count. Keep existing high-quality paragraphs intact.

FOCUS KEYWORD: {focus_keyword}

CURRENT CONTENT:
\"\"\"
{current_content}
\"\"\"

OUTPUT: Return ONLY the fully updated and refreshed content, with no introductory or concluding sentences.
"""
        return prompt

    def refresh_page_content(self, current_content: str,
                             focus_keyword: str,
                             missing_lsi: List[str],
                             target_year: int = 2026) -> str:
        """
        Invokes the LLM client to refresh the page content.
        """
        if not self.llm:
            # Simple offline string replacement fallback for testing
            refreshed = current_content
            # Replace older years
            for old_year in ["2024", "2025"]:
                refreshed = refreshed.replace(old_year, str(target_year))
            # Inject LSI
            if missing_lsi:
                refreshed += f"\n\nAdditional topics to consider: {', '.join(missing_lsi)}."
            return refreshed
            
        prompt = self.generate_refresh_prompt(current_content, focus_keyword, missing_lsi, target_year)
        try:
            refreshed = self.llm.generate(prompt, temperature=0.5, max_tokens=2500)
            return refreshed.strip()
        except Exception as e:
            logger.error(f"Failed to refresh content via LLM: {e}")
            return current_content


class DiffComparisonTool:
    """
    Generates side-by-side or line-by-line differences of old vs new content.
    """
    @staticmethod
    def generate_html_diff(old_content: str, new_content: str) -> str:
        """
        Returns a clean HTML representation of line-by-line diff changes.
        """
        old_lines = old_content.splitlines()
        new_lines = new_content.splitlines()
        
        diff = difflib.HtmlDiff()
        return diff.make_file(old_lines, new_lines, context=True, numlines=3)


# ==============================================================================
# Enterprise Content Decay & Refresh Strategy Engine (TASK-117)
# ==============================================================================

import re
from src.api.schemas import (
    DecayRiskTier,
    DecayIndustryVertical,
    DecayPrimaryDriver,
    PageDecayInput,
    PageDecayReport,
    DecayAuditRequest,
    DecayAuditResponse,
    RefreshStrategyRequest,
    RefreshStrategyResponse,
    ContentDiffRequest,
    ContentDiffResponse,
    DecayStandardsResponse,
)


class EnterpriseContentDecayEngine:
    """Enterprise Content Decay, Freshness Scoring & Refresh Strategy Engine."""

    VERTICAL_HALF_LIVES: Dict[DecayIndustryVertical, float] = {
        DecayIndustryVertical.TECH_AI: 60.0,
        DecayIndustryVertical.NEWS_CURRENT_EVENTS: 30.0,
        DecayIndustryVertical.MARKETING_SEO: 180.0,
        DecayIndustryVertical.ECOMMERCE: 120.0,
        DecayIndustryVertical.FINANCE_LEGAL: 365.0,
        DecayIndustryVertical.HEALTH_MEDICAL: 365.0,
        DecayIndustryVertical.GENERAL_EVERGREEN: 365.0,
    }

    RISK_THRESHOLDS: Dict[str, float] = {
        "critical_emergency": 0.70,
        "high_decay": 0.50,
        "moderate_decay": 0.35,
        "freshness_at_risk": 0.20,
    }

    @classmethod
    def audit_decay(cls, request: DecayAuditRequest) -> DecayAuditResponse:
        """Audits a batch of candidate pages and produces a prioritized refresh queue."""
        half_life_days = (
            request.custom_half_life_days
            if request.custom_half_life_days is not None
            else cls.VERTICAL_HALF_LIVES.get(request.vertical, 365.0)
        )
        decay_lambda = math.log(2.0) / half_life_days

        reports: List[PageDecayReport] = []
        now_dt = datetime.now(timezone.utc)

        crit_count = 0
        high_count = 0
        mod_count = 0
        fresh_risk_count = 0
        stable_count = 0
        score_sum = 0.0

        for page in request.pages:
            try:
                mod_dt = _parse_utc_iso(page.last_modified_iso)
            except Exception:
                mod_dt = now_dt - timedelta(days=365)

            elapsed_days = max(0, (now_dt - mod_dt).days)
            time_decay_factor = round(1.0 - math.exp(-decay_lambda * elapsed_days), 4)

            # Traffic Drop Calculation (30d vs adjusted 90d baseline)
            baseline_30_equiv = page.baseline_90_clicks / 3.0
            if baseline_30_equiv > 0:
                traffic_drop_ratio = max(0.0, (baseline_30_equiv - page.current_30_clicks) / baseline_30_equiv)
                traffic_drop_pct = round(
                    ((page.current_30_clicks - baseline_30_equiv) / baseline_30_equiv) * 100.0, 1
                )
            else:
                traffic_drop_ratio = 0.0
                traffic_drop_pct = 0.0

            # Impression Drop Calculation
            impression_drop_pct = None
            if page.baseline_90_impressions is not None and page.current_30_impressions is not None:
                base_imp_30 = page.baseline_90_impressions / 3.0
                if base_imp_30 > 0:
                    impression_drop_pct = round(
                        ((page.current_30_impressions - base_imp_30) / base_imp_30) * 100.0, 1
                    )

            # Ranking Slip
            ranking_slip = None
            if page.current_position is not None and page.baseline_position is not None:
                ranking_slip = round(page.current_position - page.baseline_position, 1)

            # Outdated Year Scanner
            outdated_years = cls._scan_outdated_years(page.title, page.content, target_year=2026)

            # Composite Decay Score Calculation
            raw_score = (traffic_drop_ratio * request.traffic_weight) + (time_decay_factor * request.time_weight)

            # Adjust score with outdated years and ranking slip penalties
            if outdated_years:
                raw_score += min(0.15, len(outdated_years) * 0.05)
            if ranking_slip is not None and ranking_slip > 3.0:
                raw_score += 0.05

            decay_score = round(min(1.0, max(0.0, raw_score)), 4)
            score_sum += decay_score

            # Primary Driver & Risk Tier Assignment
            primary_driver = cls._determine_primary_driver(
                traffic_drop_ratio=traffic_drop_ratio,
                time_decay_factor=time_decay_factor,
                outdated_years=outdated_years,
            )

            risk_tier = cls._classify_risk_tier(
                decay_score=decay_score,
                traffic_drop_ratio=traffic_drop_ratio,
                elapsed_days=elapsed_days,
            )

            if risk_tier == DecayRiskTier.CRITICAL_EMERGENCY:
                crit_count += 1
            elif risk_tier == DecayRiskTier.HIGH_DECAY:
                high_count += 1
            elif risk_tier == DecayRiskTier.MODERATE_DECAY:
                mod_count += 1
            elif risk_tier == DecayRiskTier.FRESHNESS_AT_RISK:
                fresh_risk_count += 1
            else:
                stable_count += 1

            actions = cls._generate_page_remediations(
                risk_tier=risk_tier,
                primary_driver=primary_driver,
                outdated_years=outdated_years,
                ranking_slip=ranking_slip,
                traffic_drop_pct=traffic_drop_pct,
            )

            page_title = page.title or page.url.rstrip("/").split("/")[-1].replace("-", " ").title()

            reports.append(
                PageDecayReport(
                    url=page.url,
                    title=page_title,
                    decay_score=decay_score,
                    risk_tier=risk_tier,
                    days_since_modification=elapsed_days,
                    time_decay_factor=time_decay_factor,
                    traffic_drop_pct=traffic_drop_pct,
                    impression_drop_pct=impression_drop_pct,
                    ranking_slip=ranking_slip,
                    primary_driver=primary_driver,
                    outdated_year_references=outdated_years,
                    urgency_rank=1,  # Placeholder, sorted below
                    recommended_refresh_actions=actions,
                )
            )

        # Sort and filter queue
        decay_queue = [r for r in reports if r.decay_score >= request.minimum_decay_threshold]
        decay_queue.sort(key=lambda r: (r.decay_score, abs(r.traffic_drop_pct)), reverse=True)

        for rank, report in enumerate(decay_queue, start=1):
            report.urgency_rank = rank

        avg_score = round(score_sum / max(1, len(request.pages)), 4)

        strategic_recommendations = cls._generate_strategic_recommendations(
            total_pages=len(request.pages),
            critical_count=crit_count,
            decay_queue_len=len(decay_queue),
            vertical=request.vertical,
        )

        return DecayAuditResponse(
            total_pages_analyzed=len(request.pages),
            decaying_pages_count=len(decay_queue),
            critical_emergency_count=crit_count,
            high_decay_count=high_count,
            moderate_decay_count=mod_count,
            freshness_at_risk_count=fresh_risk_count,
            stable_count=stable_count,
            average_decay_score=avg_score,
            effective_half_life_days=half_life_days,
            decay_queue=decay_queue,
            strategic_recommendations=strategic_recommendations,
        )

    @classmethod
    def generate_refresh_strategy(cls, request: RefreshStrategyRequest) -> RefreshStrategyResponse:
        """Generates structured refresh instructions and an LLM rewrite prompt."""
        stale_years = cls._scan_outdated_years(None, request.current_content, target_year=request.target_year)

        instructions = [
            f"Update all temporal references, replacing obsolete years ({stale_years if stale_years else 'prior years'}) with {request.target_year}.",
            f"Preserve core focus keyword '{request.focus_keyword}' in the H1 title and primary introductory paragraph.",
            "Synthesize a direct BLUF (Bottom Line Up Front) answer in the opening 50-60 words for AI search visibility.",
            "Audit all factual claims, data points, statistics, and tool mentions for 2026 accuracy.",
        ]
        if request.missing_lsi:
            instructions.append(f"Seamlessly weave in missing semantic entities: {', '.join(request.missing_lsi)}.")
        if request.outdated_terms:
            instructions.append(f"Purge or replace obsolete terminology: {', '.join(request.outdated_terms)}.")

        refresh_strategy_instance = ContentRefreshStrategy()
        prompt = refresh_strategy_instance.generate_refresh_prompt(
            current_content=request.current_content,
            focus_keyword=request.focus_keyword,
            missing_lsi=request.missing_lsi,
            target_year=request.target_year,
        )

        # Estimate effort
        word_count = len(request.current_content.split())
        if word_count > 2000 or len(stale_years) >= 3 or len(request.missing_lsi) >= 5:
            effort = "High - Comprehensive Section-by-Section Rewrite"
        elif word_count > 800 or len(request.missing_lsi) >= 2:
            effort = "Medium - Targeted Entity & Data Points Injection"
        else:
            effort = "Low - Quick Polish & Temporal Benchmark Update"

        return RefreshStrategyResponse(
            url=request.url,
            focus_keyword=request.focus_keyword,
            target_year=request.target_year,
            refresh_prompt=prompt,
            detected_stale_years=stale_years,
            lsi_injection_targets=request.missing_lsi,
            editorial_instructions=instructions,
            estimated_effort=effort,
        )

    @classmethod
    def compute_content_diff(cls, request: ContentDiffRequest) -> ContentDiffResponse:
        """Computes structural and lexical difference metrics between original and refreshed drafts."""
        orig_lines = request.original_content.splitlines(keepends=True)
        upd_lines = request.updated_content.splitlines(keepends=True)

        # Standard Unified Diff
        diff_generator = difflib.unified_diff(
            orig_lines,
            upd_lines,
            fromfile="original.md",
            tofile="refreshed.md",
            n=request.context_lines,
        )
        unified_diff_str = "".join(diff_generator)

        # Detailed ndiff analysis
        differ = difflib.Differ()
        diff_entries = list(differ.compare(request.original_content.splitlines(), request.updated_content.splitlines()))

        added_lines = 0
        removed_lines = 0
        unchanged_lines = 0
        detailed_lines: List[Dict[str, Any]] = []

        line_num = 1
        for item in diff_entries:
            tag = item[0]
            content = item[2:]
            if tag == "+":
                added_lines += 1
                detailed_lines.append({"line_number": line_num, "tag": "+", "content": content})
                line_num += 1
            elif tag == "-":
                removed_lines += 1
                detailed_lines.append({"line_number": None, "tag": "-", "content": content})
            elif tag == " ":
                unchanged_lines += 1
                detailed_lines.append({"line_number": line_num, "tag": " ", "content": content})
                line_num += 1

        orig_words = len(request.original_content.split())
        upd_words = len(request.updated_content.split())
        word_delta = upd_words - orig_words
        word_change_pct = round((word_delta / orig_words * 100.0) if orig_words > 0 else 0.0, 1)

        total_diff_actions = added_lines + removed_lines
        total_eval_lines = max(1, len(orig_lines) + len(upd_lines))
        change_density = round((total_diff_actions / total_eval_lines) * 100.0, 1)

        if change_density == 0.0 and word_delta == 0:
            verdict = "Identical - No Modifications Found"
        elif change_density >= 30.0 or abs(word_change_pct) >= 25.0:
            verdict = "Significant Refresh - Substantial Content Overhaul"
        elif change_density >= 10.0:
            verdict = "Moderate Polish - Factual Updates & Entity Additions"
        else:
            verdict = "Minor Tweak - Minimal Formatting or Date Adjustments"

        return ContentDiffResponse(
            original_word_count=orig_words,
            updated_word_count=upd_words,
            word_count_delta=word_delta,
            word_count_change_pct=word_change_pct,
            added_lines_count=added_lines,
            removed_lines_count=removed_lines,
            unchanged_lines_count=unchanged_lines,
            change_density_pct=change_density,
            unified_diff=unified_diff_str,
            detailed_diff_lines=detailed_lines,
            freshness_verdict=verdict,
        )

    @classmethod
    def get_decay_standards(cls) -> DecayStandardsResponse:
        """Returns authoritative industry decay benchmarks and thresholds."""
        return DecayStandardsResponse(
            vertical_half_life_days={k.value: v for k, v in cls.VERTICAL_HALF_LIVES.items()},
            risk_tier_thresholds=cls.RISK_THRESHOLDS,
            decay_formulas={
                "exponential_time_decay": "decay_factor = 1.0 - exp(-lambda * elapsed_days), where lambda = ln(2) / half_life_days",
                "traffic_drop": "drop_ratio = max(0.0, (baseline_30d_equiv - current_30d) / baseline_30d_equiv)",
                "composite_decay_score": "decay_score = min(1.0, (traffic_drop * weight_traffic) + (time_decay * weight_time) + penalties)",
            },
            recommended_refresh_frequencies={
                "tech_ai": "Every 60 days (rapid API, model, and tool evolution)",
                "news_current_events": "Every 30 days or immediate upon breaking updates",
                "marketing_seo": "Every 90 to 180 days (search algorithm & SERP layout shifts)",
                "ecommerce": "Every 120 days (seasonal catalog, pricing, and inventory changes)",
                "finance_legal": "Annually or biannually (tax year, regulatory compliance updates)",
                "health_medical": "Annually (clinical trial updates and protocol revisions)",
                "general_evergreen": "Every 12 to 18 months (foundational concepts)",
            },
        )

    # --------------------------------------------------------------------------
    # Private Helper Methods
    # --------------------------------------------------------------------------

    @staticmethod
    def _scan_outdated_years(title: Optional[str], content: Optional[str], target_year: int = 2026) -> List[int]:
        """Detects explicit outdated year markers (2018-2025)."""
        text = f"{title or ''} {content or ''}"
        years = set()
        for match in re.finditer(r"\b(20[1-2][0-9])\b", text):
            y = int(match.group(1))
            if y < target_year:
                years.add(y)
        return sorted(list(years))

    @staticmethod
    def _determine_primary_driver(
        traffic_drop_ratio: float, time_decay_factor: float, outdated_years: List[int]
    ) -> DecayPrimaryDriver:
        """Determines the primary root cause behind content decay."""
        if outdated_years and time_decay_factor < 0.35 and traffic_drop_ratio < 0.25:
            return DecayPrimaryDriver.OUTDATED_YEAR_MARKERS
        elif traffic_drop_ratio >= 0.50 and traffic_drop_ratio >= time_decay_factor:
            return DecayPrimaryDriver.TRAFFIC_COLLAPSE
        elif time_decay_factor >= 0.50 and time_decay_factor > traffic_drop_ratio:
            return DecayPrimaryDriver.TEMPORAL_AGING
        return DecayPrimaryDriver.BALANCED_DECAY

    @staticmethod
    def _classify_risk_tier(
        decay_score: float, traffic_drop_ratio: float, elapsed_days: int
    ) -> DecayRiskTier:
        """Classifies content into normalized risk tiers."""
        if decay_score >= 0.70 or (traffic_drop_ratio >= 0.60 and elapsed_days >= 60):
            return DecayRiskTier.CRITICAL_EMERGENCY
        elif decay_score >= 0.50:
            return DecayRiskTier.HIGH_DECAY
        elif decay_score >= 0.35:
            return DecayRiskTier.MODERATE_DECAY
        elif decay_score >= 0.20 or elapsed_days >= 180:
            return DecayRiskTier.FRESHNESS_AT_RISK
        return DecayRiskTier.STABLE_EVERGREEN

    @staticmethod
    def _generate_page_remediations(
        risk_tier: DecayRiskTier,
        primary_driver: DecayPrimaryDriver,
        outdated_years: List[int],
        ranking_slip: Optional[float],
        traffic_drop_pct: float,
    ) -> List[str]:
        """Synthesizes prioritized actionable refresh advice."""
        actions: List[str] = []
        if outdated_years:
            actions.append(f"Purge outdated year markers ({', '.join(map(str, outdated_years))}) in title and body.")
        if primary_driver == DecayPrimaryDriver.TRAFFIC_COLLAPSE:
            actions.append(
                f"Severe traffic drop detected ({traffic_drop_pct}%). Perform competitor gap audit and expand topical coverage."
            )
        if ranking_slip is not None and ranking_slip > 2.0:
            actions.append(
                f"SERP ranking dropped by {ranking_slip} positions. Refresh H2 headings with People-Also-Ask intent questions."
            )
        if risk_tier == DecayRiskTier.CRITICAL_EMERGENCY:
            actions.append("Prioritize for immediate rewrite and request indexing via IndexNow.")
        elif risk_tier in (DecayRiskTier.HIGH_DECAY, DecayRiskTier.MODERATE_DECAY):
            actions.append("Schedule editorial refresh within the next 14-day sprint.")
        else:
            actions.append("Perform minor routine polish and update internal anchor links.")
        return actions

    @staticmethod
    def _generate_strategic_recommendations(
        total_pages: int, critical_count: int, decay_queue_len: int, vertical: DecayIndustryVertical
    ) -> List[str]:
        """Synthesizes domain-level strategic refresh recommendations."""
        recs: List[str] = []
        if critical_count > 0:
            recs.append(
                f"Urgent: {critical_count} pages are in CRITICAL_EMERGENCY decay. Deploy immediate editorial refreshes to stem organic traffic loss."
            )
        if decay_queue_len > (total_pages * 0.4):
            recs.append(
                f"High overall decay velocity: {decay_queue_len}/{total_pages} analyzed pages require refreshing for {vertical.value}."
            )
        recs.append(
            "Integrate automated Schema.org Article 'dateModified' timestamp updates on CMS publish to signal freshness to Google and Bing bots."
        )
        recs.append(
            "Ensure updated articles add direct BLUF answer blocks within the opening 60 words to retain AI Overview citations."
        )
        return recs

