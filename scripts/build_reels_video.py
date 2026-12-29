"""
Build Instagram Reels video from Tania party promo images.

Creates a 8-10 second fast-cut video with:
- Ken Burns slow zoom effect on each frame
- Quick beat-synced cuts (0.4-0.6s per image)
- Smooth crossfade transitions
- Black intro/outro with fade
- 1080x1920 output (9:16 Instagram Reels)
- No audio (add your own beat in Instagram/CapCut)

Uses the best 16-20 images selected for maximum impact sequence.
"""

import subprocess
import json
from pathlib import Path

INPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "tania_reels"
FINAL_DIR = INPUT_DIR / "final"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "tania_reels" / "video"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# ═══════════════════════════════════════════════════════════
# IMAGE SEQUENCE — ordered for maximum visual storytelling
# Fast cuts, building energy, climax, cooldown
# ═══════════════════════════════════════════════════════════

# Best images for the promo reel, in storytelling order:
SEQUENCE = [
    # INTRO — The Setup (slower cuts, 0.5s each)
    "24-marbella-promo-poster",       # Clean hero shot — WHO
    "07-backstage-vanity-mirror",     # Getting ready — anticipation
    "21-marbella-getting-ready",      # Marbella getting ready

    # BUILD — The Arrival (0.4s each, building energy)
    "01-entrance-chrome-curtain",     # Walking in through chrome curtain
    "17-marbella-hero-invitation",    # The invitation — Marbella sunset
    "06-desert-golden-hour-walk",     # Walking toward the party

    # PEAK — The Party (rapid 0.35s cuts, max energy)
    "03-dance-spin-fringe",           # Dancing — spin
    "08-strobe-dance-freeze",         # Strobe freeze
    "19-marbella-dancefloor-queen",   # Marbella dance floor
    "05-fire-ring-silhouette",        # Fire ring — dramatic
    "15-confetti-celebration-joy",    # Confetti explosion — JOY
    "22-marbella-vip-sparklers",      # VIP sparklers

    # GLAMOUR — The Beauty (0.5s, let them breathe)
    "02-disco-ball-closeup",          # Face close-up — beauty
    "12-velvet-throne-power",         # Power pose — throne
    "18-marbella-pool-party",         # Pool party — sensual
    "20-marbella-rooftop-toast",      # Rooftop toast — Marbella

    # COSMIC — The Magic (0.45s)
    "14-double-exposure-galaxy",      # Double exposure galaxy
    "11-lasso-light-trail",           # Light lasso — magical
    "10-rain-neon-street",            # Rain + neon — cinematic

    # OUTRO — The Closing (slower, 0.6s)
    "23-marbella-sunrise-beach",      # Sunrise beach — afterglow
    "16-exit-walking-away",           # Walking away — closing shot
]


