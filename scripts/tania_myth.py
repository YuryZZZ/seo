"""
══════════════════════════════════════════════════════════════════════
  TANIA — THE COSMIC RODEO QUEEN OF THE NIGHT
  A 10-Second Myth in 5 Acts
══════════════════════════════════════════════════════════════════════

This is not a slideshow. This is a myth.
She is not posing → she is commanding the party.
The gun is not a prop → it is a ritual object.
The bubbles are not decoration → they are energy, joy, attraction.
The girls are not extras → they are followers drawn to her gravity.

VISUAL TRINITY (every frame MUST contain):
  1. TANIA (center power)
  2. BUBBLES (motion + magic)
  3. GIRLS (reaction + party)

NARRATIVE ARC (emotional progression):
  0.0–2.0s  GODDESS EMERGES     — mystery, hypnotic reveal
  2.0–4.0s  POWER ASSERTION      — authority, the weapon rises
  4.0–6.0s  ICONIC MOMENT        — the money shot, bubble explosion
  6.0–8.0s  THE WORLD REACTS     — party energy, girls enchanted
  8.0–10.0s QUEEN CLAIMS SPACE   — orbit, final authority

IDENTITY ANCHOR: 14-double-exposure-galaxy.jpg
"""

import json
import time
import requests
from pathlib import Path

API_KEY = "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1"
BASE = "https://cloud.leonardo.ai/api/rest/v1"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "tania_myth"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
CLIPS_DIR = OUTPUT_DIR / "video_clips"
CLIPS_DIR.mkdir(exist_ok=True)

headers = {
    "accept": "application/json",
    "content-type": "application/json",
    "authorization": f"Bearer {API_KEY}",
}

TANIA_ELEMENT_ID = 194685

# ══════════════════════════════════════════════════════════════════════
# MASTER IDENTITY — fused into every frame
# This is not a description — this is an incantation
# ══════════════════════════════════════════════════════════════════════
TANIA_IDENTITY = (
    "ultra cinematic disco rodeo cosmic cowboy queen, "
    "blonde european woman, sharp jawline, glossy red lips, blue eyes, "
    "black cowboy hat with gold chain, "
    "confident sensual elegance"
)

# ══════════════════════════════════════════════════════════════════════
# ULTRA NEGATIVE — the real weapon
# ══════════════════════════════════════════════════════════════════════
ULTRA_NEGATIVE = (
    "worst quality, low quality, blurry, pixelated, jpeg artifacts, "
    "deformed face, asymmetrical face, bad eyes, cross eyes, bad lips, "
    "plastic skin, wax skin, bad anatomy, twisted body, broken posture, "
    "bad hands, extra fingers, missing fingers, fused fingers, "
    "twisted hands, broken wrists, extra limbs, duplicate arms, "
    "distorted gun, bent gun, melted gun, small gun, toy weapon, "
    "nudity, nipples, explicit, nsfw, "
    "cartoon, anime, illustration, 3d render, cgi look, "
    "watermark, text, logo, signature, "
    "messy background, blurred faces in crowd"
)

# ══════════════════════════════════════════════════════════════════════
# 5 KEY FRAMES — each one a chapter of the myth
# VISUAL TRINITY enforced: Tania + Bubbles + Girls in EVERY frame
# ══════════════════════════════════════════════════════════════════════

