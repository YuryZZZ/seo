#!/usr/bin/env python3
"""
OpenCode System Health Check
Comprehensive local-first verification of project and configuration components.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, Optional, Sequence, Tuple

# Dynamic default paths (zero hardcoded user-specific paths)
PROJECT_DIR = Path(__file__).resolve().parent
CONFIG_DIR = Path(os.environ.get("OPENCODE_CONFIG_DIR") or (Path.home() / ".config" / "opencode"))


def resolve_project_dir(override: Optional[Path | str] = None) -> Path:
    """Resolve the project root directory from CLI override, env var, or file location."""
    if override is not None:
        return Path(override).expanduser().resolve()
    env_val = os.environ.get("OPENCODE_PROJECT_DIR", "").strip()
    if env_val:
        return Path(env_val).expanduser().resolve()
    return PROJECT_DIR


def resolve_config_dir(override: Optional[Path | str] = None) -> Path:
    """Resolve the configuration directory from CLI override, env var, or user home."""
    if override is not None:
        return Path(override).expanduser().resolve()
    env_val = os.environ.get("OPENCODE_CONFIG_DIR", "").strip()
    if env_val:
        return Path(env_val).expanduser().resolve()
    return (Path.home() / ".config" / "opencode").resolve()


class SystemHealthChecker:
    def __init__(
        self,
        config_dir: Optional[Path | str] = None,
        project_dir: Optional[Path | str] = None,
    ) -> None:
        self.config_dir = resolve_config_dir(config_dir)
        self.project_dir = resolve_project_dir(project_dir)
        self.results: Dict[str, Any] = {
            "timestamp": None,
            "overall_status": "unknown",
            "project_dir": str(self.project_dir),
            "config_dir": str(self.config_dir),
            "components": {},
            "errors": [],
        }

    def check_file_exists(self, path: Path, description: str) -> Tuple[bool, str]:
        """Check if a file exists."""
        if path.exists():
            return True, f"{description}: OK"
        return False, f"{description}: MISSING"

    def check_directory_structure(self) -> Dict[str, Any]:
        """Verify critical directories exist."""
        checks = {
            "config_dir": self.config_dir,
            "project_dir": self.project_dir,
            "project_tests_dir": self.project_dir / "tests",
            "ai_dir": self.config_dir / ".ai",
            "tests_dir": self.config_dir / "tests",
            "db_dir": self.config_dir / "db",
        }

        results: Dict[str, Any] = {}
        for name, path in checks.items():
            exists = path.exists()
            results[name] = {
                "path": str(path),
                "exists": exists,
                "type": "directory" if path.is_dir() else "file" if path.is_file() else "missing",
            }

        return results

    def check_configuration_files(self) -> Dict[str, Any]:
        """Verify configuration files."""
        configs = {
            "opencode.json": self.config_dir / "opencode.json",
            "settings": self.config_dir / "settings.json",
        }

        results: Dict[str, Any] = {}
        for name, path in configs.items():
            if path.exists():
                try:
                    content = json.loads(path.read_text(encoding="utf-8"))
                    keys = list(content.keys())[:10] if isinstance(content, dict) else []
                    results[name] = {
                        "exists": True,
                        "valid_json": isinstance(content, dict),
                        "keys": keys,
                    }
                    if not isinstance(content, dict):
                        results[name]["error"] = f"Expected JSON object, got {type(content).__name__}"
                except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                    results[name] = {
                        "exists": True,
                        "valid_json": False,
                        "error": str(exc),
                    }
            else:
                results[name] = {"exists": False}

        return results

    def check_mcp_servers(self) -> Dict[str, Any]:
        """Check MCP server configuration."""
        mcp_config_path = self.config_dir / "opencode.json"

        if not mcp_config_path.exists():
            return {"error": "opencode.json not found"}

        try:
            config = json.loads(mcp_config_path.read_text(encoding="utf-8"))
            if not isinstance(config, dict):
                return {"error": f"Expected JSON object in opencode.json, got {type(config).__name__}"}

            mcp_servers = config.get("mcpServers", {})
            if not isinstance(mcp_servers, dict):
                return {"error": f"Expected mcpServers object, got {type(mcp_servers).__name__}"}

            results: Dict[str, Any] = {
                "server_count": len(mcp_servers),
                "servers": {},
            }

            for server_name, server_config in mcp_servers.items():
                cfg = server_config if isinstance(server_config, dict) else {}
                results["servers"][str(server_name)] = {
                    "command": cfg.get("command", "N/A"),
                    "has_args": "args" in cfg,
                    "has_env": "env" in cfg,
                }

            return results
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return {"error": str(exc)}

    def check_database(self) -> Dict[str, Any]:
        """Check database connectivity and schema."""
        db_path = self.config_dir / "db" / "taskbus.db"

        if not db_path.exists():
            return {"exists": False, "path": str(db_path)}

        conn: Optional[sqlite3.Connection] = None
        try:
            conn = sqlite3.connect(str(db_path))
            cursor = conn.cursor()

            cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
            tables = [row[0] for row in cursor.fetchall()]

            schema_info: Dict[str, Any] = {}
            if "task_queue" in tables:
                cursor.execute("PRAGMA table_info(task_queue)")
                columns = [row[1] for row in cursor.fetchall()]
                schema_info["task_queue_columns"] = columns

            return {
                "exists": True,
                "path": str(db_path),
                "tables": tables,
                "schema": schema_info,
            }
        except Exception as exc:
            return {
                "exists": True,
                "path": str(db_path),
                "error": str(exc),
            }
        finally:
            if conn is not None:
                conn.close()

    def check_python_environment(self) -> Dict[str, Any]:
        """Check Python environment and dependencies."""
        results: Dict[str, Any] = {
            "python_version": sys.version,
            "executable": sys.executable,
            "path": sys.path[:5],
        }

        packages = ["pytest", "asyncio", "sqlite3", "json", "pathlib"]
        package_status: Dict[str, str] = {}

        for pkg in packages:
            try:
                __import__(pkg)
                package_status[pkg] = "available"
            except ImportError:
                package_status[pkg] = "missing"

        results["packages"] = package_status
        return results

    def check_test_suite(self) -> Dict[str, Any]:
        """Check if tests can be discovered in config and project test directories."""
        config_tests_dir = self.config_dir / "tests"
        project_tests_dir = self.project_dir / "tests"

        config_test_files = sorted(f.name for f in config_tests_dir.glob("test_*.py")) if config_tests_dir.is_dir() else []
        project_test_files = sorted(f.name for f in project_tests_dir.glob("test_*.py")) if project_tests_dir.is_dir() else []

        return {
            "tests_dir_exists": config_tests_dir.is_dir(),
            "test_files_count": len(config_test_files),
            "test_files": config_test_files,
            "project_tests_dir": str(project_tests_dir),
            "project_tests_dir_exists": project_tests_dir.is_dir(),
            "project_test_files_count": len(project_test_files),
        }

    def run_all_checks(self, *, quiet: bool = False) -> Dict[str, Any]:
        """Run all system health checks."""
        self.results["timestamp"] = datetime.now(timezone.utc).isoformat()
        self.results["project_dir"] = str(self.project_dir)
        self.results["config_dir"] = str(self.config_dir)

        def _log(msg: str) -> None:
            if not quiet:
                print(msg)

        _log("Running OpenCode System Health Check...")
        _log("=" * 60)

        _log("\n1. Checking directory structure...")
        self.results["components"]["directories"] = self.check_directory_structure()

        _log("2. Checking configuration files...")
        self.results["components"]["configuration"] = self.check_configuration_files()

        _log("3. Checking MCP server configuration...")
        self.results["components"]["mcp_servers"] = self.check_mcp_servers()

        _log("4. Checking database...")
        self.results["components"]["database"] = self.check_database()

        _log("5. Checking Python environment...")
        self.results["components"]["python_environment"] = self.check_python_environment()

        _log("6. Checking test suite...")
        self.results["components"]["test_suite"] = self.check_test_suite()

        opencode_cfg = self.results["components"]["configuration"].get("opencode.json", {})
        db_info = self.results["components"]["database"]

        all_ok = all(
            [
                self.results["components"]["directories"].get("project_dir", {}).get("exists", False),
                self.results["components"]["directories"].get("config_dir", {}).get("exists", False),
                bool(opencode_cfg.get("exists", False) and opencode_cfg.get("valid_json", False)),
                bool(db_info.get("exists", False) and "error" not in db_info),
            ]
        )

        self.results["overall_status"] = "healthy" if all_ok else "degraded"

        _log("\n" + "=" * 60)
        _log(f"Overall Status: {self.results['overall_status'].upper()}")

        return self.results

    def generate_report(self, output_path: Optional[Path] = None) -> str:
        """Generate a JSON report file."""
        if output_path is None:
            output_path = self.config_dir / ".ai" / "artifacts" / "validation" / "system_health_latest.json"

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(self.results, indent=2, allow_nan=False), encoding="utf-8")
        return str(output_path)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run OpenCode system health checks with dynamic local checkout paths.",
    )
    parser.add_argument(
        "--config-dir",
        type=Path,
        default=None,
        help="Path to OpenCode config directory (default: $OPENCODE_CONFIG_DIR or ~/.config/opencode)",
    )
    parser.add_argument(
        "--project-dir",
        type=Path,
        default=None,
        help="Path to project root directory (default: $OPENCODE_PROJECT_DIR or script parent directory)",
    )
    parser.add_argument(
        "--report-path",
        type=Path,
        default=None,
        help="Optional explicit path to write JSON health report",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit strict JSON health report to stdout",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Main entry point."""
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    checker = SystemHealthChecker(
        config_dir=args.config_dir,
        project_dir=args.project_dir,
    )
    results = checker.run_all_checks(quiet=args.as_json)

    report_path: Optional[str] = None
    if args.report_path is not None:
        report_path = checker.generate_report(args.report_path)
    elif not args.as_json and checker.config_dir.exists():
        report_path = checker.generate_report()

    if args.as_json:
        print(json.dumps(results, indent=2, allow_nan=False))
    elif report_path is not None:
        print(f"\nDetailed report saved to: {report_path}")

    return 0 if results["overall_status"] == "healthy" else 1


if __name__ == "__main__":
    raise SystemExit(main())
