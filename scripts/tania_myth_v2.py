"""
══════════════════════════════════════════════════════════════════════
  TANIA — THE COSMIC RODEO QUEEN OF THE NIGHT (v2)
  10x MORE EXTRAVAGANT. INSANELY DISCO. UNREALISTICALLY COOL.
══════════════════════════════════════════════════════════════════════

FIXES from v1:
  ✗ Girls wore boring black dresses → NOW: glitter rhinestone cowboy
    disco outfits, metallic fringe, holographic cowboy hats, sparkle
  ✗ Gun was tiny/crooked → NOW: HUGE chrome revolver, very explicit
    geometry instructions, no compromises
  ✗ Party was flat → NOW: disco balls, lasers, confetti, sparklers,
    glitter cannons, champagne towers, neon everything
  ✗ Not extravagant enough → NOW: Beyoncé Renaissance tour level
    insanity, every surface covered in glitter and light

APPROACH:
  1. Generate all 5 scenes with Flux Dev + Tania element (face lock)
  2. Universal Upscale all 5 (2x)
  3. Generate video per frame with scene-specific motion
  4. Stitch emotional 10s progression
"""

import json
import time
import requests
from pathlib import Path

API_KEY = "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1"
BASE = "https://cloud.leonardo.ai/api/rest/v1"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "tania_myth_v2"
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
# TANIA — COSMIC RODEO QUEEN IDENTITY (every frame)
# ══════════════════════════════════════════════════════════════════════
TANIA = (
    "ultra cinematic disco rodeo cosmic cowboy queen, "
    "blonde european woman, sharp jawline, glossy red lips, blue eyes, "
    "black cowboy hat with gold chain"
)

# ══════════════════════════════════════════════════════════════════════
# THE PARTY GIRLS — young, sexy, disco rodeo themed (NOT boring)
# ══════════════════════════════════════════════════════════════════════
GIRLS_OUTFIT = (
    "beautiful young women wearing extravagant disco rodeo party outfits "
    "— metallic silver and gold rhinestone-covered mini dresses, "
    "holographic cowboy hats with glitter, fringe leather skirts with "
    "crystal studs, sparkly sequin crop tops, metallic cowboy boots, "
    "body glitter on skin, rhinestone chokers, western belt buckles, "
    "every girl dripping in glitter and sparkle"
)

# ══════════════════════════════════════════════════════════════════════
# THE VENUE — insanely extravagant disco rodeo nightclub
# ══════════════════════════════════════════════════════════════════════
VENUE = (
    "massive disco ball overhead scattering thousands of light diamonds, "
    "magenta and cyan laser beams cutting through the air, "
    "gold confetti and glitter raining down constantly, "
    "champagne towers with sparklers, neon western signs glowing, "
    "holographic projections, chrome western decor everywhere"
)

# ══════════════════════════════════════════════════════════════════════
# THE GUN — forced geometry, no compromise
# ══════════════════════════════════════════════════════════════════════
GUN = (
    "holding a HUGE oversized perfectly straight chrome revolver, "
    "the weapon is large prominent and perfectly rendered, "
    "correct hand anatomy gripping the chrome handle with all five "
    "fingers in natural position, no bending no distortion no warping, "
    "the gun catches every light source with mirror reflections"
)

# ══════════════════════════════════════════════════════════════════════
# ULTRA NEGATIVE — final form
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
    "messy background, blurred faces in crowd, "
    "boring outfits, plain black dresses, men in scene"
)

# ══════════════════════════════════════════════════════════════════════
# 5 KEY FRAMES — emotional progression with INSANE disco rodeo energy
# ══════════════════════════════════════════════════════════════════════

