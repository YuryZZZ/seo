"""Malformed-URL hardening unit tests + AST guard for Wave 3 non-API `src/` modules (TASK-220).

Covers all 6 final modules:
1. `src/automation/field_automators/field_004_automator.py` (`Field004Automator`)
2. `src/automators/section_d/canonical_url_automator.py` (`CanonicalURLAutomator`)
3. `src/automators/section_d/canonicalization_automator.py` (`CanonicalizationAutomator`)
4. `src/automators/section_d/robots_txt_automator.py` (`RobotsTxtAutomator`)
5. `src/leonardo/utils.py` (`generate_image_id`)
6. `src/validation_leonardo.py` (`InputSanitizer.sanitize_url`)

Strictly offline / zero GCP / zero network.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

import pytest

from src.automation.field_automators.field_004_automator import Field004Automator
import src.automators.section_d.canonical_url_automator as canonical_url_mod
import src.automators.section_d.canonicalization_automator as canonicalization_mod
from src.automators.section_d.canonical_url_automator import CanonicalURLAutomator
from src.automators.section_d.canonicalization_automator import CanonicalizationAutomator
from src.automators.section_d.robots_txt_automator import RobotsTxtAutomator
from src.leonardo.utils import generate_image_id
from src.validation_leonardo import InputSanitizer, SecurityError, ValidationError


class _ConcreteCanonicalURLAutomator(CanonicalURLAutomator):
    def generate(self, content: str, context: dict[str, Any]) -> Any:
        return None

    def validate(self, value: Any) -> bool:
        return self._is_valid_url(value)


class _ConcreteCanonicalizationAutomator(CanonicalizationAutomator):
    def validate(self, value: Any) -> bool:
        return self._safe_urlparse(value) is not None

WAVE3_FILES = (
    "src/automation/field_automators/field_004_automator.py",
    "src/automators/section_d/canonical_url_automator.py",
    "src/automators/section_d/canonicalization_automator.py",
    "src/automators/section_d/robots_txt_automator.py",
    "src/leonardo/utils.py",
    "src/validation_leonardo.py",
)

MALFORMED_URLS: list[Any] = [
    "http://[::1",
    "https://[invalid]/page",
    "http://example.com:99999/page",
    "https://example.com:notaport/page",
    "https://example.com/page\x00evil",
    "https://example.com/page\r\nX-Injected: 1",
    "https://example.com/page\x7f",
    "",
    "   ",
    None,
    123,
    ["https://example.com"],
]


# ==============================================================================
# 0. AST Guard: Zero unguarded urlparse/urlsplit calls across all 6 Wave 3 files
# ==============================================================================


@pytest.mark.parametrize("rel_path", WAVE3_FILES)
def test_zero_unguarded_urlparse_or_urlsplit_in_wave3_modules(rel_path: str) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    tree = ast.parse((repo_root / rel_path).read_text(encoding="utf-8-sig"), filename=rel_path)
    unguarded: list[int] = []

    def _walk(node: ast.AST, in_try: bool) -> None:
        if isinstance(node, ast.Try):
            for child in node.body:
                _walk(child, True)
            for handler in node.handlers:
                _walk(handler, in_try)
            for child in node.orelse + node.finalbody:
                _walk(child, in_try)
            return
        if isinstance(node, ast.Call):
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
            if name in ("urlparse", "urlsplit") and not in_try:
                unguarded.append(node.lineno)
        for child in ast.iter_child_nodes(node):
            _walk(child, in_try)

    _walk(tree, False)
    assert unguarded == [], f"Unguarded urlparse/urlsplit in {rel_path} at line(s): {unguarded}"


# ==============================================================================
# 1. Field004Automator
# ==============================================================================


class TestField004AutomatorHardening:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_automate_validate_score_never_crash(self, bad_url: Any) -> None:
        auto = Field004Automator()
        assert auto.automate({"page_url": bad_url}) == ""
        ok, msg = auto.validate(bad_url)
        assert ok is False
        assert isinstance(msg, str) and msg
        assert auto.score(bad_url) == 0.0

    def test_happy_path_preserved(self) -> None:
        auto = Field004Automator()
        canon = auto.automate({"page_url": "http://www.Example.com/Blog/?utm_source=x&id=42#top"})
        assert canon == "https://example.com/blog?id=42"
        ok, msg = auto.validate(canon)
        assert ok is True and msg == ""
        assert auto.score(canon) >= 0.8


# ==============================================================================
# 2. CanonicalURLAutomator (section_d)
# ==============================================================================


class TestCanonicalURLAutomatorHardening:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_check_normalize_and_is_valid_never_crash(self, bad_url: Any) -> None:
        auto = _ConcreteCanonicalURLAutomator()
        assert auto._normalize_url(bad_url) == ""
        assert auto._is_valid_url(bad_url) is False

        html = f'<head><link rel="canonical" href="{bad_url}" /></head>' if isinstance(bad_url, str) else "<head></head>"
        with mock.patch.object(canonical_url_mod, "AutomatorResult", SimpleNamespace):
            res = auto.check(bad_url, html)
        assert res.success is False
        assert res.issues

    def test_happy_path_preserved(self) -> None:
        auto = _ConcreteCanonicalURLAutomator()
        url = "https://example.com/guide"
        with mock.patch.object(canonical_url_mod, "AutomatorResult", SimpleNamespace):
            res = auto.check(url, f'<head><link rel="canonical" href="{url}" /></head>')
        assert res.success is True
        assert res.data["is_self_referencing"] is True


# ==============================================================================
# 3. CanonicalizationAutomator (section_d)
# ==============================================================================


class TestCanonicalizationAutomatorHardening:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_analyze_validate_and_generate_handle_malformed_inputs(self, bad_url: Any) -> None:
        auto = _ConcreteCanonicalizationAutomator()
        html = (
            f'<head><link rel="canonical" href="{bad_url}" /></head>'
            if isinstance(bad_url, str) and bad_url
            else "<head></head>"
        )
        with mock.patch.object(canonicalization_mod, "AutomatorResult", SimpleNamespace):
            res = auto.analyze(html, bad_url)
        assert res.success is True
        assert res.data["is_valid"] is False

        ok, issues = auto._validate_canonical(bad_url, "https://example.com/page")
        assert ok is False
        assert issues

        with pytest.raises(ValueError):
            auto.generate(bad_url)

    def test_happy_path_preserved(self) -> None:
        auto = _ConcreteCanonicalizationAutomator()
        tag = auto.generate("https://example.com:443/docs?ref=1#frag")
        assert tag == '<link rel="canonical" href="https://example.com/docs" />'
        with mock.patch.object(canonicalization_mod, "AutomatorResult", SimpleNamespace):
            res = auto.analyze(f"<head>{tag}</head>", "https://example.com/docs")
        assert res.data["is_valid"] is True
        assert res.data["is_self_canonical"] is True


# ==============================================================================
# 4. RobotsTxtAutomator (section_d)
# ==============================================================================


class TestRobotsTxtAutomatorHardening:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS + ["ftp://example.com", "javascript:alert(1)"])
    def test_fetch_and_analyze_rejects_malformed_urls_before_network(self, bad_url: Any) -> None:
        auto = RobotsTxtAutomator()
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("network must not be called")):
            res = auto.fetch_and_analyze(bad_url)
        assert res.has_errors is True
        assert any("Invalid base URL" in err for err in res.errors)


# ==============================================================================
# 5. src/leonardo/utils.py
# ==============================================================================


class TestLeonardoUtilsHardening:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_generate_image_id_never_crashes(self, bad_url: Any) -> None:
        img_id = generate_image_id(bad_url)
        assert isinstance(img_id, str)
        assert len(img_id) == 24

    def test_happy_path_extracts_long_id(self) -> None:
        long_id = "12345678-1234-5678-90ab-cdef12345678"
        assert generate_image_id(f"https://cdn.leonardo.ai/users/abc/{long_id}.webp") == long_id


# ==============================================================================
# 6. src/validation_leonardo.py
# ==============================================================================


class TestValidationLeonardoHardening:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_sanitize_url_rejects_malformed_urls_with_validation_or_security_error(self, bad_url: Any) -> None:
        with pytest.raises((ValidationError, SecurityError)):
            InputSanitizer.sanitize_url(bad_url)

    def test_happy_path_and_ssrf_preserved(self) -> None:
        assert InputSanitizer.sanitize_url("https://example.com/path") == "https://example.com/path"
        with pytest.raises(SecurityError):
            InputSanitizer.sanitize_url("http://127.0.0.1/secret")
        with pytest.raises(SecurityError):
            InputSanitizer.sanitize_url("ftp://example.com/file")
