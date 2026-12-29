import os
from pathlib import Path

def run_checks():
    print("Checking SEO/GEO Framework integrity...")
    paths = ["src/orchestrator.py", "src/backlink_analyzer.py", "src/serp_analyzer.py"]
    for p in paths:
        exists = Path(p).exists()
        print(f"{p}: {'FOUND' if exists else 'MISSING'}")

if __name__ == '__main__':
    run_checks()