KEY_FRAMES = [
    # ═══ ACT 1: GODDESS EMERGES (0.0–2.0s) ═══
    # Mystery. Hypnotic. The cosmos becomes a woman.
    {
        "name": "myth-01-goddess-emerges",
        "prompt": (
            f"double exposure cosmic portrait, {TANIA_IDENTITY}, "
            "her face emerging from swirling galaxy nebula, "
            "black cowboy hat silhouette against starfield, "
            "glowing purple and gold nebula visible inside her skin, "
            "slow cinematic reveal from darkness, "
            "large iridescent soap bubbles drifting through foreground "
            "catching starlight and creating rainbow prismatic bokeh, "
            "behind her in soft focus three beautiful women in sparkly "
            "dresses dancing in warm golden party light, "
            "shallow depth of field isolating her cosmic face, "
            "mysterious hypnotic high fashion editorial, "
            "warm skin tones, neon magenta rim light on hat brim, "
            "ARRI Alexa 65 85mm lens, cinematic color grading, "
            "ultra realistic, clean composition"
        ),
        "video_prompt": (
            "cosmic double exposure face slowly emerging from darkness, "
            "nebula clouds swirling gently across skin, soap bubbles "
            "drifting slowly through foreground, subtle micro head "
            "movement, party lights twinkling in background, "
            "hypnotic mysterious slow reveal"
        ),
    },

    # ═══ ACT 2: POWER ASSERTION (2.0–4.0s) ═══
    # Camera pulls back. Full body. She raises the weapon.
    {
        "name": "myth-02-power-assertion",
        "prompt": (
            f"full body cinematic photograph, {TANIA_IDENTITY}, "
            "wearing luxurious fitted black dress with silver western "
            "embroidery and silver fringe at shoulders, "
            "strong powerful feminine stance, weight on one hip, "
            "her right arm slowly rising holding an oversized perfectly "
            "straight chrome revolver — the weapon is large prominent "
            "and perfectly rendered with correct proportions, "
            "her right hand gripping the chrome handle with correct "
            "five-finger anatomy, no distortion no bending, "
            "several large iridescent soap bubbles floating around her "
            "body at different heights catching the neon light, "
            "behind her six beautiful women in coordinated sparkly "
            "western party dresses dancing in soft golden bokeh, "
            "neon magenta rim light defining her silhouette, "
            "cosmic nebula projections on the nightclub walls, "
            "cinematic lighting, warm skin tones, "
            "ARRI Alexa 65 50mm lens, instagram safe elegant sensuality"
        ),
        "video_prompt": (
            "woman slowly raising chrome revolver upward, arm rising "
            "with authority, hair subtle movement, soap bubbles floating "
            "gently around her, party girls dancing in soft background, "
            "neon lights shifting, confident powerful slow motion"
        ),
    },

    # ═══ ACT 3: ICONIC MOMENT / THE MONEY SHOT (4.0–6.0s) ═══
    # She fires. Not bullets. Cosmic bubble galaxies explode outward.
    {
        "name": "myth-03-money-shot",
        "prompt": (
            f"ultra cinematic action photograph, {TANIA_IDENTITY}, "
            "wearing fitted black sequined dress with silver western "
            "concho belt, the oversized perfectly straight chrome revolver "
            "pointed upward at 45 degrees firing a spectacular explosion "
            "of hundreds of glowing iridescent soap bubbles instead of "
            "bullets, each bubble reflecting galaxies and disco lights "
            "with ultra detailed refraction and prismatic rainbows, "
            "the bubbles expanding outward in a massive burst filling "
            "the entire upper frame, golden particles and light bloom "
            "mixing with the bubbles, "
            "her expression fierce and commanding, red lips, "
            "correct hand anatomy gripping weapon, no bending, "
            "five beautiful women behind her reacting to the explosion "
            "with outstretched arms and joyful faces, "
            "dramatic cinematic slow motion lighting, warm golden key "
            "light with magenta and cyan accents, disco ball overhead "
            "scattering light fragments through the bubble cloud, "
            "ARRI Alexa 65 35mm lens, shallow depth of field, "
            "the most spectacular moment ever captured"
        ),
        "video_prompt": (
            "revolver firing glowing soap bubbles in slow motion burst, "
            "hundreds of bubbles expanding outward from gun barrel, "
            "light blooming through iridescent spheres, particles and "
            "sparkles erupting, girls behind reacting with joy, "
            "dramatic slow motion explosion of beauty"
        ),
    },

    # ═══ ACT 4: THE WORLD REACTS (6.0–8.0s) ═══
    # Wider shot. The party is alive. Girls laughing, touching bubbles.
    {
        "name": "myth-04-world-reacts",
        "prompt": (
            f"wide cinematic party photograph, {TANIA_IDENTITY}, "
            "wearing the fitted black dress standing center-frame but "
            "now the camera is wider showing the full party around her, "
            "the chrome revolver held loosely at her side, "
            "seven beautiful women in glamorous sparkly western party "
            "dresses dancing laughing smiling around her, some reaching "
            "up to touch the floating soap bubbles, one girl catching "
            "a large bubble on her fingertip, another laughing with "
            "champagne glass raised, "
            "dozens of iridescent soap bubbles of all sizes floating "
            "throughout the entire scene like magical snow, "
            "each bubble catching warm golden and magenta disco light, "
            "luxury nightclub atmosphere, marbella beach club energy, "
            "warm soft glow lighting, cinematic depth, disco ball "
            "scattering light across everyone, every girl beautiful "
            "and fully dressed in elegant western party attire, "
            "ARRI Alexa 65 28mm wide angle, vibrant joyful energy, "
            "the party that everyone dreams of attending"
        ),
        "video_prompt": (
            "luxury nightclub party with beautiful women dancing and "
            "laughing, interacting with floating soap bubbles, hair "
            "movement, natural dance motion, champagne sparkle, "
            "disco lights sweeping, warm joyful energy, bubbles "
            "drifting through the crowd"
        ),
    },

    # ═══ ACT 5: QUEEN CLAIMS SPACE (8.0–10.0s) ═══
    # Back to Tania. Slow orbit. She owns the frame. Final authority.
    {
        "name": "myth-05-queen-claims-space",
        "prompt": (
            f"cinematic orbit portrait, {TANIA_IDENTITY}, "
            "wearing fitted black dress with silver western embroidery, "
            "standing powerful and still while the world moves around "
            "her, confident direct gaze at camera, slight knowing smirk, "
            "the oversized chrome revolver held loosely pointing down "
            "at her side with perfect hand anatomy, "
            "neon magenta rim light on the left side of her face, "
            "warm golden key light from the right, "
            "large iridescent soap bubbles floating slowly around her "
            "like orbiting planets, each one reflecting the party, "
            "four beautiful women visible behind her in the warm "
            "golden bokeh dancing with bubbles in their hair, "
            "cosmic nebula background glowing purple and gold, "
            "sparkles and particles in the air like stardust, "
            "clean powerful composition, she is the center of gravity, "
            "ARRI Alexa 65 85mm lens, shallow depth of field, "
            "the final frame that burns into your memory, "
            "strong presence, luxury authority, cosmic queen"
        ),
        "video_prompt": (
            "slow cinematic orbit around powerful woman standing still, "
            "slight camera movement to the right, soap bubbles floating "
            "slowly around her like planets, party lights shifting in "
            "background, subtle eye movement, confident direct gaze, "
            "neon light playing across her face, cosmic authority"
        ),
    },
]


