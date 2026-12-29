"""
Build final Tania v2 Reels from video clips + stills.

Creates two outputs:
  1. tania_v2_video_ad.mp4 — Stitched video clips with crossfades (9:16, 1080x1920)
  2. tania_v2_slideshow.mp4 — Fast-cut slideshow from all 16 stills (9:16, 1080x1920)
"""

import subprocess
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent / "output" / "tania_v2"
CLIPS_DIR = BASE_DIR / "video_clips"
FINAL_DIR = BASE_DIR / "final"
OUT_DIR = BASE_DIR / "video"
OUT_DIR.mkdir(exist_ok=True)


def probe_duration(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True,
    )
    return float(r.stdout.strip()) if r.stdout.strip() else 5.0


def build_video_ad():
    """Stitch 6 video clips with xfade crossfades, upscale to 1080x1920."""
    print("=== BUILDING VIDEO AD ===")

    clips = sorted(CLIPS_DIR.glob("v2-*.mp4"))
    if not clips:
        print("No clips found!")
        return None

    print(f"Found {len(clips)} clips")

    # First, upscale each clip to 1080x1920
    scaled_dir = OUT_DIR / "scaled"
    scaled_dir.mkdir(exist_ok=True)

    scaled_clips = []
    for clip in clips:
        scaled = scaled_dir / clip.name
        print(f"  Upscaling {clip.name}...")
        subprocess.run([
            "ffmpeg", "-y", "-i", str(clip),
            "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,format=yuv420p",
            "-c:v", "libx264", "-preset", "slow", "-crf", "18",
            "-r", "24",
            str(scaled),
        ], capture_output=True)
        scaled_clips.append(scaled)

    # Now stitch with xfade crossfades
    # Each clip is ~5s, use 0.5s crossfade
    # With 6 clips: total ≈ 6*5 - 5*0.5 = 27.5s — too long for Reels
    # Trim each clip to ~1.5s for a 8-9s total
    CLIP_DURATION = 1.6  # seconds per clip
    XFADE_DUR = 0.3      # crossfade duration

    # Trim clips first
    trimmed_dir = OUT_DIR / "trimmed"
    trimmed_dir.mkdir(exist_ok=True)

    trimmed = []
    for sc in scaled_clips:
        tr = trimmed_dir / sc.name
        subprocess.run([
            "ffmpeg", "-y", "-i", str(sc),
            "-t", str(CLIP_DURATION),
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            str(tr),
        ], capture_output=True)
        trimmed.append(tr)

    # Build xfade filter chain
    n = len(trimmed)
    if n < 2:
        print("Need at least 2 clips")
        return None

    inputs = []
    for t in trimmed:
        inputs.extend(["-i", str(t)])

    # Complex xfade chain
    filter_parts = []
    offset = CLIP_DURATION - XFADE_DUR

    if n == 2:
        filter_parts.append(f"[0:v][1:v]xfade=transition=fade:duration={XFADE_DUR}:offset={offset}[outv]")
    else:
        # First pair
        filter_parts.append(
            f"[0:v][1:v]xfade=transition=fade:duration={XFADE_DUR}:offset={offset}[v01]"
        )
        # Middle pairs
        for i in range(2, n):
            prev = f"v{i-2:02d}{i-1:02d}" if i > 2 else "v01"
            curr_offset = offset + (i - 1) * (CLIP_DURATION - XFADE_DUR)
            if i < n - 1:
                next_label = f"v{i-1:02d}{i:02d}"
                filter_parts.append(
                    f"[{prev}][{i}:v]xfade=transition=fade:duration={XFADE_DUR}:offset={curr_offset}[{next_label}]"
                )
            else:
                filter_parts.append(
                    f"[{prev}][{i}:v]xfade=transition=fade:duration={XFADE_DUR}:offset={curr_offset}[outv]"
                )

    filter_complex = ";".join(filter_parts)

    output_path = OUT_DIR / "tania_v2_video_ad.mp4"
    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", filter_complex,
        "-map", "[outv]",
        "-c:v", "libx264", "-preset", "slow", "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(output_path),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"xfade failed, trying concat approach...")
        print(f"Error: {result.stderr[-500:]}")

        # Fallback: simple concat
        filelist = OUT_DIR / "cliplist.txt"
        lines = []
        for t in trimmed:
            lines.append(f"file '{t}'")
        filelist.write_text("\n".join(lines))

        subprocess.run([
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0", "-i", str(filelist),
            "-c:v", "libx264", "-preset", "slow", "-crf", "18",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(output_path),
        ], capture_output=True)

    if output_path.exists():
        dur = probe_duration(output_path)
        size = output_path.stat().st_size / (1024 * 1024)
        print(f"\n  VIDEO AD: {output_path.name}")
        print(f"  Duration: {dur:.1f}s | Size: {size:.1f}MB | 1080×1920")
        return str(output_path)

    return None


def build_slideshow():
    """Build fast-cut slideshow from all 16 post-processed stills."""
    print("\n=== BUILDING SLIDESHOW ===")

    # Ordered sequence for storytelling
    SEQUENCE = [
        "v2-01-hero-disco-rodeo",
        "v2-02-closeup-lips-hat",
        "v2-03-entrance-strut",
        "v2-04-bubble-gun-frontal",
        "v2-06-profile-bubble-stream",
        "v2-05-bubble-shower-girls",
        "v2-07-dual-bubble-guns",
        "v2-08-dancefloor-girls",
        "v2-09-vip-champagne-bubbles",
        "v2-10-girls-selfie-bubbles",
        "v2-11-sensual-dance-motion",
        "v2-12-crowd-energy-wide",
        "v2-13-mirror-sensual",
        "v2-14-cosmic-cowboy-galaxy",
        "v2-15-confetti-bubble-climax",
        "v2-16-dawn-walking-away",
    ]

    frame_dur = 0.5  # seconds per image
    fps = 30

    # Build concat demuxer file list
    filelist = OUT_DIR / "slideshow_list.txt"
    lines = []
    count = 0
    for name in SEQUENCE:
        jpg = FINAL_DIR / f"{name}.jpg"
        if jpg.exists():
            lines.append(f"file '{jpg}'")
            lines.append(f"duration {frame_dur}")
            count += 1
        else:
            print(f"  SKIP: {name} not found")

    # Repeat last for proper ending
    if lines:
        lines.append(lines[-2])

    filelist.write_text("\n".join(lines))
    print(f"  {count} frames × {frame_dur}s = {count * frame_dur:.1f}s")

    output_path = OUT_DIR / "tania_v2_slideshow.mp4"
    subprocess.run([
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0", "-i", str(filelist),
        "-vf", "format=yuv420p",
        "-c:v", "libx264", "-preset", "slow", "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-r", str(fps),
        str(output_path),
    ], capture_output=True)

    if output_path.exists():
        dur = probe_duration(output_path)
        size = output_path.stat().st_size / (1024 * 1024)
        print(f"\n  SLIDESHOW: {output_path.name}")
        print(f"  Duration: {dur:.1f}s | Size: {size:.1f}MB | 1080×1920")
        return str(output_path)

    return None


if __name__ == "__main__":
    print("=" * 70)
    print("  TANIA v2 — FINAL REELS BUILD")
    print("=" * 70)

    v1 = build_video_ad()
    v2 = build_slideshow()

    print(f"\n{'=' * 70}")
    print(f"  DELIVERABLES:")
    if v1:
        print(f"    Video Ad: {v1}")
    if v2:
        print(f"    Slideshow: {v2}")
    print(f"{'=' * 70}")
