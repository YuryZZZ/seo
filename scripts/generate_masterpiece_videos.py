"""
Generate Motion video clips for all 6 masterpiece frames.

Frame order for the 10-second ad:
  0. Galaxy double-exposure (reference image) — THE ANCHOR (2s)
  1. Birth from stardust (2s)
  2. Revolver births bubble-galaxies (2s)
  3. Astral congregation (2s)
  4. Aurora dance (2s)
  5. Supernova finale (2s → hold last frame)

Total: 6 clips × ~2s used = ~10s final ad
We generate full 5s clips and trim to 2s in the edit.
"""

import json
import time
import requests
from pathlib import Path

API_KEY = "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1"
BASE = "https://cloud.leonardo.ai/api/rest/v1"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "tania_masterpiece"
CLIPS_DIR = OUTPUT_DIR / "video_clips"
CLIPS_DIR.mkdir(exist_ok=True)

headers = {
    "accept": "application/json",
    "content-type": "application/json",
    "authorization": f"Bearer {API_KEY}",
}

# Load manifest for image IDs
manifest = json.loads((OUTPUT_DIR / "masterpiece_manifest.json").read_text())
image_map = {e["name"]: e["image_id"] for e in manifest if "image_id" in e}

# For the galaxy reference image, we need its generation image_id
# We'll look it up from the original tania_reels manifest
orig_manifest_path = Path(__file__).resolve().parent.parent / "output" / "tania_reels" / "manifest.json"
if orig_manifest_path.exists():
    orig = json.loads(orig_manifest_path.read_text())
    for entry in orig:
        if isinstance(entry, dict) and entry.get("name") == "14-double-exposure-galaxy":
            image_map["00-galaxy-reference"] = entry.get("image_id", "")

# Video frames with cinematic motion prompts
FRAMES = [
    {
        "name": "00-galaxy-reference",
        "prompt": (
            "a woman's face with galaxy nebula double exposure effect, "
            "cowboy hat against starfield, nebula clouds slowly swirling "
            "across her skin, stars twinkling, cosmic particles drifting "
            "upward, ethereal slow movement, deep space atmosphere"
        ),
    },
    {
        "name": "mp-01-birth-from-stardust",
        "prompt": (
            "a woman materializing from golden stardust particles, "
            "cosmic particles swirling around her body, light trails "
            "forming from nothing, galaxy patterns glowing on skin, "
            "ethereal slow emergence into existence, black void, "
            "particles converging and sparkling"
        ),
    },
    {
        "name": "mp-02-revolver-births-galaxies",
        "prompt": (
            "a chrome revolver firing iridescent soap bubbles containing "
            "tiny galaxies, bubbles floating upward slowly with spiral "
            "galaxies spinning inside them, prismatic light refracting "
            "through the spheres, new bubbles emerging from the barrel, "
            "cosmic macro photography"
        ),
    },
    {
        "name": "mp-03-astral-congregation",
        "prompt": (
            "a group of beautiful women at a party with galaxy projections "
            "on their skin, golden stardust ribbons flowing between them, "
            "everyone turning toward camera, soap bubbles containing "
            "galaxies floating around them, warm golden party light"
        ),
    },
    {
        "name": "mp-04-aurora-dance",
        "prompt": (
            "a woman dancing at a party with aurora borealis light trails "
            "following her movement, disco ball scattering stars, "
            "colorful light ribbons in magenta gold and cyan streaming "
            "through the air, dreamy slow motion dance energy"
        ),
    },
    {
        "name": "mp-05-supernova-finale",
        "prompt": (
            "a woman holding two chrome revolvers pointed up, explosion "
            "of gold confetti and iridescent soap bubbles erupting in "
            "every direction, golden stardust blast wave, crowd of women "
            "celebrating, the most spectacular party moment ever, "
            "supernova energy"
        ),
    },
]


def generate_video(name: str, image_id: str, prompt: str) -> dict:
    """Generate video clip from image."""
    payload = {
        "imageId": image_id,
        "imageType": "GENERATED",
        "prompt": prompt,
    }

    resp = requests.post(
        f"{BASE}/generations-image-to-video",
        headers=headers,
        json=payload,
        timeout=30,
    )
    if resp.status_code != 200:
        return {"name": name, "error": f"API {resp.status_code}: {resp.text[:300]}"}

    data = resp.json()
    job = data.get("motionVideoGenerationJob", data.get("motionSvdGenerationJob", {}))
    gen_id = job.get("generationId", "")
    cost = job.get("apiCreditCost", 0)
    if not gen_id:
        return {"name": name, "error": f"No gen ID: {json.dumps(data)[:200]}"}

    print(f"    Gen ID: {gen_id} | Cost: {cost} credits")

    for attempt in range(120):
        time.sleep(5)
        try:
            poll = requests.get(f"{BASE}/generations/{gen_id}", headers=headers, timeout=30)
            pdata = poll.json()
            status = pdata.get("generations_by_pk", {}).get("status", "UNKNOWN")

            if status == "COMPLETE":
                images = pdata["generations_by_pk"].get("generated_images", [])
                if images:
                    video_url = images[0].get("motionMP4URL", "")
                    if video_url:
                        vid_data = requests.get(video_url, timeout=120).content
                        filepath = CLIPS_DIR / f"{name}.mp4"
                        filepath.write_bytes(vid_data)
                        return {
                            "name": name,
                            "gen_id": gen_id,
                            "cost": cost,
                            "size_kb": len(vid_data) // 1024,
                        }
                return {"name": name, "error": "No video URL"}
            elif status == "FAILED":
                return {"name": name, "error": "FAILED"}
            if attempt % 6 == 0:
                print(f"    ... {status} ({attempt * 5}s)")
        except Exception as e:
            print(f"    Poll: {e}")
            time.sleep(10)

    return {"name": name, "error": "Timeout"}


def main():
    print("=" * 70)
    print("  MASTERPIECE VIDEO CLIPS — 6 frames")
    print("=" * 70)

    # Check we have all image IDs
    for f in FRAMES:
        img_id = image_map.get(f["name"], "")
        status = "OK" if img_id else "MISSING"
        print(f"  {f['name']}: {status} ({img_id[:12]}...)" if img_id else f"  {f['name']}: {status}")

    results = []
    total_cost = 0

    for i, frame in enumerate(FRAMES):
        name = frame["name"]
        img_id = image_map.get(name, "")

        if not img_id:
            print(f"\n[{i+1}/6] {name} — SKIP (no image ID)")
            results.append({"name": name, "error": "No image ID"})
            continue

        print(f"\n[{i+1}/6] {name}")
        result = generate_video(name, img_id, frame["prompt"])
        if "error" in result:
            print(f"  ERROR: {result['error']}")
        else:
            print(f"  OK: {result['size_kb']} KB | {result['cost']} credits")
            total_cost += result.get("cost", 0)
        results.append(result)
        time.sleep(2)

    manifest_out = CLIPS_DIR / "masterpiece_clips_manifest.json"
    manifest_out.write_text(json.dumps(results, indent=2))

    successes = [r for r in results if "error" not in r]
    print(f"\n{'=' * 70}")
    print(f"  COMPLETE: {len(successes)}/{len(FRAMES)} clips | {total_cost} credits")
    print(f"{'=' * 70}")


if __name__ == "__main__":
    main()
