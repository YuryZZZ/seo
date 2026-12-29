"""Tests for Master Automation Registry and Full 200-Field Automator Integration."""

import pytest
import sys
import os

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.automation.master_registry import (
    MasterAutomationRegistry, master_registry, get_master_registry
)
from src.automation.fields.base_automator import ValidationResult


class TestMasterRegistry:
    """Comprehensive tests for the master automation registry."""

    def test_registry_exists_and_singleton(self):
        """Test that master registry is initialized and singleton works."""
        assert master_registry is not None
        assert isinstance(master_registry, MasterAutomationRegistry)
        assert get_master_registry() is master_registry

    def test_all_200_numbered_automators_registered(self):
        """Test that all 200 numbered field automators (001 to 200) are registered."""
        registered_fields = set(master_registry.get_registered_fields())
        for i in range(1, 201):
            field_id = f"{i:03d}"
            assert field_id in registered_fields, f"Field {field_id} is not registered in master_registry"

    def test_section_automators_registered(self):
        """Test that section-based automators are registered alongside numbered automators."""
        registered_fields = set(master_registry.get_registered_fields())
        expected_sections = ["A7", "A9", "B1", "C13", "A16", "A17", "A18", "A19", "E12", "E13", "E16", "E17", "J1", "J2", "J3", "J4", "J5", "L1", "L2", "M1", "N1", "N2"]
        for sec_id in expected_sections:
            assert sec_id in registered_fields, f"Section automator {sec_id} not registered"

    def test_automation_stats(self):
        """Test automation statistics reporting."""
        stats = master_registry.get_automation_stats()
        assert isinstance(stats, dict)
        assert stats["total_fields"] == 200
        assert stats["registered_automators"] >= 222
        assert stats["coverage_percentage"] >= 100.0
        assert stats["missing_fields"] == 0
        assert isinstance(stats["registered_field_ids"], list)

    def test_automate_numbered_field_returns_valid_result(self):
        """Test that automate_field executes numbered automators via the adapter."""
        # Test Meta Title (001)
        res_001 = master_registry.automate_field("001", {"focus_keyword": "cloud hosting", "brand_name": "Acme"})
        assert isinstance(res_001, ValidationResult)
        assert res_001.is_valid is True
        assert "Cloud Hosting" in res_001.value

        # Test Meta Description (002)
        res_002 = master_registry.automate_field("002", {"focus_keyword": "cloud hosting"})
        assert isinstance(res_002, ValidationResult)
        assert res_002.is_valid is True

        # Test Technical SEO Audit (020)
        res_020 = master_registry.automate_field("020", {"https": True, "has_robots": True})
        assert isinstance(res_020, ValidationResult)
        assert res_020.is_valid is True
        assert isinstance(res_020.value, str)

        # Test Keyword Clustering (050)
        res_050 = master_registry.automate_field("050", {"focus_keyword": "seo tools"})
        assert isinstance(res_050, ValidationResult)
        assert res_050.is_valid is True
        assert isinstance(res_050.value, list)

        # Test Field 100 (reading_level / performance)
        res_100 = master_registry.automate_field("100", {})
        assert isinstance(res_100, ValidationResult)
        assert res_100.is_valid is True
        assert res_100.value == 18.0

        # Test Field 196 (security_txt)
        res_196 = master_registry.automate_field("196", {"security_txt": True})
        assert isinstance(res_196, ValidationResult)
        assert res_196.is_valid is True
        assert res_196.value is True

        # Test Field 200 (ethereum_address)
        res_200 = master_registry.automate_field("200", {"ethereum_address": "0x71C7656EC7ab88b098defB751B7401B5f6d8976F"})
        assert isinstance(res_200, ValidationResult)
        assert res_200.is_valid is True
        assert res_200.value == "0x71C7656EC7ab88b098defB751B7401B5f6d8976F"

    def test_automate_field_not_registered(self):
        """Test automate_field behavior when field is not registered."""
        res = master_registry.automate_field("NONEXISTENT_999", {"test": "val"})
        assert isinstance(res, ValidationResult)
        assert res.is_valid is False
        assert "No automator registered" in res.error_message

    def test_automate_all_with_field_ids_filter(self):
        """Test automating a specific subset of fields using field_ids."""
        subset = ["001", "002", "196", "200"]
        results = master_registry.automate_all(
            input_data={"focus_keyword": "kubernetes", "brand_name": "DevCorp"},
            field_ids=subset
        )
        assert isinstance(results, dict)
        assert set(results.keys()) == set(subset)
        for fid in subset:
            assert isinstance(results[fid], ValidationResult)
            assert results[fid].is_valid is True

    def test_automate_field_context_merging(self):
        """Test that input_data and context are properly merged."""
        input_data = {"focus_keyword": "python"}
        context = {"brand_name": "TestLab"}
        res = master_registry.automate_field("001", input_data=input_data, context=context)
        assert res.is_valid is True
        assert "Python" in res.value
        assert "TestLab" in res.value

    def test_adapter_handles_automator_exception_gracefully(self):
        """Test that exceptions in automators are safely caught and return error ValidationResult."""
        class FailingAutomator:
            def automate(self, ctx):
                raise RuntimeError("Simulated failure")
        
        test_registry = MasterAutomationRegistry()
        test_registry.registry.register("FAIL_01", FailingAutomator())
        res = test_registry.automate_field("FAIL_01", {})
        assert res.is_valid is False
        assert "Automation error: Simulated failure" in res.error_message

    def test_automate_field_section_automator(self):
        """Test automate_field on a section-based BaseFieldAutomator."""
        res = master_registry.automate_field("A7", {"A2": "target keyword", "post_title": "Best target keyword Guide"})
        assert isinstance(res, ValidationResult)
        assert res.is_valid is True
        assert "Target Keyword" in res.value
        assert isinstance(res.value, str)
        assert len(res.value) > 0

    def test_adapter_bool_validate_and_low_score_warning(self):
        """Test adapter handles automators with boolean validate and low score warnings."""
        class CustomAutomator:
            def automate(self, ctx):
                return "custom_val"
            def validate(self, val):
                return True  # Returns bool, not tuple
            def score(self, val):
                return 0.2  # Trigger low score warning (< 0.5)

        test_registry = MasterAutomationRegistry()
        test_registry.registry.register("CUSTOM_01", CustomAutomator())
        res = test_registry.automate_field("CUSTOM_01", {})
        assert res.is_valid is True
        assert res.value == "custom_val"
        assert len(res.warnings) == 1
        assert "Low quality score: 0.2" in res.warnings[0]

    def test_automate_all_no_filter(self):
        """Test automate_all executes across all registered automators when field_ids is None."""
        results = master_registry.automate_all({"focus_keyword": "ai testing"})
        assert isinstance(results, dict)
        assert len(results) >= 222
        assert "001" in results
        assert "A7" in results

