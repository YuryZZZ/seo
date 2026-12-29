#!/usr/bin/env python
"""Security audit scanner for SEO/GEO Framework.
Scans Python files for hardcoded secrets, unsafe patterns, and config vulnerabilities."""

import os
import re
import sys
import json
import argparse
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any


class SecurityAuditor:
    """Scans Python files for security vulnerabilities."""

    PATTERNS = {
        "hardcoded_api_key": {
            "regex": r'(?:api_key|apikey|api-key|API_KEY)\s*=\s*["\'][^"\']{10,}["\']',
            "severity": "CRITICAL",
            "message": "Hardcoded API key detected",
        },
        "hardcoded_password": {
            "regex": r'(?:password|passwd|pwd|PASSWORD)\s*=\s*["\'][^"\']{4,}["\']',
            "severity": "CRITICAL",
            "message": "Hardcoded password detected",
        },
        "hardcoded_secret": {
            "regex": r'(?:secret_key|secret_token|SECRET)\s*=\s*["\'][^"\']{8,}["\']',
            "severity": "CRITICAL",
            "message": "Hardcoded secret detected",
        },
        "eval_usage": {
            "regex": r"\beval\s*\(",
            "severity": "HIGH",
            "message": "Use of eval() - potential code injection",
        },
        "exec_usage": {
            "regex": r"\bexec\s*\(",
            "severity": "HIGH",
            "message": "Use of exec() - potential code injection",
        },
        "sql_injection_risk": {
            "regex": r'f["\'].*(?:SELECT|INSERT|UPDATE|DELETE|DROP).*\{',
            "severity": "HIGH",
            "message": "Potential SQL injection via f-string",
        },
        "pickle_load": {
            "regex": r"pickle\.loads?\s*\(",
            "severity": "MEDIUM",
            "message": "Use of pickle - deserialization risk",
        },
        "subprocess_shell_true": {
            "regex": r"subprocess\..*shell\s*=\s*True",
            "severity": "MEDIUM",
            "message": "subprocess with shell=True - command injection risk",
        },
        "yaml_unsafe_load": {
            "regex": r"yaml\.load\s*\([^)]*\)(?!.*Loader)",
            "severity": "MEDIUM",
            "message": "yaml.load without safe Loader",
        },
        "debug_mode": {
            "regex": r"DEBUG\s*=\s*True",
            "severity": "LOW",
            "message": "Debug mode enabled",
        },
    }

    SKIP_DIRS = {
        ".git",
        "__pycache__",
        "venv",
        "node_modules",
        ".mcp",
        "archive",
        ".pytest_cache",
        ".ruff_cache",
        ".sessions",
        ".cache",
        ".benchmarks",
    }

    def __init__(self, root_dir: str = "."):
        self.root_dir = Path(root_dir)
        self.results: Dict[str, List[Dict]] = {}
        self.summary = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "files_scanned": 0}

    def scan_file(self, filepath: Path) -> List[Dict]:
        findings = []
        try:
            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()
        except (OSError, PermissionError):
            return findings

        for line_num, line in enumerate(lines, 1):
            for name, pattern_info in self.PATTERNS.items():
                if re.search(pattern_info["regex"], line, re.IGNORECASE):
                    findings.append(
                        {
                            "pattern": name,
                            "line": line_num,
                            "severity": pattern_info["severity"],
                            "message": pattern_info["message"],
                            "context": line.strip()[:100],
                        }
                    )
                    self.summary[pattern_info["severity"]] += 1
        return findings

    def scan_directory(self, directory: Path = None) -> Dict[str, List[Dict]]:
        target = directory or self.root_dir
        self.results = {}
        self.summary = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "files_scanned": 0}

        for root, dirs, files in os.walk(target):
            dirs[:] = [d for d in dirs if d not in self.SKIP_DIRS]
            for fname in files:
                if fname.endswith(".py"):
                    fpath = Path(root) / fname
                    findings = self.scan_file(fpath)
                    if findings:
                        self.results[str(fpath)] = findings
                    self.summary["files_scanned"] += 1

        return self.results

    def generate_report(self, min_severity: str = "LOW") -> str:
        severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
        min_level = severity_order.get(min_severity, 3)

        lines = [f"\n{'=' * 60}", "SECURITY AUDIT REPORT", f"{'=' * 60}"]
        lines.append(f"Date: {datetime.now().isoformat()}")
        lines.append(f"Root: {self.root_dir}")
        lines.append(f"Files scanned: {self.summary['files_scanned']}")
        lines.append(f"")
        lines.append(
            f"Findings: CRITICAL={self.summary['CRITICAL']}, HIGH={self.summary['HIGH']}, "
            f"MEDIUM={self.summary['MEDIUM']}, LOW={self.summary['LOW']}"
        )
        lines.append(f"")

        for filepath, findings in sorted(self.results.items()):
            for f in findings:
                if severity_order.get(f["severity"], 3) <= min_level:
                    lines.append(f"  [{f['severity']}] {filepath}:{f['line']}")
                    lines.append(f"    {f['message']}")
                    lines.append(f"    Context: {f['context']}")
                    lines.append("")

        if self.summary["CRITICAL"] > 0:
            lines.append("\n*** CRITICAL FINDINGS DETECTED ***")
        elif self.summary["HIGH"] > 0:
            lines.append("\n*** HIGH SEVERITY FINDINGS DETECTED ***")
        else:
            lines.append("\n*** No critical or high severity findings ***")

        return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Security audit for SEO/GEO Framework")
    parser.add_argument("--dir", default=".", help="Directory to scan")
    parser.add_argument("--severity", choices=["CRITICAL", "HIGH", "MEDIUM", "LOW"], default="LOW")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    args = parser.parse_args()

    auditor = SecurityAuditor(args.dir)
    auditor.scan_directory()

    if args.format == "json":
        print(json.dumps({"results": auditor.results, "summary": auditor.summary}, indent=2))
    else:
        print(auditor.generate_report(args.severity))

    sys.exit(1 if auditor.summary["CRITICAL"] > 0 else 0)


if __name__ == "__main__":
    main()
