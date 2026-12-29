"""
Integration tests for SEO/GEO Framework
"""

import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


class TestSchemaImport:
    def test_row_payload_import(self):
        from row_payload import RowPayloadTemplate

        payload = RowPayloadTemplate(post_id=1, post_title="Test Article", focus_keyword="test")
        assert payload.post_id == 1
        assert payload.post_title == "Test Article"


class TestOrchestratorImport:
    def test_orchestrator_import(self):
        from orchestrator import SEOGEOOrchestrator

        orch = SEOGEOOrchestrator()
        assert orch is not None


class TestAgentImports:
    def test_ia_architect_import(self):
        from ia_architect import IAArchitect

        ia = IAArchitect()
        assert ia is not None

    def test_geo_researcher_import(self):
        from geo_researcher import GEOResearcher

        geo = GEOResearcher()
        assert geo is not None

    def test_master_copywriter_import(self):
        from master_copywriter import MasterCopywriter

        mc = MasterCopywriter()
        assert mc is not None

    def test_schema_engineer_import(self):
        from schema_engineer import SchemaEngineer

        se = SchemaEngineer()
        assert se is not None

    def test_media_studio_import(self):
        from media_studio import MediaStudio

        ms = MediaStudio()
        assert ms is not None


class TestIAArchitectFunctionality:
    def test_generate_h2_questions(self):
        from ia_architect import IAArchitect
        from row_payload import RowPayloadTemplate

        ia = IAArchitect()
        payload = RowPayloadTemplate(
            post_id=1, post_title="Python SEO Guide", focus_keyword="python seo"
        )
        result = ia.generate_h2_questions(payload)
        assert result is not None

    def test_design_citable_blocks(self):
        from ia_architect import IAArchitect
        from row_payload import RowPayloadTemplate

        ia = IAArchitect()
        payload = RowPayloadTemplate(
            post_id=1, post_title="Python SEO Guide", focus_keyword="python seo"
        )
        result = ia.design_citable_blocks(payload)
        assert result is not None
