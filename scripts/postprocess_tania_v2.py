"""
Post-process Tania v2 images:
  1. Upscale to 1080x1920 (9:16 Reels)
  2. Sharpen for mobile viewing
  3. Boost contrast + warmth slightly
  4. Save as high-quality WebP + JPG
"""

from pathlib import Path
from PIL import Image, ImageFilter, ImageEnhance
import subprocess

INPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "tania_v2"
FINAL_DIR = INPUT_DIR / "final"
FINAL_DIR.mkdir(exist_ok=True)

TARGET_W, TARGET_H = 1080, 1920


def process_image(src: Path):
    """Process one image: resize, sharpen, enhance, save."""
    img = Image.open(src).convert("RGB")

    # Resize to 1080x1920 (crop to fill if aspect differs)
    src_ratio = img.width / img.height
    tgt_ratio = TARGET_W / TARGET_H

    if src_ratio > tgt_ratio:
        # Wider than target — crop sides
        new_h = img.height
        new_w = int(new_h * tgt_ratio)
        left = (img.width - new_w) // 2
        img = img.crop((left, 0, left + new_w, new_h))
    elif src_ratio < tgt_ratio:
        # Taller than target — crop top/bottom
        new_w = img.width
        new_h = int(new_w / tgt_ratio)
        top = (img.height - new_h) // 2
        img = img.crop((0, top, new_w, top + new_h))

    img = img.resize((TARGET_W, TARGET_H), Image.LANCZOS)

    # Sharpen for mobile screens
    img = img.filter(ImageFilter.UnsharpMask(radius=1.5, percent=120, threshold=2))

    # Boost contrast slightly
    img = ImageEnhance.Contrast(img).enhance(1.08)

    # Slight warmth boost (increase color saturation)
    img = ImageEnhance.Color(img).enhance(1.05)

    # Slight brightness bump
    img = ImageEnhance.Brightness(img).enhance(1.02)

    # Save WebP (high quality for final use)
    name = src.stem
    webp_path = FINAL_DIR / f"{name}.webp"
    img.save(webp_path, "WEBP", quality=92)

    # Save JPG (for ffmpeg video pipeline)
    jpg_path = FINAL_DIR / f"{name}.jpg"
    img.save(jpg_path, "JPEG", quality=95)

    return {
        "name": name,
        "webp_kb": webp_path.stat().st_size // 1024,
        "jpg_kb": jpg_path.stat().st_size // 1024,
    }


def main():
    sources = sorted(INPUT_DIR.glob("v2-*.jpg"))
    print(f"Post-processing {len(sources)} images to {TARGET_W}×{TARGET_H}...\n")

    results = []
    for src in sources:
        r = process_image(src)
        print(f"  {r['name']}: WebP {r['webp_kb']}KB | JPG {r['jpg_kb']}KB")
        results.append(r)

    print(f"\n  {len(results)} images processed → {FINAL_DIR}")
    return results


if __name__ == "__main__":
    main()
