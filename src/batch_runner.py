"""
Batch Pipeline Runner for SEO/GEO Framework.

Runs the full 10-phase pipeline across multiple keywords for Red.Builders,
consolidates results, and generates a unified SEO strategy report.
"""

import asyncio
import json
import logging
import os
from datetime import datetime
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Red.Builders core service keywords (London construction)
REDBUILDERS_KEYWORDS = [
    "loft conversion london",
    "house extension london",
    "basement conversion london",
    "kitchen extension london",
    "rear extension london",
    "side return extension london",
    "garage conversion london",
    "loft conversion cost london",
    "house refurbishment london",
    "structural alterations london",
    "building contractors london",
    "construction company london",
    "permitted development london",
    "planning permission extension london",
    "party wall agreement london",
    "bespoke joinery london",
    "period property renovation london",
    "new build homes london",
    "commercial fit out london",
    "design and build london",
]


class BatchPipelineRunner:
    """Runs SEO pipeline across multiple keywords and consolidates results."""

    def __init__(
        self,
        target_url: str = "https://red.builders",
        org_name: str = "Red.Builders",
        geo_locations: Optional[List[str]] = None,
        output_dir: str = "output/batch_runs",
    ):
        self.target_url = target_url
        self.org_name = org_name
        self.geo_locations = geo_locations or [
            "London, UK",
            "North London",
            "South London",
            "East London",
            "West London",
            "Central London",
        ]
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)

    async def run_batch(
        self,
        keywords: Optional[List[str]] = None,
        max_concurrent: int = 1,
    ) -> Dict[str, Any]:
        """Run the full pipeline for each keyword.

        Args:
            keywords: List of focus keywords. Defaults to REDBUILDERS_KEYWORDS.
            max_concurrent: Max concurrent pipelines (default 1 to respect rate limits).

        Returns:
            Consolidated batch results dict.
        """
        from orchestrator import SEOGEOOrchestrator

        keywords = keywords or REDBUILDERS_KEYWORDS
        logger.info(f"Starting batch run for {len(keywords)} keywords")

        all_results = {}
        failed_keywords = []
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        for idx, keyword in enumerate(keywords, 1):
            logger.info(f"[{idx}/{len(keywords)}] Processing: {keyword}")
            try:
                orch = SEOGEOOrchestrator()
                result = await orch.execute_full_pipeline({
                    "target_url": self.target_url,
                    "target_keywords": [keyword],
                    "focus_keyword": keyword,
                    "geo_locations": self.geo_locations,
                    "author_name": f"{self.org_name} Editorial Team",
                    "org_name": self.org_name,
                    "org_url": self.target_url,
                })
                all_results[keyword] = result
                logger.info(f"  -> {result.get('overall_status', 'unknown')}")
            except Exception as e:
                logger.error(f"  -> FAILED: {e}")
                failed_keywords.append({"keyword": keyword, "error": str(e)})
                all_results[keyword] = {"overall_status": "error", "error": str(e)}

        # Consolidate results
        consolidated = self._consolidate(all_results, keywords, failed_keywords, timestamp)

        # Save output
        output_file = os.path.join(self.output_dir, f"batch_{timestamp}.json")
        with open(output_file, "w") as f:
            json.dump(consolidated, f, indent=2, default=str)
        logger.info(f"Batch results saved to {output_file}")

        # Generate strategy report
        strategy = self._generate_strategy_report(consolidated)
        strategy_file = os.path.join(self.output_dir, f"strategy_{timestamp}.json")
        with open(strategy_file, "w") as f:
            json.dump(strategy, f, indent=2, default=str)
        logger.info(f"Strategy report saved to {strategy_file}")

        return consolidated

    def _consolidate(
        self,
        all_results: Dict[str, Any],
        keywords: List[str],
        failed_keywords: List[Dict],
        timestamp: str,
    ) -> Dict[str, Any]:
        """Consolidate per-keyword results into a unified report."""

        # Aggregate SERP competitors across all keywords
        all_competitors = {}
        all_content_gaps = []
        all_schemas = []
        total_validation_passed = 0
        total_validation_failed = 0
        keyword_difficulties = {}

        for keyword, result in all_results.items():
            if result.get("overall_status") == "error":
                continue

            phases = result.get("results", {})

            # Phase 2: SERP data
            p2 = phases.get("phase_2", {})
            keyword_difficulties[keyword] = p2.get("keyword_difficulty", 0)
            for org in p2.get("organic_results", []):
                link = org.get("link", "")
                if link:
                    if link not in all_competitors:
                        all_competitors[link] = {"keywords_competing": [], "titles": set()}
                    all_competitors[link]["keywords_competing"].append(keyword)
                    all_competitors[link]["titles"].add(org.get("title", ""))

            all_content_gaps.extend(p2.get("content_gaps", []))

            # Phase 6: Schemas
            p6 = phases.get("phase_6", {})
            all_schemas.extend(p6.get("schema_types_generated", []))

            # Phase 9: Validation
            p9 = phases.get("phase_9", {})
            total_validation_passed += p9.get("validation_gates_passed", 0)
            total_validation_failed += p9.get("validation_gates_failed", 0)

        # Convert sets for JSON serialization
        for comp_data in all_competitors.values():
            comp_data["titles"] = list(comp_data["titles"])

        # Top competitors (appearing for most keywords)
        top_competitors = sorted(
            all_competitors.items(),
            key=lambda x: len(x[1]["keywords_competing"]),
            reverse=True,
        )[:20]

        return {
            "batch_timestamp": timestamp,
            "target_url": self.target_url,
            "org_name": self.org_name,
            "keywords_processed": len(keywords),
            "keywords_succeeded": len(keywords) - len(failed_keywords),
            "keywords_failed": len(failed_keywords),
            "failed_keywords": failed_keywords,
            "keyword_difficulties": keyword_difficulties,
            "top_competitors": [
                {"url": url, "competing_keywords": len(data["keywords_competing"]), "keywords": data["keywords_competing"]}
                for url, data in top_competitors
            ],
            "all_content_gaps": list(set(all_content_gaps))[:30],
            "schema_types_used": list(set(all_schemas)),
            "validation_summary": {
                "total_gates_passed": total_validation_passed,
                "total_gates_failed": total_validation_failed,
                "pass_rate": f"{total_validation_passed / max(1, total_validation_passed + total_validation_failed):.0%}",
            },
            "per_keyword_results": all_results,
        }

    def _generate_strategy_report(self, consolidated: Dict[str, Any]) -> Dict[str, Any]:
        """Generate actionable SEO strategy from consolidated batch data."""

        difficulties = consolidated.get("keyword_difficulties", {})
        top_competitors = consolidated.get("top_competitors", [])
        content_gaps = consolidated.get("all_content_gaps", [])

        # Sort keywords by difficulty (easiest first = quick wins)
        quick_wins = sorted(difficulties.items(), key=lambda x: x[1])[:10]
        hard_targets = sorted(difficulties.items(), key=lambda x: x[1], reverse=True)[:10]

        # Competitor overlap analysis
        competitor_threat_map = []
        for comp in top_competitors[:10]:
            competitor_threat_map.append({
                "url": comp["url"],
                "threat_level": "high" if comp["competing_keywords"] >= 5 else ("medium" if comp["competing_keywords"] >= 2 else "low"),
                "competing_on": comp["keywords"],
            })

        return {
            "strategy_generated": datetime.now().isoformat(),
            "target": consolidated.get("target_url"),
            "priority_actions": [
                {
                    "priority": 1,
                    "action": "Target quick-win keywords first",
                    "keywords": [kw for kw, _ in quick_wins],
                    "rationale": "Low difficulty keywords offer fastest ROI",
                },
                {
                    "priority": 2,
                    "action": "Fill content gaps discovered across all SERPs",
                    "gaps": content_gaps[:15],
                    "rationale": "Topics competitors cover that Red.Builders doesn't",
                },
                {
                    "priority": 3,
                    "action": "Build dedicated landing pages for each service area",
                    "keywords": list(difficulties.keys()),
                    "rationale": "Each keyword deserves a focused, geo-optimized page",
                },
                {
                    "priority": 4,
                    "action": "Monitor and outperform top competitors",
                    "competitors": competitor_threat_map[:5],
                    "rationale": "These competitors appear across multiple target keywords",
                },
                {
                    "priority": 5,
                    "action": "Implement structured data across all pages",
                    "schema_types": consolidated.get("schema_types_used", []),
                    "rationale": "JSON-LD schemas drive rich results and CTR improvement",
                },
            ],
            "quick_wins": [{"keyword": kw, "difficulty": d} for kw, d in quick_wins],
            "hard_targets": [{"keyword": kw, "difficulty": d} for kw, d in hard_targets],
            "competitor_threat_map": competitor_threat_map,
            "content_gap_topics": content_gaps[:20],
        }


async def main():
    """Run batch pipeline for Red.Builders core keywords."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )

    runner = BatchPipelineRunner(
        target_url="https://red.builders",
        org_name="Red.Builders",
    )

    # Run first 5 keywords as a quick test
    results = await runner.run_batch(
        keywords=REDBUILDERS_KEYWORDS[:5],
    )

    print(f"\n{'='*60}")
    print("BATCH RUN COMPLETE")
    print(f"{'='*60}")
    print(f"Keywords processed: {results['keywords_processed']}")
    print(f"Succeeded: {results['keywords_succeeded']}")
    print(f"Failed: {results['keywords_failed']}")
    print(f"Validation pass rate: {results['validation_summary']['pass_rate']}")

    if results.get("top_competitors"):
        print(f"\nTop competitors:")
        for comp in results["top_competitors"][:5]:
            print(f"  {comp['url'][:60]} ({comp['competing_keywords']} keywords)")


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.dirname(__file__))
    asyncio.run(main())