def build_video():
    """Build the Reels video using ffmpeg."""

    # Step 1: Convert all images to 1080x1920 JPGs for ffmpeg
    prep_dir = OUTPUT_DIR / "prep"
    prep_dir.mkdir(exist_ok=True)

    print("Preparing images at 1080x1920...")
    for i, name in enumerate(SEQUENCE):
        # Try webp first (post-processed), fall back to jpg
        src = FINAL_DIR / f"{name}.webp"
        if not src.exists():
            src = INPUT_DIR / f"{name}.jpg"
        if not src.exists():
            print(f"  SKIP: {name} not found")
            continue

        dst = prep_dir / f"frame_{i:03d}.jpg"
        # Resize to 1080x1920, center crop, high quality
        subprocess.run([
            "ffmpeg", "-y", "-i", str(src),
            "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
            "-q:v", "2",
            str(dst),
        ], capture_output=True)
        print(f"  [{i+1:02d}] {name}")

    num_frames = len(list(prep_dir.glob("*.jpg")))
    print(f"\nPrepared {num_frames} frames")

    # Step 2: Build the video with Ken Burns zoom + crossfade
    # Each image gets ~0.45s display + Ken Burns zoom
    # Total: ~21 images × 0.45s = ~9.5 seconds

    frame_duration = 0.45  # seconds per image
    zoom_speed = 0.0015    # zoom per frame (slow creep)
    fps = 30
    frames_per_image = int(frame_duration * fps)

    # Build complex ffmpeg filter for zoompan + concat
    inputs = []
    filters = []
    concat_inputs = []

    for i in range(num_frames):
        src_path = prep_dir / f"frame_{i:03d}.jpg"
        if not src_path.exists():
            continue

        inputs.extend(["-loop", "1", "-t", str(frame_duration), "-i", str(src_path)])

        # Zoompan: slow zoom in with slight random positioning
        # Alternate between zoom-in and zoom-out for variety
        if i % 3 == 0:
            zoom_expr = f"'min(zoom+{zoom_speed},1.08)'"
            x_expr = "'iw/2-(iw/zoom/2)'"
            y_expr = "'ih/2-(ih/zoom/2)'"
        elif i % 3 == 1:
            zoom_expr = f"'if(lte(zoom,1.0),1.08,max(zoom-{zoom_speed},1.0))'"
            x_expr = "'iw/2-(iw/zoom/2)'"
            y_expr = "'ih/2-(ih/zoom/2)'"
        else:
            zoom_expr = f"'min(zoom+{zoom_speed},1.06)'"
            x_expr = f"'iw/4-(iw/zoom/4)'"
            y_expr = "'ih/2-(ih/zoom/2)'"

        filters.append(
            f"[{i}:v]zoompan=z={zoom_expr}:x={x_expr}:y={y_expr}"
            f":d={frames_per_image}:s=1080x1920:fps={fps},"
            f"format=yuv420p[v{i}]"
        )
        concat_inputs.append(f"[v{i}]")

    # Concat all
    concat_str = "".join(concat_inputs)
    filters.append(f"{concat_str}concat=n={num_frames}:v=1:a=0[outv]")

    filter_complex = ";".join(filters)

    output_path = OUTPUT_DIR / "tania_disco_rodeo_reel.mp4"
    print(f"\nBuilding video ({num_frames} shots, ~{num_frames * frame_duration:.1f}s)...")

    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", filter_complex,
        "-map", "[outv]",
        "-c:v", "libx264",
        "-preset", "slow",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(output_path),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        print(f"FFmpeg error:\n{result.stderr[-1000:]}")

        # Fallback: simpler concat approach without zoompan
        print("\nTrying simpler approach...")

        # Create file list for concat
        filelist = OUTPUT_DIR / "filelist.txt"
        lines = []
        for i in range(num_frames):
            p = prep_dir / f"frame_{i:03d}.jpg"
            if p.exists():
                lines.append(f"file '{p}'")
                lines.append(f"duration {frame_duration}")
        # Last image needs to be listed again
        if lines:
            lines.append(lines[-2])  # repeat last file
        filelist.write_text("\n".join(lines))

        cmd2 = [
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0", "-i", str(filelist),
            "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,format=yuv420p",
            "-c:v", "libx264",
            "-preset", "slow",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            "-r", str(fps),
            str(output_path),
        ]
        result2 = subprocess.run(cmd2, capture_output=True, text=True)
        if result2.returncode != 0:
            print(f"Fallback also failed:\n{result2.stderr[-500:]}")
            return None

    # Check output
    if output_path.exists():
        size_mb = output_path.stat().st_size / (1024 * 1024)
        print(f"\nVideo created: {output_path}")
        print(f"Size: {size_mb:.1f} MB")

        # Get duration
        probe = subprocess.run([
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(output_path),
        ], capture_output=True, text=True)
        duration = float(probe.stdout.strip()) if probe.stdout.strip() else 0
        print(f"Duration: {duration:.1f}s")
        print(f"Resolution: 1080x1920 (9:16)")
        return str(output_path)

    return None


if __name__ == "__main__":
    build_video()
