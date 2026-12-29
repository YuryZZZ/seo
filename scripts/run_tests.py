#!/usr/bin/env python3
import subprocess
import sys
import argparse

parser = argparse.ArgumentParser()
parser.add_argument('--all', action='store_true')
parser.add_argument('--unit', action='store_true')
parser.add_argument('--integration', action='store_true')
parser.add_argument('--performance', action='store_true')
parser.add_argument('--api', action='store_true')
args = parser.parse_args()

cmd = [sys.executable, '-m', 'pytest', '-v', '--tb=short']

if args.all:
    pass  # Run all
elif args.unit:
    cmd.extend(['-m', 'unit'])
elif args.integration:
    cmd.extend(['-m', 'integration'])
elif args.performance:
    cmd.extend(['-m', 'performance', '--benchmark-only'])
elif args.api:
    cmd.extend(['-m', 'api'])

if not args.performance:
    cmd.extend(['--cov=src', '--cov-report=term-missing'])

result = subprocess.run(cmd)
sys.exit(result.returncode)
