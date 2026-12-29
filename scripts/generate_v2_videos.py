"""
Generate video clips from the best v2 stills via Leonardo image-to-video.

6 hero frames with motion prompts for cinematic movement.
Each: ~200 credits, 5s duration.
"""

import json
import time
import requests
from pathlib import Path

API_KEY = "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1"
BASE = "https://cloud.leonardo.ai/api/rest/v1"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "tania_v2"
CLIPS_DIR = OUTPUT_DIR / "video_clips"
CLIPS_DIR.mkdir(exist_ok=True)

headers = {
    "accept": "application/json",
    "content-type": "application/json",
    "authorization": f"Bearer {API_KEY}",
}

# Read manifest to get image IDs
manifest_path = OUTPUT_DIR / "v2_manifest.json"
manifest = json.loads(manifest_path.read_text())
image_map = {}
for entry in manifest:
    if "image_id" in entry:
        image_map[entry["name"]] = entry["image_id"]

# Video frames with motion descriptions
VIDEO_FRAMES = [
    {
        "name": "v2-01-hero-disco-rodeo",
        "prompt": "a woman in western fashion standing at nightclub entrance, neon lights flickering, smoke drifting, subtle confident stance movement, camera slowly pushing in",
    },
    {
        "name": "v2-04-bubble-gun-frontal",
        "prompt": "a woman pointing a chrome revolver at camera, iridescent soap bubbles erupting from the gun barrel floating upward, disco light reflections dancing across the bubbles, dramatic nightclub lighting",
    },
    {
        "name": "v2-05-bubble-shower-girls",
        "prompt": "soap bubbles raining down on a group of beautiful women at a party, everyone looking up smiling with joy, bubbles catching colorful light, warm party atmosphere",
    },
    {
        "name": "v2-08-dancefloor-girls",
        "prompt": "group of women dancing on a nightclub dance floor, natural body movement to music, disco lights and soap bubbles floating, laser beams sweeping through the air",
    },
    {
        "name": "v2-12-crowd-energy-wide",
        "prompt": "packed nightclub party with a woman on stage, crowd with hands raised, soap bubbles and confetti filling the air, lasers and disco ball light sweeping across the dance floor",
    },
    {
        "name": "v2-15-confetti-bubble-climax",
        "prompt": "explosion of gold confetti and soap bubbles in the air at a party, women celebrating with arms raised, champagne spraying, golden light, peak celebration moment",
    },
]


def find_image_id(name: str) -> str:
    """Find image ID, searching recent generations for fixed images."""
    if name in image_map:
        return image_map[name]

    print(f"  Looking up image ID for {name}...")
    resp = requests.get(
        f"{BASE}/generations/user/a3a6a514-2925-4d21-a39b-13f208aa4f12",
        headers=headers,
        params={"limit": 30, "offset": 0},
        timeout=30,
    )
    if resp.ok:
        gens = resp.json().get("generations", [])
        keywords = {
            "v2-01-hero-disco-rodeo": "rodeo futurism aesthetic",
            "v2-11-sensual-dance-motion": "elegant captivating dance floor",
            "v2-13-mirror-sensual": "ornate gold-framed mirror",
        }
        kw = keywords.get(name, "")
        for gen in gens:
            prompt = gen.get("prompt", "")
            images = gen.get("generated_images", [])
            if kw and kw in prompt and images:
                img_id = images[0].get("id", "")
                if img_id:
                    image_map[name] = img_id
                    return img_id
    return ""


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
        return {"name": name, "error": f"No gen ID. Response: {json.dumps(data)[:200]}"}

    print(f"    Gen ID: {gen_id} | Cost: {cost} credits")

    # Poll for completion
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
                return {"name": name, "error": "Complete but no video URL"}

            elif status == "FAILED":
                return {"name": name, "error": "Generation FAILED"}

            if attempt % 6 == 0:
                print(f"    ... {status} ({attempt * 5}s)")

        except Exception as e:
            print(f"    Poll error: {e}")
            time.sleep(10)

    return {"name": name, "error": "Timeout"}


def main():
    # First clip was already started — check if it's done
    first_gen_id = "3f3bf7b5-f74c-4eb4-ab67-5cbbe78f99b7"
    print("Checking first clip (already submitted)...")
    poll = requests.get(f"{BASE}/generations/{first_gen_id}", headers=headers, timeout=30)
    pdata = poll.json()
    status = pdata.get("generations_by_pk", {}).get("status", "UNKNOWN")
    print(f"  Status: {status}")

    if status == "COMPLETE":
        images = pdata["generations_by_pk"].get("generated_images", [])
        if images:
            video_url = images[0].get("motionMP4URL", "")
            if video_url:
                vid_data = requests.get(video_url, timeout=120).content
                filepath = CLIPS_DIR / "v2-01-hero-disco-rodeo.mp4"
                filepath.write_bytes(vid_data)
                print(f"  Saved: {len(vid_data) // 1024} KB")

    print("\n" + "=" * 70)
    print("  TANIA v2 — VIDEO CLIPS (remaining 5)")
    print("=" * 70)

    results = []
    total_cost = 0

    # Skip first one if already done
    frames_to_do = VIDEO_FRAMES[1:]  # Skip v2-01 which we already submitted

    for i, frame in enumerate(frames_to_do):
        name = frame["name"]
        prompt = frame["prompt"]
        print(f"\n[{i+2}/6] {name}")

        img_id = find_image_id(name)
        if not img_id:
            print(f"  SKIP: No image ID found")
            results.append({"name": name, "error": "No image ID"})
            continue

        print(f"  Image ID: {img_id}")
        result = generate_video(name, img_id, prompt)
        if "error" in result:
            print(f"  ERROR: {result['error']}")
        else:
            print(f"  OK: {result['size_kb']} KB | {result['cost']} credits")
            total_cost += result.get("cost", 0)
        results.append(result)
        time.sleep(2)

    # Save manifest
    clip_manifest = CLIPS_DIR / "v2_clips_manifest.json"
    clip_manifest.write_text(json.dumps(results, indent=2))

    successes = [r for r in results if "error" not in r]
    print(f"\n{'=' * 70}")
    print(f"  COMPLETE: {len(successes)}/5 new clips + 1 already submitted")
    print(f"  Total cost: {total_cost} credits")
    print(f"{'=' * 70}")


if __name__ == "__main__":
    main()