def generate_keyframe(frame: dict) -> dict:
    """Generate one key frame via Flux Dev + Tania element."""
    payload = {
        "prompt": frame["prompt"],
        "negative_prompt": ULTRA_NEGATIVE,
        "modelId": "b2614463-296c-462a-9586-aafdb8f00e36",  # Flux Dev
        "width": 832,
        "height": 1472,
        "num_images": 1,
        "public": False,
        "userElements": [
            {"userLoraId": TANIA_ELEMENT_ID, "weight": 0.85}
        ],
    }

    name = frame["name"]
    resp = requests.post(f"{BASE}/generations", headers=headers, json=payload, timeout=30)
    if resp.status_code != 200:
        return {"name": name, "error": f"API {resp.status_code}: {resp.text[:300]}"}

    data = resp.json()
    gen_id = data.get("sdGenerationJob", {}).get("generationId", "")
    cost = data.get("sdGenerationJob", {}).get("apiCreditCost", 0)
    if not gen_id:
        return {"name": name, "error": "No generation ID"}

    for _ in range(90):
        time.sleep(3)
        try:
            poll = requests.get(f"{BASE}/generations/{gen_id}", headers=headers, timeout=30)
            pdata = poll.json()
            status = pdata.get("generations_by_pk", {}).get("status", "UNKNOWN")
            if status == "COMPLETE":
                images = pdata["generations_by_pk"].get("generated_images", [])
                if images:
                    img_url = images[0]["url"]
                    img_id = images[0].get("id", "")
                    img_data = requests.get(img_url, timeout=60).content
                    filepath = OUTPUT_DIR / f"{name}.jpg"
                    filepath.write_bytes(img_data)
                    return {
                        "name": name, "gen_id": gen_id, "image_id": img_id,
                        "cost": cost, "size_kb": len(img_data) // 1024,
                    }
                return {"name": name, "error": "No images"}
            elif status == "FAILED":
                return {"name": name, "error": "FAILED"}
        except Exception as e:
            time.sleep(5)
    return {"name": name, "error": "Timeout"}


