"""TASK-101: Internal PageRank, Crawl Depth & Link Equity Simulation Graph Engine.

Implements directed link graph modeling, power-iteration PageRank simulation with
dangling-node probability redistribution, breadth-first search crawl depth computation,
and automated orphan page & link equity starvation detection.
"""

from __future__ import annotations

import math
from collections import deque
from typing import Any, Dict, List, Optional, Set, Tuple

from src.api.schemas import (
    InternalLinkEdge,
    LinkEquityRelType,
    OrphanAuditRequest,
    OrphanAuditResponse,
    PageNodeMetrics,
    PageRankCatalogResponse,
    PageRankSimulationRequest,
    PageRankSimulationResponse,
)


class PageRankEngine:
    """Enterprise Internal PageRank, Crawl Depth & Link Equity Simulation Engine."""

    REL_WEIGHTS: Dict[LinkEquityRelType, float] = {
        LinkEquityRelType.FOLLOW: 1.0,
        LinkEquityRelType.UGC: 0.5,
        LinkEquityRelType.NOFOLLOW: 0.0,
        LinkEquityRelType.SPONSORED: 0.0,
    }

    UTILITY_PATTERNS: Tuple[str, ...] = (
        "/terms",
        "/privacy",
        "/policy",
        "/login",
        "/signin",
        "/signup",
        "/register",
        "/cart",
        "/checkout",
        "/account",
        "/cookie",
        "/legal",
    )

    @classmethod
    def simulate_pagerank(cls, request: PageRankSimulationRequest) -> PageRankSimulationResponse:
        """Simulates internal PageRank distribution and calculates shortest-path crawl depths."""
        seed_url = request.seed_url.strip()
        if not seed_url:
            raise ValueError("Seed URL cannot be empty.")

        if not request.pages:
            raise ValueError("Pages list cannot be empty.")

        # Clean and deduplicate page URLs preserving order
        unique_pages: List[str] = []
        page_set: Set[str] = set()
        for p in request.pages:
            cleaned = p.strip()
            if cleaned and cleaned not in page_set:
                unique_pages.append(cleaned)
                page_set.add(cleaned)

        if not unique_pages:
            raise ValueError("Pages list must contain at least one valid non-empty URL.")

        if seed_url not in page_set:
            unique_pages.insert(0, seed_url)
            page_set.add(seed_url)

        num_pages = len(unique_pages)

        # Build directed graph adjacency structures
        # out_edges: source -> {target: max_weight}
        # in_edges: target -> {source: max_weight}
        out_edges: Dict[str, Dict[str, float]] = {p: {} for p in unique_pages}
        in_edges: Dict[str, Dict[str, float]] = {p: {} for p in unique_pages}
        discovery_out: Dict[str, Set[str]] = {p: set() for p in unique_pages}

        valid_link_count = 0
        for edge in request.links:
            src = edge.source_url.strip()
            tgt = edge.target_url.strip()

            # Only process internal links connecting known pages
            if src in page_set and tgt in page_set:
                valid_link_count += 1
                weight = cls.REL_WEIGHTS.get(edge.rel, 1.0)
                discovery_out[src].add(tgt)

                # Track highest equity transmitting weight if multiple links exist
                if weight > out_edges[src].get(tgt, -1.0):
                    out_edges[src][tgt] = weight

                if weight > in_edges[tgt].get(src, -1.0):
                    in_edges[tgt][src] = weight

        # Compute total outgoing weight per node (only for positive transmission)
        out_weight_sum: Dict[str, float] = {}
        for p in unique_pages:
            pos_weights = [w for w in out_edges[p].values() if w > 0.0]
            out_weight_sum[p] = sum(pos_weights)

        # ---------------------------------------------------------------------
        # 1. Breadth-First Search (BFS) for Shortest-Path Crawl Depth
        # ---------------------------------------------------------------------
        depth_map: Dict[str, int] = {seed_url: 0}
        queue: deque[Tuple[str, int]] = deque([(seed_url, 0)])

        while queue:
            curr_url, curr_depth = queue.popleft()
            for neighbor in discovery_out.get(curr_url, set()):
                if neighbor not in depth_map:
                    depth_map[neighbor] = curr_depth + 1
                    queue.append((neighbor, curr_depth + 1))

        # Assign -1 to unreachable pages
        for p in unique_pages:
            if p not in depth_map:
                depth_map[p] = -1

        reachable_depths = [d for d in depth_map.values() if d >= 0]
        max_crawl_depth = max(reachable_depths) if reachable_depths else 0
        avg_crawl_depth = (
            round(sum(reachable_depths) / len(reachable_depths), 2) if reachable_depths else 0.0
        )

        # ---------------------------------------------------------------------
        # 2. Iterative PageRank Simulation (Power Iteration with Dangling Mass)
        # ---------------------------------------------------------------------
        d = request.damping_factor
        pr: Dict[str, float] = {p: 1.0 / num_pages for p in unique_pages}

        for _ in range(request.max_iterations):
            # Sum probability of dangling nodes (nodes with 0 outbound equity transmission)
            dangling_sum = sum(pr[p] for p in unique_pages if out_weight_sum[p] == 0.0)
            dangling_contrib = (d * dangling_sum) / num_pages
            random_jump = (1.0 - d) / num_pages

            new_pr: Dict[str, float] = {}
            for p in unique_pages:
                inbound_equity = 0.0
                for source_node, w in in_edges[p].items():
                    if w > 0.0 and out_weight_sum[source_node] > 0.0:
                        inbound_equity += pr[source_node] * (w / out_weight_sum[source_node])

                new_pr[p] = random_jump + dangling_contrib + (d * inbound_equity)

            # Check L1 norm convergence
            l1_diff = sum(abs(new_pr[p] - pr[p]) for p in unique_pages)
            pr = new_pr
            if l1_diff < request.convergence_threshold:
                break

        # Normalize total sum to guarantee exact 1.0 probability mass
        total_pr_mass = sum(pr.values())
        if total_pr_mass > 0:
            pr = {p: v / total_pr_mass for p, v in pr.items()}

        # ---------------------------------------------------------------------
        # 3. Logarithmic Scaling & Percentile Ranking
        # ---------------------------------------------------------------------
        min_pr = min(pr.values())
        max_pr = max(pr.values())
        sorted_pr_values = sorted(pr.values())

        nodes: List[PageNodeMetrics] = []
        orphan_count = 0
        near_orphan_count = 0

        for p in unique_pages:
            val = pr[p]
            raw_val = round(val, 8)
            in_deg = len(in_edges[p])
            out_deg = len(out_edges[p])
            depth = depth_map[p]

            is_orphan = (depth == -1) or (in_deg == 0 and p != seed_url)
            is_near_orphan = (in_deg == 1) and (depth >= 4)

            if is_orphan:
                orphan_count += 1
            elif is_near_orphan:
                near_orphan_count += 1

            # Logarithmic normalization to 0.0 - 100.0
            if max_pr == min_pr:
                norm_score = 100.0 if p == seed_url else 50.0
            else:
                ratio = (val - min_pr) / (max_pr - min_pr)
                # Apply logarithmic curve so link equity differences are human-interpretable
                norm_score = round(100.0 * (math.log(1.0 + 9.0 * ratio) / math.log(10.0)), 2)

            # Compute empirical percentile
            le_count = sum(1 for v in sorted_pr_values if v <= val)
            percentile = round((le_count / num_pages) * 100.0, 1)

            nodes.append(
                PageNodeMetrics(
                    url=p,
                    crawl_depth=depth,
                    in_degree=in_deg,
                    out_degree=out_deg,
                    raw_pagerank=raw_val,
                    normalized_pagerank=norm_score,
                    equity_percentile=percentile,
                    is_orphan=is_orphan,
                    is_near_orphan=is_near_orphan,
                )
            )

        # Sort nodes by normalized PageRank descending
        nodes.sort(key=lambda n: n.normalized_pagerank, reverse=True)

        # ---------------------------------------------------------------------
        # 4. Generate Tactical Remediation Recommendations
        # ---------------------------------------------------------------------
        recommendations: List[str] = []

        if orphan_count > 0:
            recommendations.append(
                f"Connect {orphan_count} orphaned URL(s) lacking internal inbound links or unreachable from the seed URL. Add direct internal contextual links from high-equity hub pages."
            )

        if near_orphan_count > 0:
            recommendations.append(
                f"Strengthen {near_orphan_count} near-orphaned URL(s) (1 inbound link at depth >= 4). Add secondary internal links from related categories or parent taxonomy pages."
            )

        if max_crawl_depth > 5:
            recommendations.append(
                f"Flatten site architecture: maximum crawl depth is {max_crawl_depth} (recommended <= 3). Excessive click depth diminishes crawl budget and delays indexing."
            )
        elif max_crawl_depth in (4, 5):
            recommendations.append(
                f"Moderate crawl depth detected ({max_crawl_depth} clicks). Consider adding breadcrumbs and category cross-links to bring deep pages within 3 clicks of the homepage."
            )

        # Check for utility page link equity dilution
        diluted_utilities: List[str] = []
        for n in nodes:
            url_lower = n.url.lower()
            if any(u in url_lower for u in cls.UTILITY_PATTERNS) and n.equity_percentile >= 75.0:
                diluted_utilities.append(n.url)

        if diluted_utilities:
            recommendations.append(
                f"Utility page link equity dilution detected on {len(diluted_utilities)} administrative URL(s) (e.g. {diluted_utilities[0]}). Remove sitewide footer/header follow links or use nofollow/noindex to conserve PageRank."
            )

        # Check for equity sink dead-ends
        dead_ends: List[str] = [n.url for n in nodes if n.out_degree == 0 and n.normalized_pagerank >= 60.0]
        if dead_ends:
            recommendations.append(
                f"High-equity dead ends detected: {len(dead_ends)} high-PageRank page(s) have 0 outbound internal links (e.g. {dead_ends[0]}), trapping link equity. Add contextual outward links to guide bot crawlers."
            )

        if not recommendations:
            recommendations.append(
                "Internal link architecture is optimal: balanced link equity distribution, low click depth (<= 3), and zero orphaned pages."
            )

        summary = (
            f"Internal PageRank simulation completed across {num_pages} pages and {valid_link_count} links. "
            f"Max Crawl Depth: {max_crawl_depth}, Avg Crawl Depth: {avg_crawl_depth:.2f}. "
            f"Orphans: {orphan_count}, Near-Orphans: {near_orphan_count}."
        )

        return PageRankSimulationResponse(
            seed_url=seed_url,
            total_pages=num_pages,
            total_links=valid_link_count,
            max_crawl_depth=max_crawl_depth,
            average_crawl_depth=avg_crawl_depth,
            orphan_count=orphan_count,
            near_orphan_count=near_orphan_count,
            nodes=nodes,
            recommendations=recommendations,
            summary=summary,
        )

    @classmethod
    def audit_orphans(cls, request: OrphanAuditRequest) -> OrphanAuditResponse:
        """Audits domain for orphaned and near-orphaned pages, providing an architectural health score."""
        sim_req = PageRankSimulationRequest(
            seed_url=request.seed_url,
            pages=request.pages,
            links=request.links,
        )
        sim_res = cls.simulate_pagerank(sim_req)

        orphan_urls = [n.url for n in sim_res.nodes if n.is_orphan]
        near_orphan_urls = [n.url for n in sim_res.nodes if n.is_near_orphan]

        total_compromised = len(orphan_urls) + len(near_orphan_urls)
        orphan_ratio = round(total_compromised / sim_res.total_pages, 3)

        # Compute architecture health score (0 - 100)
        # Deduct 15 pts per 5% orphan ratio, deduct 10 pts if max depth > 5
        score = 100.0
        score -= orphan_ratio * 150.0
        if sim_res.max_crawl_depth > 5:
            score -= 15.0
        elif sim_res.max_crawl_depth in (4, 5):
            score -= 5.0

        health_score = round(max(0.0, min(100.0, score)), 1)

        recommendations: List[str] = []
        if orphan_urls:
            recommendations.append(
                f"Urgent: {len(orphan_urls)} orphan pages detected. Add navigation links or HTML sitemap links to restore discovery."
            )
        if near_orphan_urls:
            recommendations.append(
                f"Warning: {len(near_orphan_urls)} near-orphan pages have only 1 inbound link at excessive depth. Add related content links."
            )
        if health_score >= 90.0:
            recommendations.append(
                "Internal crawl architecture is exceptionally healthy with strong internal connectivity."
            )

        summary = (
            f"Orphan audit for {sim_res.seed_url}: {len(orphan_urls)} orphan pages, "
            f"{len(near_orphan_urls)} near-orphan pages out of {sim_res.total_pages} total pages. "
            f"Architecture Health Score: {health_score}/100."
        )

        return OrphanAuditResponse(
            seed_url=sim_res.seed_url,
            total_pages=sim_res.total_pages,
            orphan_pages=orphan_urls,
            near_orphan_pages=near_orphan_urls,
            orphan_ratio=orphan_ratio,
            health_score=health_score,
            recommendations=recommendations,
            summary=summary,
        )

    @classmethod
    def get_catalog(cls) -> PageRankCatalogResponse:
        """Returns the authoritative standards catalog and benchmarks for internal PageRank simulation."""
        return PageRankCatalogResponse(
            damping_factor_guidelines={
                "standard_damping_factor": 0.85,
                "description": "Probability that a user/crawler continues clicking links rather than jumping to a new random page. Standard damping factor published by Brin & Page (1998).",
                "high_damping_factor_0_90": "Simulates deep thematic browsing with strong reliance on existing hyperlink architecture.",
                "low_damping_factor_0_70": "Simulates high bounce / random jump behavior, useful for measuring baseline topical authority independence.",
            },
            crawl_depth_thresholds={
                "optimal_click_depth": "<= 3 clicks from homepage",
                "acceptable_click_depth": "4 clicks for deep catalog taxonomies",
                "critical_click_depth": "> 5 clicks (indexing delay and crawl budget decay)",
                "lighthouse_guidelines": "Google search advocates recommend keeping all valuable canonical pages within 3 clicks of the root URL.",
            },
            link_rel_weights={
                "follow": 1.0,
                "ugc": 0.5,
                "nofollow": 0.0,
                "sponsored": 0.0,
            },
            equity_distribution_guidelines=[
                "Homepage typically acts as the primary link equity reservoir; distribution should flow downhill toward high-intent category and product landing pages.",
                "Avoid sitewide footer and header link bloat to administrative utility pages (/terms, /privacy, /login) which siphon PageRank from commercial pages.",
                "Prevent link equity traps (dead-end pages with zero outbound internal links). Every page should provide logical navigation paths forward.",
                "Use breadcrumbs, faceted cross-links, and related-article widgets to elevate deep pages closer to the root URL.",
            ],
            best_practices=[
                "Implement hub-and-spoke topic clusters with reciprocal internal links between pillar pages and supporting cluster articles.",
                "Maintain a crawl depth audit cadence to catch new orphan pages created during CMS publishing or CMS taxonomy reorganizations.",
                "Use HTML sitemaps and contextual in-content body links to preserve PageRank flow across high-converting subpages.",
                "Audit internal nofollow usage; avoid nofollow on internal links as it dissipates PageRank without redirecting it to alternative targets.",
            ],
        )


# Backward-compatible functional aliases
simulate_pagerank = PageRankEngine.simulate_pagerank
audit_orphans = PageRankEngine.audit_orphans
get_catalog = PageRankEngine.get_catalog