KEY_FRAMES = [
    # ═══ 0.0–2.0s — GODDESS EMERGES ═══
    {
        "name": "myth2-01-goddess-emerges",
        "prompt": (
            f"double exposure cosmic portrait, {TANIA}, "
            "her face emerging from swirling galaxy nebula, "
            "glowing purple and gold nebula inside her skin, "
            "slow cinematic reveal from darkness, "
            "dozens of large iridescent soap bubbles floating in the "
            "foreground catching starlight creating rainbow prismatic "
            "bokeh spheres, inside each bubble tiny disco lights reflect, "
            "behind her in soft warm bokeh three {girls} dancing with "
            f"sparklers and champagne, {GIRLS_OUTFIT}, "
            "glitter falling through the air like golden snow, "
            "mysterious hypnotic high fashion editorial, "
            "warm skin tones, neon magenta rim light on hat brim, "
            "ARRI Alexa 65 85mm lens, ultra realistic, "
            f"{VENUE}"
        ),
        "video_prompt": (
            "cosmic double exposure face slowly appearing from darkness, "
            "nebula swirling across skin, soap bubbles drifting slowly "
            "through foreground, glitter particles falling, "
            "party lights twinkling behind, hypnotic slow reveal"
        ),
    },

    # ═══ 2.0–4.0s — POWER ASSERTION ═══
    {
        "name": "myth2-02-power-assertion",
        "prompt": (
            f"full body cinematic photograph, {TANIA}, "
            "wearing extravagant fitted black dress covered in thousands "
            "of tiny rhinestones that catch every light source, silver "
            "western fringe cascading from shoulders, massive silver "
            "concho belt with turquoise stones, chrome pointed cowboy boots, "
            "body glitter on her collarbones and shoulders, "
            f"{GUN}, "
            "her right arm rising slowly lifting the weapon upward, "
            "strong powerful feminine stance, she commands the room, "
            "soap bubbles of all sizes floating around her body catching "
            "the disco ball light in prismatic rainbows, "
            f"behind her five {GIRLS_OUTFIT}, "
            "all the girls watching Tania with awe as she raises the gun, "
            f"{VENUE}, "
            "ARRI Alexa 65 50mm lens, cinematic lighting, "
            "warm skin tones, neon magenta rim light, "
            "the most powerful woman in any room she enters"
        ),
        "video_prompt": (
            "woman slowly raising huge chrome revolver upward with "
            "authority, arm rising powerfully, rhinestone dress "
            "catching shifting light, soap bubbles floating around her, "
            "glitter falling, girls watching in awe behind, "
            "disco ball light rotating"
        ),
    },

    # ═══ 4.0–6.0s — THE MONEY SHOT ═══
    {
        "name": "myth2-03-money-shot",
        "prompt": (
            f"ultra cinematic action photograph, {TANIA}, "
            "wearing the rhinestone-covered black dress with silver "
            "fringe and massive concho belt, "
            f"{GUN} pointed upward at 45 degrees, "
            "the chrome revolver FIRING a spectacular explosion of "
            "hundreds of glowing iridescent soap bubbles instead of "
            "bullets, each bubble reflecting galaxies and disco lights "
            "with ultra detailed refraction and prismatic rainbows, "
            "the bubbles expanding outward in a massive burst filling "
            "the entire upper frame, golden particles and sparkle "
            "dust mixing with the bubbles creating a supernova of light, "
            "gold confetti and glitter exploding simultaneously, "
            "her expression fierce and commanding, red lips, "
            f"five gorgeous girls in {GIRLS_OUTFIT} behind her reacting "
            "with outstretched arms screaming with excitement, "
            f"{VENUE}, "
            "dramatic slow motion lighting, ARRI Alexa 65 35mm lens, "
            "the most spectacular moment in nightclub history"
        ),
        "video_prompt": (
            "chrome revolver firing explosion of glowing soap bubbles "
            "in slow motion, hundreds of bubbles expanding outward, "
            "golden particles and glitter erupting, confetti burst, "
            "girls behind reacting with excitement, disco lights "
            "flashing, slow motion spectacle"
        ),
    },

    # ═══ 6.0–8.0s — THE WORLD REACTS ═══
    {
        "name": "myth2-04-world-reacts",
        "prompt": (
            f"wide cinematic party photograph, {TANIA}, "
            "wearing the rhinestone dress standing center but camera is "
            "wider showing the insane party around her, "
            "the chrome revolver held loosely at her side, "
            f"eight gorgeous {GIRLS_OUTFIT}, "
            "the girls dancing laughing screaming with joy, some reaching "
            "up to touch the hundreds of floating soap bubbles, one girl "
            "catching a huge glowing bubble on her fingertip, another "
            "spraying champagne in the air, two girls dancing together "
            "covered in body glitter, everyone in holographic cowboy hats, "
            "the entire venue is ALIVE — disco ball scattering thousands "
            "of light points, gold confetti and glitter covering everyone, "
            "champagne towers with sparklers blazing, laser beams in "
            "magenta and cyan cutting through bubble-filled air, "
            "this is the most extravagant party on Earth, marbella beach "
            "club energy times one thousand, every girl is gorgeous "
            "and covered in glitter and disco light, "
            "ARRI Alexa 65 28mm wide, warm golden lighting, "
            "pure euphoric insane beautiful energy"
        ),
        "video_prompt": (
            "insane nightclub party, beautiful girls in glitter cowboy "
            "outfits dancing and laughing, interacting with floating "
            "soap bubbles, confetti and glitter falling, champagne "
            "spray, disco ball spinning, laser lights sweeping, "
            "pure euphoric dance energy"
        ),
    },

    # ═══ 8.0–10.0s — QUEEN CLAIMS SPACE ═══
    {
        "name": "myth2-05-queen-claims-space",
        "prompt": (
            f"cinematic orbit portrait, {TANIA}, "
            "wearing the rhinestone-covered black dress, silver fringe, "
            "massive concho belt, body glitter on shoulders, "
            "standing powerful and still while the insane party moves "
            "around her, confident direct gaze at camera, slight "
            "knowing smirk on her glossy red lips, "
            f"{GUN} held at her side pointed down, "
            "large iridescent soap bubbles floating slowly around her "
            "like orbiting planets, each one reflecting the disco chaos, "
            f"four gorgeous {GIRLS_OUTFIT} visible behind her dancing "
            "in the warm golden sparkle-filled bokeh, "
            "glitter and confetti suspended in the air around her, "
            f"{VENUE}, "
            "neon magenta rim light left, warm golden key light right, "
            "cosmic nebula background glowing through the venue lights, "
            "she is the absolute center of gravity of this universe, "
            "ARRI Alexa 65 85mm lens, shallow depth of field, "
            "the final frame that burns into your memory forever"
        ),
        "video_prompt": (
            "slow cinematic orbit around powerful woman standing still, "
            "slight camera movement right, soap bubbles floating like "
            "planets around her, glitter and confetti falling in slow "
            "motion, disco lights shifting, party girls dancing in "
            "warm bokeh behind, subtle confident eye movement, "
            "cosmic queen authority"
        ),
    },
]