def upscale_universal(image_id: str, name: str) -> dict:
    """Universal upscale 2x with creativity 3."""
    resp = requests.post(
        f"{BASE}/variations/universal-upscaler",
        headers=headers,
        json={"generatedImageId": image_id, "creativityStrength": 3, "upscaleMultiplier": 2},
        timeout=30,
    )
    if resp.status_code != 200:
        return {"error": f"Upscale API {resp.status_code}: {resp.text[:200]}"}

    data = resp.json()
    job_id = data.get("universalUpscaler", {}).get("id", "")
    cost = data.get("universalUpscaler", {}).get("apiCreditCost", 0)
    if not job_id:
        return {"error": f"No job ID: {json.dumps(data)[:200]}"}

    print(f"    Upscale: {job_id} | {cost} credits")

    for _ in range(90):
        time.sleep(4)
        try:
            poll = requests.get(f"{BASE}/variations/{job_id}", headers=headers, timeout=30)
            if poll.status_code == 200:
                pdata = poll.json()
                variations = pdata.get("generated_image_variation_generic", [])
                for v in variations:
                    if v.get("status") == "COMPLETE":
                        url = v.get("url", "")
                        if url:
                            img_data = requests.get(url, timeout=120).content
                            up_path = OUTPUT_DIR / f"{name}_upscaled.jpg"
                            up_path.write_bytes(img_data)
                            return {"name": name, "cost": cost, "path": str(up_path),
                                    "size_kb": len(img_data) // 1024}
                    elif v.get("status") == "FAILED":
                        return {"error": "FAILED"}
        except Exception as e:
            time.sleep(5)
    return {"error": "Timeout"}


def generate_video(name: str, image_id: str, motion_prompt: str) -> dict:
    """Generate Motion video from key frame with scene-specific motion."""
    payload = {
        "imageId": image_id,
        "imageType": "GENERATED",
        "prompt": motion_prompt,
    }

    resp = requests.post(
        f"{BASE}/generations-image-to-video",
        headers=headers, json=payload, timeout=30,
    )
    if resp.status_code != 200:
        return {"name": name, "error": f"Video API {resp.status_code}: {resp.text[:200]}"}

    data = resp.json()
    job = data.get("motionVideoGenerationJob", data.get("motionSvdGenerationJob", {}))
    gen_id = job.get("generationId", "")
    cost = job.get("apiCreditCost", 0)
    if not gen_id:
        return {"name": name, "error": "No gen ID"}

    print(f"    Video: {gen_id} | {cost} credits")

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
                        return {"name": name, "cost": cost, "size_kb": len(vid_data) // 1024}
                return {"name": name, "error": "No video URL"}
            elif status == "FAILED":
                return {"name": name, "error": "FAILED"}
            if attempt % 6 == 0:
                print(f"    ... {status} ({attempt * 5}s)")
        except Exception as e:
            time.sleep(10)
    return {"name": name, "error": "Timeout"}


def main():
    print("═" * 70)
    print("  TANIA — THE COSMIC RODEO QUEEN OF THE NIGHT")
    print("  A 10-Second Myth in 5 Acts")
    print("═" * 70)

    # ═══ PHASE 1: Generate 5 Key Frames ═══
    print("\n▶ PHASE 1: KEY FRAME GENERATION")
    print("  Visual Trinity enforced: Tania + Bubbles + Girls")

    results = []
    total_cost = 0

    for i, frame in enumerate(KEY_FRAMES):
        act_names = ["GODDESS EMERGES", "POWER ASSERTION", "MONEY SHOT",
                      "WORLD REACTS", "QUEEN CLAIMS SPACE"]
        print(f"\n  [{i+1}/5] ACT {i+1}: {act_names[i]}")
        print(f"  → {frame['name']}")

        result = generate_keyframe(frame)
        if "error" in result:
            print(f"  ✗ ERROR: {result['error']}")
        else:
            print(f"  ✓ {result['size_kb']}KB | {result['cost']} credits")
            total_cost += result.get("cost", 0)
        results.append(result)
        time.sleep(1)

    manifest = OUTPUT_DIR / "myth_manifest.json"
    manifest.write_text(json.dumps(results, indent=2))

    successes = [r for r in results if "error" not in r]
    print(f"\n  Key frames: {len(successes)}/5 | {total_cost} credits")

    # ═══ PHASE 2: Universal Upscale ═══
    print("\n▶ PHASE 2: UNIVERSAL UPSCALE (2x)")

    for r in successes:
        name = r["name"]
        img_id = r["image_id"]
        up_path = OUTPUT_DIR / f"{name}_upscaled.jpg"
        if up_path.exists():
            print(f"  {name} — already upscaled")
            continue
        print(f"  {name}...")
        up = upscale_universal(img_id, name)
        if "error" in up:
            print(f"  ✗ {up['error']}")
        else:
            print(f"  ✓ {up['size_kb']}KB upscaled | {up['cost']} credits")
            total_cost += up.get("cost", 0)
        time.sleep(1)

    # ═══ PHASE 3: Image-to-Video PER FRAME ═══
    print("\n▶ PHASE 3: VIDEO GENERATION (per frame)")

    for i, frame in enumerate(KEY_FRAMES):
        name = frame["name"]
        clip_path = CLIPS_DIR / f"{name}.mp4"
        if clip_path.exists():
            print(f"  {name} — already generated")
            continue

        # Find image_id
        img_id = None
        for r in successes:
            if r["name"] == name:
                img_id = r["image_id"]
                break

        if not img_id:
            print(f"  {name} — SKIP (no image)")
            continue

        act_names = ["GODDESS EMERGES", "POWER ASSERTION", "MONEY SHOT",
                      "WORLD REACTS", "QUEEN CLAIMS SPACE"]
        print(f"\n  [{i+1}/5] {act_names[i]}: {name}")
        result = generate_video(name, img_id, frame["video_prompt"])
        if "error" in result:
            print(f"  ✗ {result['error']}")
        else:
            print(f"  ✓ {result['size_kb']}KB | {result['cost']} credits")
            total_cost += result.get("cost", 0)
        time.sleep(2)

    print(f"\n{'═' * 70}")
    print(f"  MYTH COMPLETE — Total: {total_cost} credits")
    print(f"  Key frames: {OUTPUT_DIR}")
    print(f"  Video clips: {CLIPS_DIR}")
    print(f"{'═' * 70}")


if __name__ == "__main__":
    main()
