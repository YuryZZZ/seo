#!/usr/bin/env python
"""Root directory cleanup for SEO/GEO Framework.
Categorizes root files into KEEP/ARCHIVE/DELETE buckets and moves obsolete files."""

import os
import shutil
import json
import argparse
import fnmatch
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / "archive" / "root_cleanup_2026"

KEEP_FILES = {
    "main.py",
    "setup.py",
    "pyproject.toml",
    "requirements.txt",
    "requirements-test.txt",
    "Dockerfile",
    "docker-compose.yml",
    "cloudbuild.yaml",
    "deploy.ps1",
    ".gitignore",
    ".env",
    ".env.example",
    ".env.template",
    ".dockerignore",
    ".coveragerc",
    "README.md",
    "PROJECT_README.md",
    "SYSTEM.md",
    "MODELS.md",
    "PROJECT_SPEC.md",
    "ARCHITECTURE_SUMMARY.md",
    "CENTRALIZED_ARCHITECTURE_SUMMARY.md",
    "PROGRESS.md",
    "ANTIGRAVITY_TASKS.md",
    "PROGRESS_SUMMARY.md",
    "package.json",
    "pytest.ini",
    "oc.py",
    "oc.bat",
    "oc.cmd",
    "CONTRIBUTING.md",
    "FINAL_TEST.md",
    "SELFTEST_COMPLETE.md",
    "USAGE_GUIDE.md",
    "SETUP_VERTEX_AI.md",
    "CLI_STARTUP_ANTI_PATTERNS.md",
    "README_chunking_pipeline.md",
    "PARL_ARCHITECTURE.md",
    "PARL_IMPLEMENTATION_GUIDE.md",
    "contracts.yaml",
    "architecture.yaml",
    "tui.json",
    "opencode.json",
    ".env.docker",
}

ARCHIVE_PATTERNS = [
    "*.backup",
    "*.old",
    "*.bak",
    "*.log",
    "oc_*.py",
    "*_fixed.py",
    "*_new.py",
    "*_final.py",
    "*_correct.py",
    "*_local.py",
    "*_centralized.py",
    "check_*.py",
    "demo_*.py",
    "diagnose_*.py",
    "repair_*.py",
    "analyze_*.py",
    "validate_*.py",
    "sync_*.py",
    "parse_*.py",
    "fetch_*.py",
    "retry_*.py",
    "error_recovery.py",
    "hide_*.py*",
    "monitor_*.py",
    "progress_*.py",
    "batch_processor.py",
    "state_manager.py",
    "event_emitter.py",
    "logutil.py",
    "file_task.py",
    "cli.py",
    "supervisor_daemon.py",
    "worker_health_monitor.py",
    "context_compactor.py",
    "parallel_mcp.py",
    "postgres_mcp.py",
    "tavily_mcp.py",
    "perplexity_mcp.py",
    "memory_mcp.py",
    "glm_search_mcp.py",
    "mcp_preflight.py",
    "win_mcp_proxy.py",
    "taskbus_worker.py",
    "taskbus_worker_llm.py",
    "progress_watchdog.py",
    "make_portable.py",
    "final_article.md",
    "seo1.txt.txt",
    "nul",
    "pipeline_output*.json",
    "pipeline_debug.log",
    "test_validation_debug.log",
]

DELETE_DIRS = {
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".cache",
    ".sessions",
    ".benchmarks",
    ".opencode_data",
    "CUsersyuryztest_opencode_project",
}


def categorize(filepath: Path) -> str:
    """Categorize a root file into KEEP, ARCHIVE, or DELETE."""
    name = filepath.name
    if filepath.is_dir():
        if name in DELETE_DIRS:
            return "DELETE"
        return "KEEP"
    if name in KEEP_FILES:
        return "KEEP"
    if any(fnmatch.fnmatch(name, p) for p in ARCHIVE_PATTERNS):
        return "ARCHIVE"
    if name in ("nul",) or name.endswith(".pyc"):
        return "DELETE"
    return "KEEP"


def main():
    parser = argparse.ArgumentParser(description="Root directory cleanup")
    parser.add_argument("--dry-run", action="store_true", default=True, help="Preview only")
    parser.add_argument("--yes", action="store_true", help="Actually move files")
    args = parser.parse_args()
    if args.yes:
        args.dry_run = False

    keep, archive, delete = [], [], []
    for item in ROOT.iterdir():
        cat = categorize(item)
        if cat == "KEEP":
            keep.append(item.name)
        elif cat == "ARCHIVE":
            archive.append(item.name)
        elif cat == "DELETE":
            delete.append(item.name)

    print(f"\nROOT DIRECTORY CLEANUP REPORT")
    print(f"{'=' * 40}")
    print(f"KEEP:    {len(keep)} files")
    print(f"ARCHIVE: {len(archive)} files")
    print(f"DELETE:  {len(delete)} items")
    print(f"\nFiles to ARCHIVE:")
    for f in sorted(archive):
        print(f"  -> {f}")
    print(f"\nItems to DELETE:")
    for f in sorted(delete):
        print(f"  X  {f}")

    if args.yes and not args.dry_run:
        ARCHIVE.mkdir(parents=True, exist_ok=True)
        moved = 0
        for fname in archive:
            if fname == "nul":
                print("Skipping reserved system file 'nul'")
                continue
            src = ROOT / fname
            if src.exists():
                try:
                    shutil.move(str(src), str(ARCHIVE / fname))
                    moved += 1
                except Exception as e:
                    print(f"Error moving {fname}: {e}")

        deleted_count = 0
        for name in delete:
            if name == "nul":
                continue
            path = ROOT / name
            if path.exists():
                try:
                    if path.is_dir():
                        shutil.rmtree(path)
                    else:
                        os.remove(path)
                    deleted_count += 1
                except Exception as e:
                    print(f"Error deleting {name}: {e}")

        manifest = {
            "timestamp": datetime.now().isoformat(),
            "archived": archive,
            "deleted": delete,
            "kept": keep,
        }
        with open(ARCHIVE / "manifest.json", "w") as f:
            json.dump(manifest, f, indent=2)

        print(f"\nMoved {moved} files to archive/")
        print(f"Deleted {deleted_count} items")
        print(f"Manifest saved to {ARCHIVE / 'manifest.json'}")
    else:
        print(f"\n(Dry run — no files moved. Use --yes to execute.)")


if __name__ == "__main__":
    main()
