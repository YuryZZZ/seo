"""JavaScript Rendering Budget, Dynamic Hydration & DOM Depth Optimization Engine.

Provides deep DOM tree complexity analysis, Web Rendering Service (WRS) timeout risk assessment,
JavaScript execution/hydration budget modeling, and third-party script profiling.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Tag

from src.api.schemas import (
    DomComplexityRequest,
    DomComplexityResponse,
    DomComplexityRiskBand,
    DomOptimizationCatalogResponse,
    HydrationBudgetRequest,
    HydrationBudgetResponse,
    ScriptAuditItem,
    ScriptExecutionType,
)


class DomRenderingEngine:
    """Core engine for evaluating DOM hierarchy, hydration overhead, and Googlebot WRS budgets."""

    # Recognized third-party script vendor domains and identifiers
    THIRD_PARTY_VENDORS: Dict[str, str] = {
        "googletagmanager.com": "Google Tag Manager",
        "google-analytics.com": "Google Analytics",
        "connect.facebook.net": "Meta (Facebook) Pixel",
        "hotjar.com": "Hotjar",
        "clarity.ms": "Microsoft Clarity",
        "analytics.tiktok.com": "TikTok Pixel",
        "widget.intercom.io": "Intercom Messenger",
        "cdn.segment.com": "Segment Analytics",
        "criteo.net": "Criteo Retargeting",
        "criteo.com": "Criteo Retargeting",
        "taboola.com": "Taboola Recommendation Engine",
        "outbrain.com": "Outbrain Content Discovery",
        "browser-agent.datadoghq": "Datadog RUM",
        "browser.sentry-cdn.com": "Sentry Error Monitoring",
        "fullstory.com": "FullStory Session Replay",
        "snapchat.com": "Snapchat Pixel",
        "twitter.com": "Twitter (X) Advertising",
        "ads-twitter.com": "Twitter (X) Pixel",
        "pinterest.com": "Pinterest Tag",
        "optimizely.com": "Optimizely A/B Testing",
    }

    CONTAINER_TAGS: Set[str] = {"div", "section", "article", "span", "aside"}

    # =========================================================================
    # 1. DOM Hierarchy & Complexity Audit
    # =========================================================================

    @classmethod
    def audit_dom(cls, request: DomComplexityRequest) -> DomComplexityResponse:
        """Perform comprehensive DOM tree analysis covering depth, fanout, and node count."""
        url = (request.url or "").strip()
        html = (request.html or "").strip()

        if not url:
            raise ValueError("URL cannot be empty or whitespace.")
        if not html:
            raise ValueError("HTML document content cannot be empty.")

        soup = BeautifulSoup(html, "html.parser")

        # Find root element
        root = soup.find("html") or soup.find("body")
        if not root:
            # If no html/body tag, pick the first tag or create virtual
            all_tags = soup.find_all(True)
            if all_tags:
                root = all_tags[0]

        all_elements = soup.find_all(True)
        total_nodes = len(all_elements)

        # Traverse DOM to find max depth and deepest path
        max_depth = 0
        deepest_path: List[str] = []

        def get_selector(el: Tag) -> str:
            name = el.name
            elem_id = el.get("id")
            if elem_id and isinstance(elem_id, str):
                return f"{name}#{elem_id}"
            classes = el.get("class")
            if classes and isinstance(classes, list):
                return f"{name}.{classes[0]}"
            return name

        def dfs(element: Any, current_depth: int, current_path: List[str]) -> None:
            nonlocal max_depth, deepest_path
            if not isinstance(element, Tag):
                return

            tag_selector = get_selector(element)
            new_path = current_path + [tag_selector]

            if current_depth > max_depth:
                max_depth = current_depth
                deepest_path = new_path

            children = [c for c in element.children if isinstance(c, Tag)]
            for child in children:
                dfs(child, current_depth + 1, new_path)

        if root and isinstance(root, Tag):
            dfs(root, 1, [])
        elif total_nodes > 0:
            max_depth = 1
            deepest_path = [all_elements[0].name]

        # Calculate max fanout
        max_fanout = 0
        max_fanout_parent_tag: Optional[str] = None
        for el in all_elements:
            child_tags = [c for c in el.children if isinstance(c, Tag)]
            if len(child_tags) > max_fanout:
                max_fanout = len(child_tags)
                max_fanout_parent_tag = el.name

        # Detect redundant container chains (e.g. div > div > div where inner has no siblings)
        redundant_containers_count = 0
        for el in all_elements:
            if el.name in cls.CONTAINER_TAGS:
                child_tags = [c for c in el.children if isinstance(c, Tag)]
                if len(child_tags) == 1 and child_tags[0].name in cls.CONTAINER_TAGS:
                    # Check if the element contains non-whitespace direct text
                    direct_text = "".join([t for t in el.children if isinstance(t, str)]).strip()
                    if not direct_text:
                        redundant_containers_count += 1

        # Violations and Risk Assessment
        violations: List[str] = []
        remediations: List[str] = []

        # 1. Depth violation
        if max_depth > request.max_depth_threshold:
            severity = "Critical" if max_depth > 48 else "Warning"
            violations.append(
                f"{severity}: Excessive DOM depth ({max_depth} levels > {request.max_depth_threshold} threshold). Deep trees trigger excessive style recalculation and reflows."
            )
            remediations.append(
                "Flatten nested component trees. Replace wrapper `<div>` hierarchies with `<React.Fragment>` or `<>`."
            )

        # 2. Total nodes violation
        if total_nodes > request.max_nodes_threshold:
            severity = "Critical" if total_nodes > 1400 else "Warning"
            violations.append(
                f"{severity}: Excessive DOM size ({total_nodes} nodes > {request.max_nodes_threshold} threshold). Exceeds recommended memory limits for Googlebot Web Rendering Service (WRS)."
            )
            remediations.append(
                "Apply CSS `content-visibility: auto` to off-screen content sections to skip rendering subtrees until scrolled into view."
            )
            remediations.append(
                "Virtualize long product lists, search results, or comments with windowing libraries (e.g., `tanstack-virtual` or `react-window`)."
            )

        # 3. Fanout violation
        if max_fanout > 60:
            violations.append(
                f"Warning: Excessive parent fanout under `<{max_fanout_parent_tag}>` with {max_fanout} immediate child nodes (threshold 60)."
            )
            remediations.append(
                f"Paginate or virtualize items under `<{max_fanout_parent_tag}>` to limit single-parent node density."
            )

        # 4. Redundant wrappers violation
        if redundant_containers_count >= 3:
            violations.append(
                f"Notice: Found {redundant_containers_count} redundant single-child container chains adding unnecessary DOM overhead."
            )
            remediations.append(
                "Prune superfluous wrapper elements and collapse nested layouts using CSS Grid or Flexbox."
            )

        # Calculate WRS (Web Rendering Service) Timeout Risk (0.0 to 100.0)
        risk = 0.0
        if max_depth > request.max_depth_threshold:
            risk += min(35.0, (max_depth - request.max_depth_threshold) * 2.5)
        if total_nodes > request.max_nodes_threshold:
            risk += min(40.0, ((total_nodes - request.max_nodes_threshold) / 600.0) * 35.0)
        if max_fanout > 60:
            risk += min(15.0, (max_fanout - 60) * 0.25)
        if redundant_containers_count >= 5:
            risk += 10.0

        wrs_timeout_risk = round(min(100.0, max(0.0, risk)), 1)

        # Assign Risk Band
        if wrs_timeout_risk <= 20.0:
            risk_band = DomComplexityRiskBand.SAFE
        elif wrs_timeout_risk <= 50.0:
            risk_band = DomComplexityRiskBand.MODERATE
        elif wrs_timeout_risk <= 75.0:
            risk_band = DomComplexityRiskBand.HIGH
        else:
            risk_band = DomComplexityRiskBand.CRITICAL

        summary = (
            f"DOM complexity audit for {url}: Max Depth {max_depth} (thresh {request.max_depth_threshold}), "
            f"Total Nodes {total_nodes} (thresh {request.max_nodes_threshold}), Max Fanout {max_fanout}. "
            f"WRS Timeout Risk: {wrs_timeout_risk}/100 ({risk_band.value.upper()}). "
            f"{len(violations)} issue(s) identified."
        )

        return DomComplexityResponse(
            url=url,
            max_depth=max_depth,
            total_nodes=total_nodes,
            max_fanout=max_fanout,
            max_fanout_parent_tag=max_fanout_parent_tag,
            deepest_path=deepest_path,
            redundant_containers_count=redundant_containers_count,
            risk_band=risk_band,
            wrs_timeout_risk=wrs_timeout_risk,
            violations=violations,
            remediations=remediations,
            summary=summary,
        )

    # =========================================================================
    # 2. JavaScript Hydration & Script Execution Budget Audit
    # =========================================================================

    @classmethod
    def audit_scripts(cls, request: HydrationBudgetRequest) -> HydrationBudgetResponse:
        """Evaluate script tags, render-blocking scripts, third-party libraries, and hydration budgets."""
        url = (request.url or "").strip()
        html = (request.html or "").strip()

        if not url:
            raise ValueError("URL cannot be empty or whitespace.")
        if not html:
            raise ValueError("HTML document content cannot be empty.")

        soup = BeautifulSoup(html, "html.parser")
        script_elements = soup.find_all("script")

        scripts_audit: List[ScriptAuditItem] = []
        render_blocking_count = 0
        async_count = 0
        defer_count = 0
        module_count = 0
        inline_count = 0
        third_party_count = 0

        for s in script_elements:
            src = s.get("src")
            script_type = (s.get("type") or "").lower()
            is_async = s.has_attr("async")
            is_defer = s.has_attr("defer")
            is_module = "module" in script_type
            content = s.string or ""
            char_len = len(content)

            # Classify execution type
            if not src:
                exec_type = ScriptExecutionType.INLINE
                inline_count += 1
            elif is_module:
                exec_type = ScriptExecutionType.MODULE
                module_count += 1
            elif is_async:
                exec_type = ScriptExecutionType.ASYNC
                async_count += 1
            elif is_defer:
                exec_type = ScriptExecutionType.DEFER
                defer_count += 1
            else:
                exec_type = ScriptExecutionType.RENDER_BLOCKING
                render_blocking_count += 1

            # Detect third-party vendor
            is_third_party = False
            vendor_name: Optional[str] = None
            if src:
                src_lower = src.lower()
                for vendor_domain, name in cls.THIRD_PARTY_VENDORS.items():
                    if vendor_domain in src_lower:
                        is_third_party = True
                        vendor_name = name
                        break
                if not is_third_party:
                    try:
                        parsed_src = urlparse(src) if isinstance(src, str) else None
                        parsed_page = urlparse(url) if isinstance(url, str) else None
                        if parsed_src is not None:
                            _ = parsed_src.port
                        if parsed_page is not None:
                            _ = parsed_page.port
                    except ValueError:
                        parsed_src = None
                        parsed_page = None
                    if (
                        parsed_src is not None
                        and parsed_page is not None
                        and parsed_src.netloc
                        and parsed_page.netloc
                        and parsed_src.netloc != parsed_page.netloc
                    ):
                        is_third_party = True
                        vendor_name = parsed_src.netloc

            if is_third_party:
                third_party_count += 1

            # Risk level and recommendation
            risk_level = "low"
            recommendation: Optional[str] = None

            if is_third_party and exec_type == ScriptExecutionType.RENDER_BLOCKING:
                risk_level = "high"
                recommendation = f"Third-party script ({vendor_name}) is blocking DOM rendering. Add `async` or offload to a Web Worker via Partytown."
            elif exec_type == ScriptExecutionType.RENDER_BLOCKING:
                risk_level = "high"
                recommendation = (
                    "Render-blocking synchronous script. Add `defer` (for execution after parsing) "
                    "or `async` (for independent background execution)."
                )

            elif exec_type == ScriptExecutionType.INLINE and char_len > 10000:
                risk_level = "medium"
                recommendation = f"Heavy inline script ({char_len:,} chars). Extract into an external cached JavaScript bundle with `defer`."
            elif is_third_party:
                risk_level = "medium"
                recommendation = f"Third-party tag ({vendor_name}). Audit regularly to ensure it does not bloat Total Blocking Time (TBT)."

            scripts_audit.append(
                ScriptAuditItem(
                    src=src or "[inline]",
                    execution_type=exec_type,
                    is_third_party=is_third_party,
                    vendor_name=vendor_name,
                    char_length=char_len,
                    risk_level=risk_level,
                    recommendation=recommendation,
                )
            )

        # Estimate Main-Thread Parse / Compile / Execution Time (ms)
        # Mobile 4x CPU throttle baseline:
        # ~140ms per render-blocking script, ~40ms per async/defer, ~50ms per module, ~30ms per inline
        estimated_ms = (
            (render_blocking_count * 150.0)
            + (inline_count * 30.0)
            + (module_count * 50.0)
            + ((async_count + defer_count) * 40.0)
            + (third_party_count * 60.0)
        )

        if request.estimated_js_kb and request.estimated_js_kb > 0:
            # Typically ~1.5ms to 2.0ms per KB of compressed JS on mobile devices
            estimated_ms += request.estimated_js_kb * 1.75

        estimated_parse_compile_ms = round(estimated_ms, 1)
        budget_exceeded = estimated_parse_compile_ms > request.main_thread_budget_ms

        # Calculate Hydration Health Score (0.0 to 100.0)
        health = 100.0
        health -= render_blocking_count * 18.0
        health -= third_party_count * 5.0
        if budget_exceeded:
            overage_ratio = estimated_parse_compile_ms / request.main_thread_budget_ms
            health -= min(35.0, (overage_ratio - 1.0) * 40.0)
        if inline_count > 10:
            health -= 10.0

        hydration_health_score = round(min(100.0, max(0.0, health)), 1)

        # Global recommendations
        recommendations: List[str] = []
        if render_blocking_count > 0:
            recommendations.append(
                f"Eliminate {render_blocking_count} render-blocking scripts by adding `defer` or converting to `type='module'`."
            )
        if third_party_count >= 3:
            recommendations.append(
                f"Consolidate {third_party_count} third-party tags using Google Tag Manager or offload analytics to a Web Worker (e.g. Partytown)."
            )
        if budget_exceeded:
            recommendations.append(
                f"Estimated script execution ({estimated_parse_compile_ms:.0f}ms) exceeds the budget ({request.main_thread_budget_ms:.0f}ms). Implement route-based code splitting (`React.lazy` or Next.js `dynamic()`)."
            )
        if inline_count > 8:
            recommendations.append(
                "Excessive inline script elements discovered. Consolidate JSON-LD or state payloads to minimize HTML payload bloat."
            )
        if not recommendations:
            recommendations.append(
                "JavaScript loading and execution architecture is fully compliant with modern performance and hydration budgets."
            )

        summary = (
            f"Hydration budget analysis for {url}: {len(script_elements)} total scripts "
            f"({render_blocking_count} render-blocking, {third_party_count} 3rd-party). "
            f"Estimated main-thread time: {estimated_parse_compile_ms:.0f}ms "
            f"(budget: {request.main_thread_budget_ms:.0f}ms; Exceeded: {budget_exceeded}). "
            f"Hydration Health Score: {hydration_health_score}/100."
        )

        return HydrationBudgetResponse(
            url=url,
            total_scripts=len(script_elements),
            render_blocking_count=render_blocking_count,
            async_count=async_count,
            defer_count=defer_count,
            module_count=module_count,
            inline_count=inline_count,
            third_party_count=third_party_count,
            scripts=scripts_audit,
            estimated_parse_compile_ms=estimated_parse_compile_ms,
            budget_exceeded=budget_exceeded,
            hydration_health_score=hydration_health_score,
            recommendations=recommendations,
            summary=summary,
        )

    # =========================================================================
    # 3. Standards Catalog
    # =========================================================================

    @classmethod
    def get_catalog(cls) -> DomOptimizationCatalogResponse:
        """Return authoritative standards and benchmarks for DOM size and JavaScript hydration."""
        return DomOptimizationCatalogResponse(
            dom_depth_thresholds={
                "optimal_max_depth": 32,
                "warning_max_depth": 48,
                "optimal_total_nodes": 800,
                "warning_total_nodes": 1400,
                "critical_total_nodes": 3000,
                "optimal_max_fanout": 60,
            },
            script_execution_types={
                "render_blocking": "Synchronous script without async or defer; pauses HTML parser until downloaded and executed.",
                "async": "Executes asynchronously as soon as downloaded; does not block parsing, but does not guarantee execution order.",
                "defer": "Executes in document order after the DOM has finished parsing, just before DOMContentLoaded.",
                "module": "ES Module (type='module'); deferred by default with scoped top-level execution.",
                "inline": "Embedded script in HTML document; executed synchronously during parsing unless enclosed in deferred listener.",
            },
            recognized_third_parties=cls.THIRD_PARTY_VENDORS,
            wrs_guidelines=[
                "Googlebot Web Rendering Service (WRS) has a rendering queue timeout of roughly 5 to 10 seconds before capturing DOM state.",
                "Content rendered through asynchronous JavaScript after the initial hydration window may not be indexed in search results.",
                "Excessive DOM tree depth (>32) multiplies WRS layout recalculation times and can trigger memory crashes on crawler render instances.",
                "Client-side navigation and infinite scroll patterns must provide fallback static `<a href>` links and pagination to be crawlable.",
            ],
            best_practices=[
                "Use `content-visibility: auto` to defer layout and rendering work for offscreen content containers.",
                "Replace nested wrapper `<div>` chains with `<React.Fragment>` or `<>`.",
                "Virtualize list collections exceeding 50 items using windowing techniques.",
                "Defer non-critical third-party analytics and trackers until after first user interaction or into a Web Worker.",
                "Employ dynamic imports (`React.lazy`, Next.js `dynamic()`) for heavy modals, charts, and below-the-fold widgets.",
            ],
        )

    # Route parity aliases
    audit_dom_tree = audit_dom
    audit_hydration = audit_scripts