def generate_keyframe(frame):
    payload = {
        "prompt": frame["prompt"],
        "negative_prompt": ULTRA_NEGATIVE,
        "modelId": "b2614463-296c-462a-9586-aafdb8f00e36",
        "width": 832,
        "height": 1472,
        "num_images": 1,
        "public": False,
        "userElements": [{"userLoraId": TANIA_ELEMENT_ID, "weight": 0.85}],
    }
    name = frame["name"]
    resp = requests.post(f"{BASE}/generations", headers=headers, json=payload, timeout=30)
    if resp.status_code != 200:
        return {"name": name, "error": f"API {resp.status_code}: {resp.text[:300]}"}
    data = resp.json()
    gen_id = data.get("sdGenerationJob", {}).get("generationId", "")
    cost = data.get("sdGenerationJob", {}).get("apiCreditCost", 0)
    if not gen_id:
        return {"name": name, "error": "No gen ID"}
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
                    (OUTPUT_DIR / f"{name}.jpg").write_bytes(img_data)
                    return {"name": name, "gen_id": gen_id, "image_id": img_id,
                            "cost": cost, "size_kb": len(img_data) // 1024}
                return {"name": name, "error": "No images"}
            elif status == "FAILED":
                return {"name": name, "error": "FAILED"}
        except:
            time.sleep(5)
    return {"name": name, "error": "Timeout"}


def upscale(image_id, name):
    resp = requests.post(f"{BASE}/variations/universal-upscaler", headers=headers,
                         json={"generatedImageId": image_id, "creativityStrength": 3,
                               "upscaleMultiplier": 2}, timeout=30)
    if resp.status_code != 200:
        return {"error": f"API {resp.status_code}"}
    job_id = resp.json().get("universalUpscaler", {}).get("id", "")
    cost = resp.json().get("universalUpscaler", {}).get("apiCreditCost", 0)
    if not job_id:
        return {"error": "No job ID"}
    print(f"    Upscale: {job_id} | {cost}cr")
    for _ in range(90):
        time.sleep(4)
        try:
            poll = requests.get(f"{BASE}/variations/{job_id}", headers=headers, timeout=30)
            if poll.ok:
                for v in poll.json().get("generated_image_variation_generic", []):
                    if v.get("status") == "COMPLETE" and v.get("url"):
                        img_data = requests.get(v["url"], timeout=120).content
                        (OUTPUT_DIR / f"{name}_up.jpg").write_bytes(img_data)
                        return {"cost": cost, "size_kb": len(img_data) // 1024}
                    elif v.get("status") == "FAILED":
                        return {"error": "FAILED"}
        except:
            time.sleep(5)
    return {"error": "Timeout"}


def gen_video(name, image_id, motion_prompt):
    resp = requests.post(f"{BASE}/generations-image-to-video", headers=headers,
                         json={"imageId": image_id, "imageType": "GENERATED",
                               "prompt": motion_prompt}, timeout=30)
    if resp.status_code != 200:
        return {"name": name, "error": f"API {resp.status_code}: {resp.text[:200]}"}
    job = resp.json().get("motionVideoGenerationJob", resp.json().get("motionSvdGenerationJob", {}))
    gen_id = job.get("generationId", "")
    cost = job.get("apiCreditCost", 0)
    if not gen_id:
        return {"name": name, "error": "No gen ID"}
    print(f"    Video: {gen_id} | {cost}cr")
    for attempt in range(120):
        time.sleep(5)
        try:
            poll = requests.get(f"{BASE}/generations/{gen_id}", headers=headers, timeout=30)
            pdata = poll.json()
            st = pdata.get("generations_by_pk", {}).get("status", "UNKNOWN")
            if st == "COMPLETE":
                imgs = pdata["generations_by_pk"].get("generated_images", [])
                if imgs and imgs[0].get("motionMP4URL"):
                    vid = requests.get(imgs[0]["motionMP4URL"], timeout=120).content
                    (CLIPS_DIR / f"{name}.mp4").write_bytes(vid)
                    return {"name": name, "cost": cost, "size_kb": len(vid) // 1024}
                return {"name": name, "error": "No video URL"}
            elif st == "FAILED":
                return {"name": name, "error": "FAILED"}
            if attempt % 6 == 0:
                print(f"    ... {st} ({attempt*5}s)")
        except:
            time.sleep(10)
    return {"name": name, "error": "Timeout"}


def main():
    ACTS = ["GODDESS EMERGES", "POWER ASSERTION", "MONEY SHOT",
            "WORLD REACTS", "QUEEN CLAIMS SPACE"]

    print("═" * 70)
    print("  TANIA — THE COSMIC RODEO QUEEN OF THE NIGHT (v2)")
    print("  10x MORE EXTRAVAGANT | DISCO RODEO INSANITY")
    print("═" * 70)

    # ═══ PHASE 1: KEY FRAMES ═══
    print("\n▶ PHASE 1: KEY FRAMES (Flux Dev + Tania element)")
    results = []
    for i, f in enumerate(KEY_FRAMES):
        print(f"\n  [{i+1}/5] ACT {i+1}: {ACTS[i]} → {f['name']}")
        r = generate_keyframe(f)
        if "error" in r:
            print(f"  ✗ {r['error']}")
        else:
            print(f"  ✓ {r['size_kb']}KB | {r['cost']}cr")
        results.append(r)
        time.sleep(1)

    (OUTPUT_DIR / "manifest.json").write_text(json.dumps(results, indent=2))
    ok = [r for r in results if "error" not in r]
    print(f"\n  Frames: {len(ok)}/5")

    # ═══ PHASE 2: UPSCALE ═══
    print("\n▶ PHASE 2: UNIVERSAL UPSCALE (2x)")
    for r in ok:
        print(f"  {r['name']}...")
        u = upscale(r["image_id"], r["name"])
        if "error" in u:
            print(f"  ✗ {u['error']}")
        else:
            print(f"  ✓ {u['size_kb']}KB | {u['cost']}cr")
        time.sleep(1)

    # ═══ PHASE 3: VIDEO PER FRAME ═══
    print("\n▶ PHASE 3: VIDEO (per frame)")
    for i, f in enumerate(KEY_FRAMES):
        img_id = None
        for r in ok:
            if r["name"] == f["name"]:
                img_id = r["image_id"]
                break
        if not img_id:
            print(f"  {f['name']} — SKIP")
            continue
        print(f"\n  [{i+1}/5] {ACTS[i]}: {f['name']}")
        v = gen_video(f["name"], img_id, f["video_prompt"])
        if "error" in v:
            print(f"  ✗ {v['error']}")
        else:
            print(f"  ✓ {v['size_kb']}KB | {v['cost']}cr")
        time.sleep(2)

    print(f"\n{'═' * 70}")
    print(f"  MYTH v2 COMPLETE")
    print(f"  Frames: {OUTPUT_DIR}")
    print(f"  Clips: {CLIPS_DIR}")
    print(f"{'═' * 70}")


if __name__ == "__main__":
    main()
