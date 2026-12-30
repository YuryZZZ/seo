"""
Full-scale costs/contracts research and structure builder.

Produces the expanded artifacts requested for large-scale execution:
- canonical knowledge graph
- service -> pages -> topics -> subtopics -> keywords map
- clause-level contract research pack
- cost intelligence model
- cross-link architecture
- coverage gap report
- production export bundles
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
from typing import Any, Dict, List, Set, Tuple

import yaml

try:
    from .content_utils import slugify
except ImportError:  # pragma: no cover
    from content_utils import slugify


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_dict_list(value: Any) -> List[Dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _safe_nonneg_float(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool) or value is None:
        return default
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(num) or num < 0.0:
        return default
    return num


@dataclass
class GraphNode:
    id: str
    type: str
    label: str
    metadata: Dict[str, Any]


@dataclass
class GraphEdge:
    source: str
    target: str
    relation: str
    metadata: Dict[str, Any]


class FullScaleCostContractsBuilder:
    CLAUSE_FAMILIES = {
        "termination": {
            "description": "Termination rights, notice windows, and exit obligations.",
            "signals": {"termination", "terminate", "exit", "offboarding", "notice"},
        },
        "liability_indemnity": {
            "description": "Liability caps, indemnity allocation, and remedy boundaries.",
            "signals": {"liability", "indemnity", "damages", "remedy", "cap"},
        },
        "renewal_pricing": {
            "description": "Renewal terms, price uplifts, and re-negotiation triggers.",
            "signals": {"renewal", "price", "pricing", "uplift", "escalation", "budget"},
        },
        "data_privacy_security": {
            "description": "Data handling, privacy, security controls, and DPA alignment.",
            "signals": {"data", "privacy", "security", "dpa", "gdpr", "confidentiality"},
        },
        "sla_service_levels": {
            "description": "Availability targets, support SLAs, incident response, penalties.",
            "signals": {"sla", "availability", "uptime", "support", "incident", "response"},
        },
        "audit_compliance": {
            "description": "Audit rights, evidence obligations, and compliance attestations.",
            "signals": {"audit", "compliance", "governance", "controls", "attestation"},
        },
        "ip_licensing": {
            "description": "License grant scope, IP ownership, and usage restrictions.",
            "signals": {"license", "licensing", "ip", "ownership", "usage"},
        },
        "jurisdiction_dispute": {
            "description": "Governing law, venue, arbitration, and dispute process.",
            "signals": {"jurisdiction", "law", "dispute", "arbitration", "venue"},
        },
    }

    SERVICE_CHILD_PAGE_TYPES = [
        "overview",
        "pricing",
        "contract_terms",
        "compliance",
        "risk",
        "sla",
        "implementation",
        "roi",
        "faq",
        "comparison",
    ]

    def __init__(self, repo_root: Path | None = None):
        self.repo_root = (
            Path(repo_root).resolve() if repo_root is not None else Path(__file__).resolve().parents[1]
        )

    def _resolve_output_dir(self, output_dir: Path | str) -> Path:
        raw = str(output_dir) if output_dir is not None else ""
        if not raw.strip() or "\x00" in raw:
            raise ValueError("Invalid output directory path")
        resolved = Path(raw).resolve()
        if resolved.exists() and not resolved.is_dir():
            raise ValueError(f"Output path exists and is not a directory: {resolved}")
        return resolved

    def _resolve_contained_path(self, base_dir: Path, *parts: str) -> Path:
        resolved_base = base_dir.resolve()
        for part in parts:
            if not part or "\x00" in part:
                raise ValueError(f"Invalid output path component: {part!r}")
        target = resolved_base.joinpath(*parts).resolve()
        if not target.is_relative_to(resolved_base):
            raise ValueError(f"Output path escapes base directory: {target}")
        return target

    def build_from_package(self, package: Dict[str, Any], output_dir: Path) -> Dict[str, Any]:
        if not isinstance(package, dict):
            raise ValueError("Package payload must be a JSON object")
        output_dir = self._resolve_output_dir(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        exports_dir = self._resolve_contained_path(output_dir, "production_exports")
        exports_dir.mkdir(parents=True, exist_ok=True)

        services_cfg = self._load_yaml(self.repo_root / "services.yaml")
        cost_cfg = self._load_yaml(self.repo_root / "cost_model.yaml")
        contracts_cfg = self._load_yaml(self.repo_root / "contracts.yaml")

        pages = self._collect_pages(package)
        dossier = _as_dict(package.get("research_dossier"))
        service_map = _as_dict_list(dossier.get("service_page_topic_keyword_map"))
        topics = _as_dict_list(dossier.get("topics"))
        keyword_universe = _as_dict_list(package.get("keyword_universe"))

        service_structure = self._build_service_structure_map(service_map, services_cfg, cost_cfg, contracts_cfg)
        clause_pack = self._build_clause_research_pack(service_structure, topics, contracts_cfg)
        cost_intelligence = self._build_cost_intelligence_model(services_cfg, cost_cfg, service_structure)
        crosslink_graph = self._build_crosslink_architecture(package, service_structure, topics, pages)
        knowledge_graph = self._build_knowledge_graph(
            service_structure=service_structure,
            topics=topics,
            keyword_universe=keyword_universe,
            clause_pack=clause_pack,
            crosslink_graph=crosslink_graph,
        )
        gap_report = self._build_coverage_gap_report(
            package=package,
            service_structure=service_structure,
            clause_pack=clause_pack,
            crosslink_graph=crosslink_graph,
            pages=pages,
        )

        site_map = self._build_site_map(package, service_structure, topics, pages)
        page_blueprints = self._build_page_blueprints(package, service_structure, topics, pages)
        topic_subtopic_keyword_index = self._build_topic_subtopic_keyword_index(topics, keyword_universe)

        self._write_json(output_dir / "knowledge_graph.json", knowledge_graph, base_dir=output_dir)
        self._write_json(output_dir / "service_structure_map.json", service_structure, base_dir=output_dir)
        self._write_json(output_dir / "topic_subtopic_keyword_index.json", topic_subtopic_keyword_index, base_dir=output_dir)
        self._write_json(output_dir / "contract_clause_research_pack.json", clause_pack, base_dir=output_dir)
        self._write_json(output_dir / "cost_intelligence_model.json", cost_intelligence, base_dir=output_dir)
        self._write_json(output_dir / "crosslink_architecture.json", crosslink_graph, base_dir=output_dir)
        self._write_json(output_dir / "coverage_gap_report.json", gap_report, base_dir=output_dir)
        self._write_json(exports_dir / "site_map.json", site_map, base_dir=output_dir)
        self._write_json(exports_dir / "service_topic_keyword_map.json", service_structure, base_dir=output_dir)
        self._write_json(exports_dir / "page_blueprints.json", page_blueprints, base_dir=output_dir)

        summary = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "output_dir": str(output_dir),
            "counts": {
                "services": len(service_structure.get("services", [])),
                "topics": len(topics),
                "keywords": len(keyword_universe),
                "pages": len(pages),
                "knowledge_graph_nodes": len(knowledge_graph.get("nodes", [])),
                "knowledge_graph_edges": len(knowledge_graph.get("edges", [])),
                "cross_links": len(crosslink_graph.get("links", [])),
                "gaps": len(gap_report.get("gaps", [])),
            },
            "artifacts": {
                "knowledge_graph": str(output_dir / "knowledge_graph.json"),
                "service_structure_map": str(output_dir / "service_structure_map.json"),
                "topic_subtopic_keyword_index": str(output_dir / "topic_subtopic_keyword_index.json"),
                "contract_clause_research_pack": str(output_dir / "contract_clause_research_pack.json"),
                "cost_intelligence_model": str(output_dir / "cost_intelligence_model.json"),
                "crosslink_architecture": str(output_dir / "crosslink_architecture.json"),
                "coverage_gap_report": str(output_dir / "coverage_gap_report.json"),
                "site_map": str(exports_dir / "site_map.json"),
                "service_topic_keyword_map": str(exports_dir / "service_topic_keyword_map.json"),
                "page_blueprints": str(exports_dir / "page_blueprints.json"),
            },
        }
        self._write_json(output_dir / "summary.json", summary, base_dir=output_dir)
        return summary

    def build_from_package_file(self, package_path: Path, output_dir: Path) -> Dict[str, Any]:
        raw_path = str(package_path) if package_path is not None else ""
        if not raw_path.strip() or "\x00" in raw_path:
            raise ValueError("Invalid package file path")
        package_file = Path(raw_path)
        try:
            package = json.loads(package_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in package file {package_file}: {exc}") from exc
        if not isinstance(package, dict):
            raise ValueError(f"Package file {package_file} must contain a JSON object")
        return self.build_from_package(package=package, output_dir=Path(output_dir))

    def _load_yaml(self, path: Path) -> Dict[str, Any]:
        if not path.exists():
            return {}
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (yaml.YAMLError, OSError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write_json(self, path: Path, payload: Dict[str, Any], base_dir: Path | None = None) -> None:
        target = Path(path).resolve()
        if base_dir is not None:
            resolved_base = Path(base_dir).resolve()
            if not target.is_relative_to(resolved_base):
                raise ValueError(f"Refusing to write JSON outside output_dir: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False),
            encoding="utf-8",
        )

    def _collect_pages(self, package: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        site = _as_dict(package.get("site_structure"))
        pages: Dict[str, Dict[str, Any]] = {}
        briefs = dict(_as_dict(site.get("page_briefs")))
        briefs.update(_as_dict(site.get("coverage_page_briefs")))
        for slug, brief in briefs.items():
            brief = _as_dict(brief)
            slug_str = str(slug)
            pages[slug_str] = {
                "slug": slug_str,
                "title": brief.get("title", slug_str),
                "type": brief.get("template", "article"),
                "primary_keyword": brief.get("primary_keyword", ""),
                "h2_count": len(brief.get("h2_outline")) if isinstance(brief.get("h2_outline"), list) else 0,
            }
        topics = _as_dict_list(_as_dict(package.get("research_dossier")).get("topics"))
        for topic in topics:
            topic_key = slugify(str(topic.get("topic_id") or "topic")) or "topic"
            topic_slug = f"/resources/costs-contracts/topics/{topic_key}/"
            prio = topic.get("priority_keywords")
            primary_kw = prio[0] if isinstance(prio, list) and prio else ""
            subtopics = topic.get("subtopics")
            pages.setdefault(
                topic_slug,
                {
                    "slug": topic_slug,
                    "title": topic.get("topic_name", topic_slug),
                    "type": "topic_hub",
                    "primary_keyword": primary_kw,
                    "h2_count": len(subtopics) if isinstance(subtopics, list) else 0,
                },
            )
        return pages

    def _build_service_structure_map(
        self,
        service_map: List[Dict[str, Any]],
        services_cfg: Dict[str, Any],
        cost_cfg: Dict[str, Any],
        contracts_cfg: Dict[str, Any],
    ) -> Dict[str, Any]:
        services_yaml = services_cfg.get("services") or {}
        costs_yaml = cost_cfg.get("services") or {}
        service_contracts = (
            ((contracts_cfg.get("contracts") or {}).get("service_contracts") or {}).get("services") or {}
        )

        rows = []
        for idx, row in enumerate(service_map):
            name = str(row.get("service_name") or "").strip() or f"service-{idx}"
            svc = services_yaml.get(name) or {}
            cost = costs_yaml.get(name) or {}
            contract = service_contracts.get(name) or {}
            raw_slug = row.get("service_page_slug")
            service_page = str(raw_slug).strip() if raw_slug else f"/services/{slugify(name) or 'service'}/"
            child_pages = [
                {
                    "page_type": child_type,
                    "slug": f"{service_page.rstrip('/')}/{child_type.replace('_', '-')}/",
                }
                for child_type in self.SERVICE_CHILD_PAGE_TYPES
            ]
            clause_keywords = []
            service_label = str(svc.get("display_name") or name).lower()
            for family_id, family in self.CLAUSE_FAMILIES.items():
                primary_signal = sorted(family["signals"])[0]
                clause_keywords.append(f"{service_label} {primary_signal} clause")
                clause_keywords.append(f"{service_label} {family_id.replace('_', ' ')}")
            rows.append(
                {
                    "service_name": name,
                    "display_name": svc.get("display_name", name),
                    "owner": svc.get("owner"),
                    "tier": svc.get("tier"),
                    "module": svc.get("module"),
                    "auth_mode": svc.get("auth_mode"),
                    "required_env": svc.get("required_env", []),
                    "dependencies": svc.get("dependencies", []),
                    "budget_usd": cost.get("budget_usd"),
                    "billable": cost.get("billable"),
                    "pricing": cost.get("pricing", {}),
                    "cost_formula": cost.get("cost_formula"),
                    "contract": {
                        "sla_tier": contract.get("sla_tier"),
                        "timeout_s": contract.get("timeout_s"),
                        "retries": contract.get("retries", {}),
                        "request_contract": contract.get("request_contract", {}),
                    },
                    "service_page_slug": service_page,
                    "child_pages": child_pages,
                    "topic_routes": row.get("topic_routes", []),
                    "all_topic_ids": row.get("all_topic_ids", []),
                    "all_topic_count": row.get("all_topic_count", 0),
                    "linked_pages": row.get("linked_pages", []),
                    "keywords": row.get("keywords", []),
                    "contract_clause_keywords": clause_keywords,
                }
            )
        return {"services": rows}

    def _build_clause_research_pack(
        self,
        service_structure: Dict[str, Any],
        topics: List[Dict[str, Any]],
        contracts_cfg: Dict[str, Any],
    ) -> Dict[str, Any]:
        contracts_text = json.dumps(contracts_cfg, ensure_ascii=True, default=str).lower()
        topic_keywords = []
        for topic in topics:
            topic_keywords.extend(topic.get("priority_keywords") or [])
            for sub in topic.get("subtopics") or []:
                topic_keywords.extend(sub.get("priority_keywords") or [])
        topic_blob = " ".join(str(k) for k in topic_keywords if k).lower()

        families = []
        for family_id, family in self.CLAUSE_FAMILIES.items():
            signals = set(family["signals"])
            service_coverage = []
            for row in service_structure.get("services", []):
                service_terms_parts = []
                service_terms_parts.extend(row.get("keywords") or [])
                service_terms_parts.extend(row.get("required_sections") or [])
                service_terms_parts.extend(row.get("contract_clause_keywords") or [])
                for route in row.get("topic_routes") or []:
                    service_terms_parts.append(route.get("topic_name") or "")
                    service_terms_parts.extend(route.get("keywords") or [])
                    for sub in route.get("subtopics") or []:
                        service_terms_parts.append(sub.get("subtopic_name") or "")
                        service_terms_parts.extend(sub.get("keywords") or [])
                service_terms = " ".join(str(p) for p in service_terms_parts if p).lower()
                hit = any(signal in service_terms for signal in signals)
                service_coverage.append(
                    {
                        "service_name": row.get("service_name"),
                        "covered": hit,
                        "matched_signals": sorted([s for s in signals if s in service_terms])[:8],
                    }
                )

            topic_hit = any(signal in topic_blob for signal in signals)
            contract_hit = any(signal in contracts_text for signal in signals)
            coverage_pct = 0.0
            if service_coverage:
                coverage_pct = round(
                    100.0 * sum(1 for item in service_coverage if item["covered"]) / len(service_coverage),
                    2,
                )
            families.append(
                {
                    "clause_family": family_id,
                    "description": family["description"],
                    "signals": sorted(signals),
                    "coverage": {
                        "service_coverage_pct": coverage_pct,
                        "topic_signal_present": topic_hit,
                        "contracts_signal_present": contract_hit,
                    },
                    "service_coverage": service_coverage,
                }
            )

        return {"clause_families": families}

    def _build_cost_intelligence_model(
        self,
        services_cfg: Dict[str, Any],
        cost_cfg: Dict[str, Any],
        service_structure: Dict[str, Any],
    ) -> Dict[str, Any]:
        cost_services = _as_dict(cost_cfg.get("services"))
        global_cfg = _as_dict(cost_cfg.get("global"))
        rows = []
        for service in service_structure.get("services", []):
            name = service["service_name"]
            cost = _as_dict(cost_services.get(name))
            pricing = _as_dict(cost.get("pricing"))
            unit_cost = _safe_nonneg_float(pricing.get("unit_cost_usd", 0.0), 0.0)
            budget = _safe_nonneg_float(cost.get("budget_usd", 0.0), 0.0)
            if unit_cost > 0.0 and budget > 0.0:
                ratio = budget / unit_cost
                base_units = int(ratio) if math.isfinite(ratio) else 0
            else:
                base_units = 0
            def _finite_usd(val: float) -> float:
                return round(val, 2) if math.isfinite(val) else 0.0

            scenarios = {
                "low": {"units": int(base_units * 0.6), "monthly_cost_usd": _finite_usd(budget * 0.6)},
                "base": {"units": base_units, "monthly_cost_usd": _finite_usd(budget)},
                "high": {"units": int(base_units * 1.4), "monthly_cost_usd": _finite_usd(budget * 1.4)},
            }
            rows.append(
                {
                    "service_name": name,
                    "budget_usd": budget,
                    "billable": bool(cost.get("billable")),
                    "unit": pricing.get("unit"),
                    "unit_cost_usd": unit_cost,
                    "cost_formula": cost.get("cost_formula"),
                    "scenarios": scenarios,
                    "annual_projection_usd": {
                        k: _finite_usd(v["monthly_cost_usd"] * 12)
                        for k, v in scenarios.items()
                    },
                }
            )

        total_monthly_base = round(
            sum(row["scenarios"]["base"]["monthly_cost_usd"] for row in rows), 2
        )
        if not math.isfinite(total_monthly_base):
            total_monthly_base = 0.0
        total_annual_base = round(total_monthly_base * 12, 2)
        if not math.isfinite(total_annual_base):
            total_annual_base = 0.0
        return {
            "currency": cost_cfg.get("currency", "USD"),
            "billing_window": global_cfg.get("billing_window", "monthly"),
            "global_budget_usd": global_cfg.get("default_budget_usd"),
            "totals": {
                "monthly_base_usd": total_monthly_base,
                "annual_base_usd": total_annual_base,
            },
            "services": rows,
        }

    def _build_crosslink_architecture(
        self,
        package: Dict[str, Any],
        service_structure: Dict[str, Any],
        topics: List[Dict[str, Any]],
        pages: Dict[str, Dict[str, Any]],
    ) -> Dict[str, Any]:
        pillar_slug = (
            _as_dict(_as_dict(package.get("site_structure")).get("pillar")).get("slug")
            or "/resources/costs-contracts/"
        )
        links: Set[Tuple[str, str, str]] = set()

        topic_slug_lookup = {}
        for topic in topics:
            topic_key = slugify(str(topic.get("topic_id") or "topic")) or "topic"
            topic_slug = f"/resources/costs-contracts/topics/{topic_key}/"
            topic_slug_lookup[topic.get("topic_id")] = topic_slug
            links.add((pillar_slug, topic_slug, "pillar_to_topic"))
            links.add((topic_slug, pillar_slug, "topic_to_pillar"))

        for service in service_structure.get("services", []):
            service_slug = service["service_page_slug"]
            links.add((pillar_slug, service_slug, "pillar_to_service"))
            links.add((service_slug, pillar_slug, "service_to_pillar"))
            for topic_id in service.get("all_topic_ids", []):
                topic_slug = topic_slug_lookup.get(topic_id)
                if topic_slug:
                    links.add((service_slug, topic_slug, "service_to_topic"))
                    links.add((topic_slug, service_slug, "topic_to_service"))
            for linked in service.get("linked_pages", []):
                links.add((service_slug, linked, "service_to_linked_page"))

        for topic in topics:
            topic_slug = topic_slug_lookup.get(topic.get("topic_id"))
            if not topic_slug:
                continue
            for subtopic in topic.get("subtopics", []):
                for mapped_page in subtopic.get("mapped_pages", []):
                    links.add((topic_slug, mapped_page, "topic_to_subtopic_page"))
                    links.add((mapped_page, topic_slug, "subtopic_page_to_topic"))

        # Fallback connectivity: ensure every page is connected to the pillar.
        for page_slug in pages.keys():
            if page_slug == pillar_slug:
                continue
            links.add((pillar_slug, page_slug, "pillar_to_page_fallback"))
            links.add((page_slug, pillar_slug, "page_to_pillar_fallback"))

        incoming = Counter()
        outgoing = Counter()
        for src, dst, _rel in links:
            outgoing[src] += 1
            incoming[dst] += 1

        all_page_slugs = sorted(pages.keys())
        orphan_pages = [slug for slug in all_page_slugs if incoming[slug] == 0 and outgoing[slug] == 0]

        return {
            "root_slug": pillar_slug,
            "links": [
                {"from": src, "to": dst, "type": rel}
                for src, dst, rel in sorted(links)
            ],
            "stats": {
                "total_links": len(links),
                "nodes_with_outgoing": len(outgoing),
                "nodes_with_incoming": len(incoming),
                "orphan_pages": orphan_pages,
            },
        }

    def _build_knowledge_graph(
        self,
        service_structure: Dict[str, Any],
        topics: List[Dict[str, Any]],
        keyword_universe: List[Dict[str, Any]],
        clause_pack: Dict[str, Any],
        crosslink_graph: Dict[str, Any],
    ) -> Dict[str, Any]:
        nodes: List[GraphNode] = []
        edges: List[GraphEdge] = []

        topic_index = {topic.get("topic_id"): topic for topic in topics}

        for service in service_structure.get("services", []):
            service_id = f"service:{service['service_name']}"
            page_id = f"page:{service['service_page_slug']}"
            nodes.append(GraphNode(service_id, "service", service["display_name"], {"tier": service.get("tier")}))
            nodes.append(GraphNode(page_id, "page", service["service_page_slug"], {"kind": "service"}))
            edges.append(GraphEdge(service_id, page_id, "has_page", {}))

            for topic_id in service.get("all_topic_ids", []):
                topic = topic_index.get(topic_id)
                topic_label = topic.get("topic_name") if topic else topic_id
                topic_node_id = f"topic:{topic_id}"
                nodes.append(GraphNode(topic_node_id, "topic", topic_label, {}))
                edges.append(GraphEdge(service_id, topic_node_id, "covers_topic", {}))

        for topic in topics:
            topic_id = topic.get("topic_id", "topic")
            topic_node = f"topic:{topic_id}"
            nodes.append(GraphNode(topic_node, "topic", topic.get("topic_name", topic_id), {}))
            for subtopic in topic.get("subtopics", []):
                sub_id = f"subtopic:{topic_id}:{subtopic.get('subtopic_id', 'sub')}"
                nodes.append(GraphNode(sub_id, "subtopic", subtopic.get("subtopic_name", "subtopic"), {}))
                edges.append(GraphEdge(topic_node, sub_id, "has_subtopic", {}))
                for kw in subtopic.get("priority_keywords", []):
                    kw_text = str(kw or "")
                    kw_id = f"keyword:{slugify(kw_text)}"
                    nodes.append(GraphNode(kw_id, "keyword", kw_text, {}))
                    edges.append(GraphEdge(sub_id, kw_id, "targets_keyword", {}))

        for kw in keyword_universe:
            kw_text = str(kw.get("keyword") or "")
            kw_id = f"keyword:{slugify(kw_text)}"
            nodes.append(
                GraphNode(
                    kw_id,
                    "keyword",
                    kw_text,
                    {
                        "intent": kw.get("intent"),
                        "search_volume": kw.get("search_volume"),
                        "opportunity_score": kw.get("opportunity_score"),
                    },
                )
            )

        for family in clause_pack.get("clause_families", []):
            clause_id = f"clause:{family['clause_family']}"
            nodes.append(GraphNode(clause_id, "clause_family", family["clause_family"], family["coverage"]))
            for coverage in family.get("service_coverage", []):
                if coverage.get("covered"):
                    edges.append(
                        GraphEdge(
                            f"service:{coverage['service_name']}",
                            clause_id,
                            "has_clause_coverage",
                            {"matched_signals": coverage.get("matched_signals", [])},
                        )
                    )

        for link in crosslink_graph.get("links", []):
            edges.append(
                GraphEdge(
                    f"page:{link['from']}",
                    f"page:{link['to']}",
                    "internal_link",
                    {"type": link.get("type")},
                )
            )

        dedup_nodes = {}
        for node in nodes:
            if node.id not in dedup_nodes:
                dedup_nodes[node.id] = node
        dedup_edges = {}
        for edge in edges:
            edge_id = (edge.source, edge.target, edge.relation)
            if edge_id not in dedup_edges:
                dedup_edges[edge_id] = edge

        return {
            "nodes": [
                {"id": node.id, "type": node.type, "label": node.label, "metadata": node.metadata}
                for node in dedup_nodes.values()
            ],
            "edges": [
                {"source": edge.source, "target": edge.target, "relation": edge.relation, "metadata": edge.metadata}
                for edge in dedup_edges.values()
            ],
        }

    def _build_coverage_gap_report(
        self,
        package: Dict[str, Any],
        service_structure: Dict[str, Any],
        clause_pack: Dict[str, Any],
        crosslink_graph: Dict[str, Any],
        pages: Dict[str, Dict[str, Any]],
    ) -> Dict[str, Any]:
        gaps: List[Dict[str, Any]] = []
        warnings: List[Dict[str, Any]] = []

        expected_services = {
            item["service_name"] for item in service_structure.get("services", [])
        }
        dossier = _as_dict(package.get("research_dossier"))
        mapped_services = {
            row.get("service_name")
            for row in _as_dict_list(dossier.get("service_page_topic_keyword_map"))
        }
        missing_services = sorted(expected_services - mapped_services)
        if missing_services:
            gaps.append({"type": "missing_services_in_map", "items": missing_services})

        for family in clause_pack.get("clause_families", []):
            pct = family.get("coverage", {}).get("service_coverage_pct", 0.0)
            if pct < 50.0:
                warnings.append(
                    {
                        "type": "low_clause_coverage",
                        "clause_family": family.get("clause_family"),
                        "service_coverage_pct": pct,
                    }
                )

        orphan_pages = crosslink_graph.get("stats", {}).get("orphan_pages", [])
        if orphan_pages:
            warnings.append({"type": "orphan_pages", "count": len(orphan_pages), "samples": orphan_pages[:30]})

        topics = _as_dict_list(dossier.get("topics"))
        thin_topics = [
            t.get("topic_id")
            for t in topics
            if len(t.get("subtopics") if isinstance(t.get("subtopics"), list) else []) == 0
        ]
        if thin_topics:
            warnings.append({"type": "topics_without_subtopics", "count": len(thin_topics), "samples": thin_topics[:50]})

        duplicate_keyword_count = self._duplicate_keyword_count(_as_dict_list(package.get("keyword_universe")))
        if duplicate_keyword_count > 0:
            warnings.append({"type": "duplicate_keywords", "count": duplicate_keyword_count})

        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "gaps": gaps,
            "warnings": warnings,
            "counts": {
                "services_expected": len(expected_services),
                "services_mapped": len(mapped_services),
                "pages": len(pages),
                "topics": len(topics),
            },
        }

    def _duplicate_keyword_count(self, rows: List[Dict[str, Any]]) -> int:
        normalized = [self._normalize_keyword(item.get("keyword", "")) for item in rows]
        counts = Counter([term for term in normalized if term])
        return sum(v - 1 for v in counts.values() if v > 1)

    def _normalize_keyword(self, term: str | None) -> str:
        line = str(term or "").strip().lower()
        line = re.sub(r"\s+", " ", line)
        return line

    def _build_site_map(
        self,
        package: Dict[str, Any],
        service_structure: Dict[str, Any],
        topics: List[Dict[str, Any]],
        pages: Dict[str, Dict[str, Any]],
    ) -> Dict[str, Any]:
        topic_hubs = [
            {
                "topic_id": topic.get("topic_id"),
                "topic_name": topic.get("topic_name"),
                "slug": f"/resources/costs-contracts/topics/{slugify(str(topic.get('topic_id') or 'topic')) or 'topic'}/",
            }
            for topic in topics
        ]
        return {
            "root": "/resources/costs-contracts/",
            "pages": sorted(pages.values(), key=lambda item: item["slug"]),
            "services": service_structure.get("services", []),
            "topic_hubs": topic_hubs,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    def _build_page_blueprints(
        self,
        package: Dict[str, Any],
        service_structure: Dict[str, Any],
        topics: List[Dict[str, Any]],
        pages: Dict[str, Dict[str, Any]],
    ) -> Dict[str, Any]:
        site = _as_dict(package.get("site_structure"))
        briefs = dict(_as_dict(site.get("page_briefs")))
        briefs.update(_as_dict(site.get("coverage_page_briefs")))

        topic_lookup = {topic.get("topic_id"): topic.get("topic_name") for topic in topics}
        service_pages = {service["service_page_slug"]: service["service_name"] for service in service_structure.get("services", [])}

        blueprints = []
        for slug, page in pages.items():
            brief = briefs.get(slug) or {}
            assigned_services = [name for s_slug, name in service_pages.items() if slug.startswith(s_slug.rstrip("/") + "/") or slug == s_slug]
            assigned_topics = []
            for topic_id, topic_name in topic_lookup.items():
                topic_key = slugify(str(topic_id or "topic")) or "topic"
                topic_slug = f"/resources/costs-contracts/topics/{topic_key}/"
                if slug == topic_slug:
                    assigned_topics.append({"topic_id": topic_id, "topic_name": topic_name})

            blueprints.append(
                {
                    "slug": slug,
                    "title": brief.get("title", page.get("title", slug)),
                    "type": page.get("type", "article"),
                    "primary_keyword": brief.get("primary_keyword", page.get("primary_keyword", "")),
                    "secondary_keywords": brief.get("secondary_keywords", []),
                    "required_sections": brief.get("required_sections", []),
                    "target_word_count": brief.get("target_word_count", 1200),
                    "assigned_services": assigned_services,
                    "assigned_topics": assigned_topics,
                }
            )
        return {"pages": sorted(blueprints, key=lambda row: row["slug"])}

    def _build_topic_subtopic_keyword_index(
        self,
        topics: List[Dict[str, Any]],
        keyword_universe: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        intent_index: Dict[str, List[str]] = defaultdict(list)
        for row in _as_dict_list(keyword_universe):
            raw_intent = row.get("intent")
            intent = str(raw_intent).strip() if raw_intent not in (None, "") else "informational"
            intent = intent or "informational"
            if len(intent_index[intent]) < 5000:
                intent_index[intent].append(str(row.get("keyword") or ""))

        topic_rows = []
        for topic in topics:
            topic_rows.append(
                {
                    "topic_id": topic.get("topic_id"),
                    "topic_name": topic.get("topic_name"),
                    "keyword_count": topic.get("keyword_count", 0),
                    "priority_keywords": topic.get("priority_keywords", []),
                    "subtopics": topic.get("subtopics", []),
                }
            )

        return {
            "topics": topic_rows,
            "intent_index": dict(sorted(intent_index.items())),
            "keyword_count_total": len(keyword_universe),
        }
