"""Post-process the 3 blog images through PhotoRealismProcessor."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.image_pipeline.photo_realism_processor import PhotoRealismProcessor

INPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "production_v2"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "production_final"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

BLOG_IMAGES = ["blog-site-meeting", "blog-tools-flatlay", "blog-team-portrait"]

processor = PhotoRealismProcessor()
results = []

for name in BLOG_IMAGES:
    input_path = INPUT_DIR / f"{name}.jpg"
    output_path = OUTPUT_DIR / f"{name}.webp"

    if not input_path.exists():
        print(f"SKIP: {input_path} not found")
        continue

    print(f"Processing: {name}...")
    result = processor.process(str(input_path), str(output_path))
    results.append(result)
    print(f"  -> {output_path.name} ({output_path.stat().st_size // 1024} KB)")
    print(f"     Camera: {result.get('camera', 'N/A')}, Lens: {result.get('lens', 'N/A')}")
    print(f"     GPS: {result.get('gps', 'N/A')}")
    print(f"     Date: {result.get('date_taken', 'N/A')}")

# Append to existing manifest
manifest_path = OUTPUT_DIR / "processing_manifest.json"
existing = []
if manifest_path.exists():
    existing = json.loads(manifest_path.read_text())

existing.extend(results)
manifest_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")

print(f"\nDone. Total images in manifest: {len(existing)}")
