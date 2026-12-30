import logging
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException

from src.keyword_researcher import KeywordResearcher
from src.api.schemas import (
    SEOFrameworkRequest,
    SEOFrameworkResponse,
    SEODraftsRequest,
    SEODraftsResponse,
)

logger = logging.getLogger("SEO_GEO_Framework.Routes.Framework")

try:
    from scripts.generate_seo_framework import generate_framework_artifacts
except ImportError:  # pragma: no cover - scripts/ not bundled in slim container image
    generate_framework_artifacts = None

try:
    from scripts.generate_seo_drafts import generate_drafts_from_package_file
except ImportError:  # pragma: no cover - scripts/ not bundled in slim container image
    generate_drafts_from_package_file = None

router = APIRouter(prefix="/api/v1", tags=["framework"])


def _validate_optional_path(raw: Optional[str], field_name: str, default: Path) -> Path:
    if raw is None or not raw.strip():
        return default
    if "\x00" in raw or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid {field_name}: path must not contain control characters.",
        )
    return Path(raw)


@router.post("/framework/seo", response_model=SEOFrameworkResponse)
async def generate_seo_framework(request: SEOFrameworkRequest) -> SEOFrameworkResponse:
    try:
        if request.write_artifacts:
            if generate_framework_artifacts is None:
                raise HTTPException(
                    status_code=503,
                    detail="Artifact script generator is unavailable in this deployment.",
                )
            output_json = _validate_optional_path(request.output_json, "output_json", Path("output/seo_framework.json"))
            output_md = _validate_optional_path(request.output_md, "output_md", Path("docs/SEO_SITE_STRUCTURE.md"))
            package = generate_framework_artifacts(
                seed_topic=request.topic,
                base_url=request.base_url,
                json_path=output_json,
                md_path=output_md,
                enable_live=request.enable_live,
                target_keyword_count=request.target_keyword_count,
                target_topic_count=request.target_topic_count,
                max_spokes_per_cluster=request.max_spokes_per_cluster,
                max_repository_terms=request.max_repository_terms,
            )
            return SEOFrameworkResponse(
                status="success",
                topic=package.get("topic", request.topic),
                framework_type=package.get("framework_type", "generic_seo_templates_and_apps"),
                keywords=len(package.get("keyword_universe", [])),
                topics=len(package.get("research_dossier", {}).get("topics", [])),
                app_pages=len(package.get("coverage_matrix", [])),
                templates=len(package.get("template_library", [])),
                flows=len(package.get("app_flows", [])),
                output_json=str(output_json),
                output_md=str(output_md),
                framework=package if request.include_framework else None,
            )

        planner = KeywordResearcher(enable_live=request.enable_live)
        package = planner.build_seo_template_framework(
            seed_topic=request.topic,
            base_url=request.base_url,
            target_keyword_count=request.target_keyword_count,
            target_topic_count=request.target_topic_count,
            max_spokes_per_cluster=request.max_spokes_per_cluster,
            max_repository_terms=request.max_repository_terms,
        )
        return SEOFrameworkResponse(
            status="success",
            topic=package.get("topic", request.topic),
            framework_type=package.get("framework_type", "generic_seo_templates_and_apps"),
            keywords=len(package.get("keyword_universe", [])),
            topics=len(package.get("research_dossier", {}).get("topics", [])),
            app_pages=len(package.get("coverage_matrix", [])),
            templates=len(package.get("template_library", [])),
            flows=len(package.get("app_flows", [])),
            framework=package if request.include_framework else None,
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Failed to generate SEO framework: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to generate SEO framework.")


@router.post("/framework/seo/drafts", response_model=SEODraftsResponse)
async def generate_seo_drafts(request: SEODraftsRequest) -> SEODraftsResponse:
    if generate_drafts_from_package_file is None:
        raise HTTPException(
            status_code=503,
            detail="Draft generator script is unavailable in this deployment.",
        )
    package_json = _validate_optional_path(request.package_json, "package_json", Path("output/seo_framework.json"))
    output_root = _validate_optional_path(request.output_root, "output_root", Path("output/seo_site"))
    try:
        manifest = generate_drafts_from_package_file(
            package_json=package_json,
            output_root=output_root,
            seed_topic=request.topic,
            base_url=request.base_url,
            enable_live=request.enable_live,
        )
        return SEODraftsResponse(
            status="success",
            topic=manifest.get("topic", request.topic),
            draft_count=manifest.get("draft_count", 0),
            flow_count=manifest.get("flow_count", 0),
            output_root=manifest.get("output_root", str(output_root)),
        )
    except HTTPException:
        raise
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Failed to generate SEO drafts: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to generate SEO drafts.")
