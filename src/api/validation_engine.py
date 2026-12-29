"""SEO/GEO Phase 10 Validation Engine (TASK-114).

Enterprise Multi-Dimensional SEO Validation, 12-Gate Quality Auditing,
Composite Health Scoring & Actionable Remediation Engine.

Evaluates draft content, on-page assets, schema markup, and metadata
against the 12 production validation gates defined in the SEO/GEO Framework,
aggregates scores across 5 core SEO dimensions, determines publication
readiness, and generates prioritized remediation directives.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from src.validation_gates import GateRegistry, GateResult
from src.api.schemas import (
    GateSeverity,
    GateStatus,
    PublishReadiness,
    ValidationGateId,
    GateAuditResult,
    DimensionScore,
    ValidationRemediation,
    ContentValidationRequest,
    ContentValidationResponse,
    ValidationStandardsResponse,
)


class ValidationEngine:
    """Enterprise validation and multi-gate SEO quality scoring engine."""

    GATE_METADATA: Dict[str, Dict[str, Any]] = {
        ValidationGateId.HELPFUL_CONTENT.value: {
            "name": "Helpful Content Self-Assessment",
            "dimension": "On-Page SEO",
            "severity": GateSeverity.CRITICAL,
            "weight": 1.0,
            "action_on_fail": "Expand substantive content to 300+ words, add structured paragraphs, and eliminate keyword stuffing.",
        },
        ValidationGateId.VISIBLE_SCHEMA.value: {
            "name": "Visible Schema Fidelity",
            "dimension": "Technical & Schema",
            "severity": GateSeverity.MAJOR,
            "weight": 0.8,
            "action_on_fail": "Ensure all entities, author names, and headlines declared in Schema.org JSON-LD match visible page text.",
        },
        ValidationGateId.PINTEREST_PAYLOAD.value: {
            "name": "Pinterest API V5 Payload",
            "dimension": "Media & Accessibility",
            "severity": GateSeverity.MINOR,
            "weight": 0.4,
            "action_on_fail": "Format Pinterest pin with title (<=100 chars), description (<=500 chars), valid destination link, and media source.",
        },
        ValidationGateId.YOUTUBE_CAPTIONS.value: {
            "name": "YouTube Captions Snippet",
            "dimension": "Media & Accessibility",
            "severity": GateSeverity.MINOR,
            "weight": 0.4,
            "action_on_fail": "Attach video captions, transcript snippet, or timestamped key moments for video content.",
        },
        ValidationGateId.AI_SIGNATURE.value: {
            "name": "AI Signature Detection",
            "dimension": "GEO & AI Overviews",
            "severity": GateSeverity.MAJOR,
            "weight": 0.9,
            "action_on_fail": "Rewrite copy to replace AI tell-words ('delve', 'tapestry', 'realm', 'in conclusion') with direct factual prose.",
        },
        ValidationGateId.IMAGE_SIZE.value: {
            "name": "Image Size Policy (Discover)",
            "dimension": "Media & Accessibility",
            "severity": GateSeverity.MINOR,
            "weight": 0.5,
            "action_on_fail": "Resize primary feature images to at least 1200px width with max-image-preview:large robots directive.",
        },
        ValidationGateId.AUTHOR_EEAT.value: {
            "name": "Author E-E-A-T Credential",
            "dimension": "E-E-A-T & Trust",
            "severity": GateSeverity.MAJOR,
            "weight": 0.9,
            "action_on_fail": "Add verifiable author byline, biographical credentials, sameAs authority links, or Organization trust schema.",
        },
        ValidationGateId.H2_RATIO.value: {
            "name": "H2 Question Ratio",
            "dimension": "On-Page SEO",
            "severity": GateSeverity.MINOR,
            "weight": 0.6,
            "action_on_fail": "Reformat at least 50% of H2 subheadings into natural query questions for voice and PAA optimization.",
        },
        ValidationGateId.BLUF_PRESENCE.value: {
            "name": "BLUF Presence",
            "dimension": "GEO & AI Overviews",
            "severity": GateSeverity.MAJOR,
            "weight": 0.9,
            "action_on_fail": "Position a concise Bottom Line Up Front (BLUF) direct answer (>=50 chars) in the opening 150 words.",
        },
        ValidationGateId.ALT_TEXT.value: {
            "name": "Alt Text Accessibility",
            "dimension": "Media & Accessibility",
            "severity": GateSeverity.MAJOR,
            "weight": 0.7,
            "action_on_fail": "Provide descriptive, contextual alt text for all visual media; avoid empty strings or generic terms like 'image'.",
        },
        ValidationGateId.CANONICAL_INTEGRITY.value: {
            "name": "Canonical Integrity",
            "dimension": "Technical & Schema",
            "severity": GateSeverity.CRITICAL,
            "weight": 1.0,
            "action_on_fail": "Specify valid self-referential or intentional cross-domain canonical URL matching protocol and host.",
        },
        ValidationGateId.RICH_RESULTS.value: {
            "name": "Rich Results Validator",
            "dimension": "Technical & Schema",
            "severity": GateSeverity.MAJOR,
            "weight": 0.9,
            "action_on_fail": "Fix Schema.org structured data to include mandatory Google Rich Result properties (e.g. headline, author, mainEntity).",
        },
    }

    DIMENSION_WEIGHTS: Dict[str, float] = {
        "On-Page SEO": 0.25,
        "GEO & AI Overviews": 0.25,
        "E-E-A-T & Trust": 0.20,
        "Technical & Schema": 0.20,
        "Media & Accessibility": 0.10,
    }

    def __init__(self, registry: Optional[GateRegistry] = None) -> None:
        """Initialize the validation engine with core gate registry."""
        self.registry = registry or GateRegistry()

    def _normalize_request_payload(self, req: ContentValidationRequest) -> Dict[str, Any]:
        """Transform ContentValidationRequest into dictionary expected by GateRegistry."""
        data: Dict[str, Any] = {
            "content": req.content if req.content.strip() else " ",
            "target_url": req.target_url or "",
            "page_url": req.target_url or "",
            "focus_keyword": req.focus_keyword or "",
            "keyword": req.focus_keyword or "",
            "title": req.title or "",
            "meta_description": req.meta_description or "",
            "canonical_url": req.canonical_url or "",
        }

        # H2 headings handling
        if req.h2_headings is not None:
            data["h2_headings"] = req.h2_headings
            data["h2s"] = req.h2_headings
        else:
            # Extract H2 headings from Markdown if not explicitly supplied
            h2_matches = re.findall(r"^##\s+(.+)$", req.content, flags=re.MULTILINE)
            data["h2_headings"] = h2_matches
            data["h2s"] = h2_matches

        # BLUF detection: locate first substantial non-heading paragraph
        paragraphs = [p.strip() for p in req.content.split("\n\n") if p.strip()]
        for p in paragraphs:
            if not p.startswith("#") and len(p) >= 50:
                data["bluf"] = p
                data["bluf_paragraph"] = p
                break

        # Images handling
        if req.images is not None:
            data["images"] = req.images
        else:
            data["images"] = []

        # Schema handling
        if req.schema_markup is not None:
            data["schema"] = req.schema_markup
            data["schemas"] = req.schema_markup
        else:
            data["schema"] = {}
            data["schemas"] = {}

        # Author handling
        if req.author is not None:
            data["author"] = req.author
        else:
            data["author"] = {}

        # Video handling
        if req.video is not None:
            data["has_video"] = True
            data["youtube_captions"] = req.video.get("captions") or req.video.get("transcript") or ""
            data["video_transcript"] = data["youtube_captions"]
            if not req.video.get("captions_available", True):
                data["youtube_captions"] = ""
                data["video_transcript"] = ""
        else:
            data["has_video"] = False
            data["youtube_captions"] = ""
            data["video_transcript"] = ""

        # Pinterest handling
        if req.pinterest_payload is not None:
            data["pinterest_payload"] = req.pinterest_payload
        else:
            data["pinterest_payload"] = {}

        return data

    def audit_single_gate(self, gate_id: str, request: ContentValidationRequest) -> GateAuditResult:
        """Evaluate a single validation gate by ID."""
        if gate_id not in self.GATE_METADATA:
            valid_ids = list(self.GATE_METADATA.keys())
            raise ValueError(f"Unknown validation gate ID '{gate_id}'. Must be one of {valid_ids}")

        meta = self.GATE_METADATA[gate_id]
        gate_name = meta["name"]
        gate_obj = self.registry.gates.get(gate_name)

        if not gate_obj:
            raise ValueError(f"Gate '{gate_name}' not registered in GateRegistry")

        payload = self._normalize_request_payload(request)
        result: GateResult = gate_obj.rule(payload)

        status, score = self._evaluate_status_and_score(gate_id, result)

        return GateAuditResult(
            gate_id=gate_id,
            gate_name=gate_name,
            status=status,
            passed=result.passed,
            score=score,
            severity=meta["severity"],
            message=result.message,
            action_on_fail=meta["action_on_fail"],
            details=result.details or {},
        )

    def _evaluate_status_and_score(self, gate_id: str, result: GateResult) -> Tuple[GateStatus, float]:
        """Determine GateStatus and numerical score from GateResult."""
        details = result.details or {}
        if details.get("skipped", False):
            return GateStatus.SKIPPED, 100.0

        if result.passed:
            # Check for warnings like canonical mismatch or partial advisories
            if details.get("match") is False:
                return GateStatus.WARNING, 80.0
            return GateStatus.PASSED, 100.0

        # Failed cases
        if gate_id == ValidationGateId.HELPFUL_CONTENT.value:
            # Word count partial credit
            wc = details.get("word_count", 0)
            if wc > 0:
                score = min(50.0, round((wc / 300.0) * 50.0, 1))
            else:
                score = 0.0
            return GateStatus.FAILED, score

        if gate_id == ValidationGateId.AI_SIGNATURE.value:
            tells = len(details.get("tells_found", []))
            score = max(10.0, 50.0 - tells * 10.0)
            return GateStatus.FAILED, max(0.0, score)

        if gate_id == ValidationGateId.H2_RATIO.value:
            ratio = details.get("ratio", 0.0)
            return GateStatus.WARNING, round(ratio * 100.0, 1)

        if gate_id == ValidationGateId.IMAGE_SIZE.value:
            return GateStatus.WARNING, 50.0

        if gate_id == ValidationGateId.ALT_TEXT.value:
            total = details.get("total", 1)
            missing = details.get("missing", 0)
            ratio = (total - missing) / max(1, total)
            return GateStatus.FAILED, round(ratio * 70.0, 1)

        return GateStatus.FAILED, 25.0

    def audit_content(self, request: ContentValidationRequest) -> ContentValidationResponse:
        """Run comprehensive multi-gate SEO validation, dimensional scoring, and readiness grading."""
        gate_results: List[GateAuditResult] = []
        gates_passed = 0
        gates_warning = 0
        gates_failed = 0

        # Run all 12 gates
        for gid in ValidationGateId:
            res = self.audit_single_gate(gid.value, request)
            gate_results.append(res)
            if res.status in (GateStatus.PASSED, GateStatus.SKIPPED):
                gates_passed += 1
            elif res.status == GateStatus.WARNING:
                gates_warning += 1
            else:
                gates_failed += 1

        # Calculate dimension scores
        dimension_scores: Dict[str, DimensionScore] = {}
        dim_gate_map: Dict[str, List[GateAuditResult]] = {dim: [] for dim in self.DIMENSION_WEIGHTS}

        for res in gate_results:
            dim = self.GATE_METADATA[res.gate_id]["dimension"]
            dim_gate_map[dim].append(res)

        composite_score = 0.0
        for dim_name, weight in self.DIMENSION_WEIGHTS.items():
            dim_gates = dim_gate_map[dim_name]
            total_d = len(dim_gates)
            passed_d = sum(1 for g in dim_gates if g.status in (GateStatus.PASSED, GateStatus.SKIPPED))
            
            if total_d > 0:
                dim_avg = sum(g.score for g in dim_gates) / total_d
            else:  # pragma: no cover
                dim_avg = 100.0

            dim_score = round(dim_avg, 1)
            dimension_scores[dim_name] = DimensionScore(
                dimension_name=dim_name,
                score=dim_score,
                weight=weight,
                gates_total=total_d,
                gates_passed=passed_d,
            )
            composite_score += dim_score * weight

        composite_score = round(composite_score, 1)

        # Determine publication readiness
        has_critical_failure = any(
            g.severity == GateSeverity.CRITICAL and g.status == GateStatus.FAILED
            for g in gate_results
        )
        has_major_failure = any(
            g.severity == GateSeverity.MAJOR and g.status == GateStatus.FAILED
            for g in gate_results
        )

        if has_critical_failure or composite_score < 65.0:
            publish_readiness = PublishReadiness.REJECTED
        elif composite_score >= 85.0 and not has_major_failure:
            publish_readiness = PublishReadiness.PRODUCTION_READY
        else:
            publish_readiness = PublishReadiness.NEEDS_REVISION

        # Prioritized recommendations
        recommendations: List[ValidationRemediation] = []
        # Sort failed and warning gates by severity (CRITICAL, then MAJOR, then MINOR)
        severity_order = {GateSeverity.CRITICAL: 1, GateSeverity.MAJOR: 2, GateSeverity.MINOR: 3}
        actionable_gates = [g for g in gate_results if g.status in (GateStatus.FAILED, GateStatus.WARNING)]
        actionable_gates.sort(key=lambda g: (severity_order[g.severity], g.score))

        for idx, g in enumerate(actionable_gates, start=1):
            recommendations.append(
                ValidationRemediation(
                    priority=idx,
                    gate_id=g.gate_id,
                    gate_name=g.gate_name,
                    severity=g.severity,
                    issue=g.message,
                    recommendation=g.action_on_fail,
                    suggested_action=f"Remediate [{g.gate_name}] ({g.severity.value}): {g.action_on_fail}",
                )
            )

        summary = (
            f"SEO validation completed with quality score {composite_score}/100. "
            f"Readiness: {publish_readiness.value.upper()}. "
            f"Gates passed: {gates_passed}/{len(gate_results)}, "
            f"warnings: {gates_warning}, failures: {gates_failed}."
        )

        return ContentValidationResponse(
            seo_quality_score=composite_score,
            publish_readiness=publish_readiness,
            summary=summary,
            total_gates_evaluated=len(gate_results),
            gates_passed=gates_passed,
            gates_warning=gates_warning,
            gates_failed=gates_failed,
            dimension_scores=dimension_scores,
            gate_results=gate_results,
            prioritized_recommendations=recommendations,
        )

    def get_standards(self) -> ValidationStandardsResponse:
        """Retrieve authoritative catalog of validation rules, weights, and thresholds."""
        gates_catalog: List[Dict[str, Any]] = []
        for gid, meta in self.GATE_METADATA.items():
            gates_catalog.append({
                "gate_id": gid,
                "gate_name": meta["name"],
                "dimension": meta["dimension"],
                "severity": meta["severity"].value,
                "weight": meta["weight"],
                "action_on_fail": meta["action_on_fail"],
            })

        dimensions_catalog: Dict[str, Dict[str, Any]] = {
            dim: {
                "weight": weight,
                "description": f"Quality scoring dimension focusing on {dim.lower()} compliance",
            }
            for dim, weight in self.DIMENSION_WEIGHTS.items()
        }

        readiness_thresholds = {
            "production_ready": {
                "min_score": 85.0,
                "max_critical_failures": 0,
                "max_major_failures": 0,
                "description": "Ready for live publishing and indexing without human intervention.",
            },
            "needs_revision": {
                "min_score": 65.0,
                "max_critical_failures": 0,
                "description": "Requires editorial revision to address major or minor gate warnings.",
            },
            "rejected": {
                "criteria": "Score < 65.0 OR any critical gate failure.",
                "description": "Violates fundamental SEO or technical integrity policies; publishing blocked.",
            },
        }

        return ValidationStandardsResponse(
            framework_version="1.0.0",
            total_gates=len(self.GATE_METADATA),
            dimensions=dimensions_catalog,
            gates=gates_catalog,
            readiness_thresholds=readiness_thresholds,
        )
