"""Regression tests for orchestrator progress and pipeline status reporting."""

import asyncio

from src.orchestrator import SEOGEOOrchestrator


def test_execute_phase_updates_current_phase():
    orchestrator = SEOGEOOrchestrator()

    result = asyncio.run(
        orchestrator.execute_phase(
            3,
            {
                "target_url": "https://example.com",
                "target_keywords": ["seo automation"],
            },
        )
    )

    assert result["status"] == "completed"
    assert result["phase"] == 3
    assert orchestrator.current_phase == 3
    assert orchestrator.results["phase_3"]["phase"] == 3


def test_execute_full_pipeline_reports_partial_failure_and_last_phase():
    orchestrator = SEOGEOOrchestrator()

    async def fail_phase(_data):
        raise RuntimeError("phase 4 exploded")

    orchestrator._phase_4_content_optimization = fail_phase

    results = asyncio.run(
        orchestrator.execute_full_pipeline(
            {
                "target_url": "https://example.com",
                "target_keywords": ["seo automation"],
            }
        )
    )

    assert results["overall_status"] == "partial_failure"
    assert results["failed_phases"] == [4]
    assert results["results"]["phase_4"]["status"] == "failed"
    assert results["results"]["phase_4"]["phase"] == 4
    assert "phase 4 exploded" in results["results"]["phase_4"]["error"]
    assert orchestrator.current_phase == 9
