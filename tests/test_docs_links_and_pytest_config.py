"""Offline regression tests for docs link portability and pytest config deduplication (TASK-165).

Verifies:
1. `docs/CURRENT_STATUS.md` contains zero machine-specific `file:///` links and
   uses portable relative `./tasks/...` links.
2. Contract paths referenced in `docs/CURRENT_STATUS.md` point to valid repo paths
   (`waterfall-contracts/contracts/L5.json`, never stale `waterfall-content-os/.../contracts/L5.json`).
3. `docs/tasks/TASK-146-live-bridge-verification.md` cross-links its companion doc
   `./TASK-146-cross-app-local-e2e-bridge.md`, and that target file exists.
4. `pyproject.toml` does not define a shadowed `[tool.pytest.ini_options]` table,
   `pytest.ini` remains the single authoritative pytest config, and running pytest
   emits zero `ignoring pytest config in pyproject.toml` warnings.

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import configparser
import re
import subprocess
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CURRENT_STATUS_PATH = REPO_ROOT / "docs" / "CURRENT_STATUS.md"
TASK_146_LIVE_DOC = REPO_ROOT / "docs" / "tasks" / "TASK-146-live-bridge-verification.md"
TASK_146_COMPANION_DOC = REPO_ROOT / "docs" / "tasks" / "TASK-146-cross-app-local-e2e-bridge.md"
PYPROJECT_PATH = REPO_ROOT / "pyproject.toml"
PYTEST_INI_PATH = REPO_ROOT / "pytest.ini"


def test_current_status_has_no_machine_specific_file_links() -> None:
    text = CURRENT_STATUS_PATH.read_text(encoding="utf-8")
    assert not re.search(r"\]\(\s*file:///", text, flags=re.IGNORECASE)
    assert not re.search(r"file:///[^\s`'\")>]+", text, flags=re.IGNORECASE)
    assert not re.search(r"\]\([a-zA-Z]:/", text)
    # Portable relative task links must be present
    relative_task_links = re.findall(r"\]\(\./tasks/TASK-\d+[^)]*\.md\)", text)
    assert len(relative_task_links) >= 100


def test_current_status_contract_paths_are_valid() -> None:
    text = CURRENT_STATUS_PATH.read_text(encoding="utf-8")
    stale = "waterfall-content-os/waterfall-content-os/contracts/L5.json"
    canonical = "waterfall-contracts/contracts/L5.json"

    assert stale not in text
    assert canonical in text
    assert (REPO_ROOT / canonical).is_file()

    # Ensure Wave 2-5 evidence sections remain intact
    for heading in (
        "## Wave 5 Neon-5 evidence",
        "## Wave 4 Neon-5 evidence",
        "## Wave 3 Neon-5 evidence",
        "## Wave 2 Neon-5 evidence",
    ):
        assert heading in text


def test_task_146_companion_cross_link_exists() -> None:
    assert TASK_146_LIVE_DOC.is_file()
    assert TASK_146_COMPANION_DOC.is_file()
    text = TASK_146_LIVE_DOC.read_text(encoding="utf-8")
    assert "./TASK-146-cross-app-local-e2e-bridge.md" in text


def test_pytest_config_deduplicated_and_no_shadow_warning() -> None:
    pyproject_data = tomllib.loads(PYPROJECT_PATH.read_text(encoding="utf-8"))
    tool_section = pyproject_data.get("tool") or {}
    assert "pytest" not in tool_section

    parser = configparser.ConfigParser()
    parser.read(PYTEST_INI_PATH, encoding="utf-8")
    assert parser.has_section("pytest")
    pytest_sec = parser["pytest"]
    assert pytest_sec.get("testpaths") == "tests"
    assert pytest_sec.get("asyncio_mode") == "auto"
    assert pytest_sec.get("asyncio_default_fixture_loop_scope") == "function"
    assert "unit:" in pytest_sec.get("markers", "")
    assert "-v --tb=short" in pytest_sec.get("addopts", "")

    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "tests/test_docs_links_and_pytest_config.py",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )
    combined = f"{proc.stdout}\n{proc.stderr}"
    assert proc.returncode == 0, combined
    assert "ignoring pytest config in pyproject.toml" not in combined.lower()
