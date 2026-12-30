"""Structural coverage gate: 55/55 Root API route modules fuzzed across Waves 1–12 (TASK-251).

Verifies:
1. Every git-tracked ``src/api/routes/*.py`` module (excluding ``__init__.py``) is mapped
   to a dedicated fuzzing suite across ``tests/test_api_routes_fuzzing_wave2.py`` ..
   ``tests/test_api_routes_fuzzing_wave12.py`` (11 waves x 5 modules = 55/55 modules,
   zero unmapped routes, zero duplicates), plus Wave 1 core fuzzing in
   ``tests/test_api_core_routes_malformed_input_fuzz.py``.
2. Every fuzz suite file exists, parses cleanly via AST, uses ``TestClient`` with
   ``raise_server_exceptions=False``, defines runnable ``test_*`` functions/methods, and
   actually exercises every ``APIRouter(prefix=...)`` declared in each of its assigned
   route modules.

Adding any new route module under ``src/api/routes/`` without adding fuzzing coverage
will immediately fail this structural gate.

Strictly offline/local (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import ast
import subprocess
from pathlib import Path
from typing import Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
ROUTES_DIR = REPO_ROOT / "src" / "api" / "routes"
TESTS_DIR = REPO_ROOT / "tests"

WAVE1_CORE_FUZZ_FILE = "test_api_core_routes_malformed_input_fuzz.py"
WAVE1_CORE_MODULES: Tuple[str, ...] = (
    "audit",
    "decay",
    "geo_optimizer",
    "local_preload",
    "validation",
)

# Exact 11-wave partition covering all 55 git-tracked src/api/routes/*.py modules
ROUTE_FUZZ_WAVE_MAP: Dict[str, Tuple[str, ...]] = {
    "test_api_routes_fuzzing_wave2.py": (
        "analytics",
        "backlinks",
        "content_creator",
        "paa",
        "serp_preview",
    ),
    "test_api_routes_fuzzing_wave3.py": (
        "canonical",
        "hreflang",
        "indexnow",
        "redirects",
        "sitemap",
    ),
    "test_api_routes_fuzzing_wave4.py": (
        "cwv",
        "decay",
        "eeat",
        "entity_embedding",
        "geo",
    ),
    "test_api_routes_fuzzing_wave5.py": (
        "crawler_logs",
        "dom_rendering",
        "internal_links",
        "pagerank",
        "schemas_validation",
    ),
    "test_api_routes_fuzzing_wave6.py": (
        "cannibalization",
        "competitors",
        "content_gap",
        "ecommerce_seo",
        "information_gain",
    ),
    "test_api_routes_fuzzing_wave7.py": (
        "image_optimizer",
        "local_seo",
        "pseo",
        "video_seo",
        "webhooks",
    ),
    "test_api_routes_fuzzing_wave8.py": (
        "cdn",
        "edge_prerender",
        "inp_loaf",
        "mobile",
        "server_timing",
    ),
    "test_api_routes_fuzzing_wave9.py": (
        "ab_testing",
        "agents",
        "audit",
        "automation",
        "cwv_rum",
    ),
    "test_api_routes_fuzzing_wave10.py": (
        "framework",
        "geo_optimizer",
        "health",
        "jobs",
        "local_preload",
    ),
    "test_api_routes_fuzzing_wave11.py": (
        "news_seo",
        "orchestration",
        "outlines",
        "podcast_seo",
        "rep",
    ),
    "test_api_routes_fuzzing_wave12.py": (
        "serp_volatility",
        "sitemaps",
        "validation",
        "visual_search",
        "voice_search",
    ),
}


def _list_tracked_route_modules() -> List[str]:
    proc = subprocess.run(
        ["git", "ls-files", "src/api/routes/"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return sorted(
        Path(rel).stem
        for rel in proc.stdout.splitlines()
        if rel.endswith(".py") and Path(rel).name != "__init__.py" and (REPO_ROOT / rel).is_file()
    )


def _extract_router_prefixes(route_file: Path) -> List[str]:
    tree = ast.parse(route_file.read_text(encoding="utf-8-sig"), filename=str(route_file))
    prefixes: List[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        fname = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
        if fname != "APIRouter":
            continue
        for kw in node.keywords:
            if kw.arg == "prefix" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                prefixes.append(kw.value.value)
    if prefixes:
        return prefixes
    # Fallback for routers that declare full paths on @router.<method>("/api/v1/...") decorators
    decorator_paths: List[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if (
                isinstance(dec, ast.Call)
                and isinstance(dec.func, ast.Attribute)
                and dec.func.attr in ("get", "post", "put", "patch", "delete")
                and dec.args
                and isinstance(dec.args[0], ast.Constant)
                and isinstance(dec.args[0].value, str)
            ):
                decorator_paths.append(dec.args[0].value)
    return decorator_paths


def _count_test_functions(tree: ast.AST) -> int:
    count = 0
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            count += 1
    return count


class TestAll55ApiRoutesFuzzCoverageGate:
    def test_every_tracked_route_module_is_mapped_exactly_once(self) -> None:
        tracked = _list_tracked_route_modules()
        assert len(tracked) >= 55, f"Expected >= 55 tracked route modules, found {len(tracked)}"

        mapped_list = [mod for mods in ROUTE_FUZZ_WAVE_MAP.values() for mod in mods]
        duplicates = sorted({mod for mod in mapped_list if mapped_list.count(mod) > 1})
        assert not duplicates, f"Duplicate route modules in ROUTE_FUZZ_WAVE_MAP: {duplicates}"

        mapped_set = set(mapped_list)
        tracked_set = set(tracked)

        uncovered = sorted(tracked_set - mapped_set)
        stale = sorted(mapped_set - tracked_set)
        assert not uncovered, (
            f"New/uncovered route module(s) under src/api/routes/ missing fuzz coverage: {uncovered}"
        )
        assert not stale, f"Stale route module(s) in ROUTE_FUZZ_WAVE_MAP no longer in git: {stale}"

    def test_wave1_core_fuzz_suite_exists_and_covers_all_five_core_modules(self) -> None:
        wave1_path = TESTS_DIR / WAVE1_CORE_FUZZ_FILE
        assert wave1_path.is_file(), f"Missing Wave 1 fuzz suite: {wave1_path}"
        source = wave1_path.read_text(encoding="utf-8-sig")
        tree = ast.parse(source, filename=str(wave1_path))
        assert _count_test_functions(tree) >= 5
        assert "TestClient" in source
        assert "raise_server_exceptions=False" in source
        for mod in WAVE1_CORE_MODULES:
            assert mod in source, f"Wave 1 fuzz suite missing reference to {mod}"
            for prefix in _extract_router_prefixes(ROUTES_DIR / f"{mod}.py"):
                assert prefix in source, f"Wave 1 fuzz suite missing router prefix {prefix!r} for {mod}"

    def test_all_eleven_fuzz_waves_parse_use_testclient_and_exercise_every_router_prefix(self) -> None:
        missing_files: List[str] = []
        missing_prefixes: List[str] = []
        structural_errors: List[str] = []

        for wave_file, modules in ROUTE_FUZZ_WAVE_MAP.items():
            path = TESTS_DIR / wave_file
            if not path.is_file():
                missing_files.append(wave_file)
                continue

            source = path.read_text(encoding="utf-8-sig")
            tree = ast.parse(source, filename=str(path))
            test_count = _count_test_functions(tree)
            if test_count < 3:
                structural_errors.append(f"{wave_file}: only {test_count} test_* definitions")
            if "TestClient" not in source or "raise_server_exceptions=False" not in source:
                structural_errors.append(f"{wave_file}: missing TestClient(..., raise_server_exceptions=False)")

            for mod in modules:
                route_path = ROUTES_DIR / f"{mod}.py"
                assert route_path.is_file(), f"Missing route file {route_path}"
                prefixes = _extract_router_prefixes(route_path)
                assert prefixes, f"Expected APIRouter(prefix=...) in {route_path.name}"
                for prefix in prefixes:
                    if prefix not in source:
                        missing_prefixes.append(f"{wave_file} missing prefix {prefix!r} from {mod}.py")

        assert not missing_files, f"Missing fuzz suite files: {missing_files}"
        assert not structural_errors, f"Fuzz suite structural errors: {structural_errors}"
        assert not missing_prefixes, f"Fuzz suites missing route prefixes: {missing_prefixes}"
