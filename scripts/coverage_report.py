#!/usr/bin/env python3
\"\"\"
Coverage Report Script for SEO/GEO Framework

Runs pytest with coverage reporting and enforces minimum coverage threshold.
Usage: python scripts/coverage_report.py
\"\"\"


import subprocess
import sys
import os


def main():
    \"\"\"Run coverage report with configured settings.\"\"\"
    # Change to project root
    project_root = os.path.join(os.path.dirname(__file__), '..')
    os.chdir(os.path.abspath(project_root))
    
    print(\"=\" * 60)
    print(\"SEO/GEO Framework - Coverage Report\")
    print(\"=\" * 60)
    print()
    
    # Run pytest with coverage
    cmd = [
        sys.executable, '-m', 'pytest',
        '--cov=src',
        '--cov-report=term-missing',
        '--cov-report=html',
        '--cov-report=xml',
        '--cov-fail-under=90',
        'tests/'
    ]
    
    print(f\"Running: {' '.join(cmd)}")
    print()
    
    result = subprocess.run(cmd)
    
    print()
    print(\"=\" * 60)
    if result.returncode == 0:
        print(\"? Coverage check PASSED (>= 90%)\")
    else:
        print(\"? Coverage check FAILED (< 90%)\")
    print(\"=\" * 60)
    
    sys.exit(result.returncode)


if __name__ == '__main__':
    main()
