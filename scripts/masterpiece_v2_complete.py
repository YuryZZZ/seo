"""
Masterpiece v2 Complete Pipeline:
  1. Generate Lucid Origin versions (Flux Dev already done)
  2. Universal upscale ALL images (2x)
  3. Generate video clips from best upscaled frames
  4. Post-process + stitch final 10s ad
"""

import json
import time
import requests
from pathlib import Path
from PIL import Image, ImageFilter, ImageEnhance

API_KEY = "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1"
BASE = "https://cloud.leonardo.ai/api/rest/v1"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "tania_masterpiece_v2"
CLIPS_DIR = OUTPUT_DIR / "video_clips"
FINAL_DIR = OUTPUT_DIR / "final"
CLIPS_DIR.mkdir(exist_ok=True)
FINAL_DIR.mkdir(exist_ok=True)

headers = {
    "accept": "application/json",
    "content-type": "application/json",
    "authorization": f"Bearer {API_KEY}",
}

TANIA_ELEMENT_ID = 194685

MEGA_NEGATIVE = (
    "deformed hands, bad hands, extra fingers, missing fingers, fused fingers, "
    "mutated hands, crooked fingers, twisted fingers, wrong number of fingers, "
    "crooked gun, bent gun, twisted gun, small gun, deformed gun, warped barrel, "
    "extra limbs, bad anatomy, deformed body, extra body parts, "
    "nude, naked, topless, exposed chest, see-through, NSFW, lingerie, "
    "text, watermark, logo, signature, blurry, low quality, pixelated, "
    "distorted, deformed, ugly, cartoon, anime, illustration, painting, "
    "3d render, CGI, plastic skin, AI artifacts, uncanny valley, "
    "oversaturated, overexposed, flat lighting, duplicate elements, "
    "brown hair, dark hair, short hair, no hat, baseball cap, "
    "old, wrinkled, aged, masculine features, disfigured"
)

TANIA_DRESSED = (
    "a breathtaking blonde woman with shoulder-length tousled wavy hair, "
    "wearing a black cowboy hat with gold chain band, bold red lips, "
    "confident magnetic expression, gold chain necklace, "
    "tanned glowing skin"
)

OUTFIT_ARRIVAL = (
    "wearing a fitted black sequined western jacket with silver concho "
    "buttons over a high-neck sparkly gold bodysuit, black leather pants "
    "with silver chain belt, pointed chrome-toe cowboy boots"
)
OUTFIT_GUN = (
    "wearing a tailored black leather blazer with silver western embroidery "
    "over a high-collar midnight blue sequined top, rhinestone denim jeans, "
    "silver bracelet and rings on her perfectly manicured hands"
)
OUTFIT_PARTY = (
    "wearing a stunning floor-length black western gown with silver "
    "fringe cascading from the shoulders, high neckline with silver "
    "concho choker, galaxy-print fabric with nebula patterns woven "
    "into the dress, chrome pointed-toe boots"
)
OUTFIT_DANCE = (
    "wearing a sparkly silver and black fringed western dress with "
    "long sleeves, the fringe swaying with her movement, silver "
    "rhinestone belt cinching at the waist, matching silver cowboy boots"
)
OUTFIT_FINALE = (
    "wearing a dramatic black velvet cape with silver star embroidery "
    "over a fitted galaxy-print jumpsuit with high neckline, "
    "silver concho belt, chrome pointed boots, silver gloves"
)

SCENES = [
    {
        "name": "mp2-01-arrival",
        "prompt": (
            f"Cinematic full-body fashion photograph of {TANIA_DRESSED}, "
            f"{OUTFIT_ARRIVAL}, "
            "striding through massive chrome saloon doors into a cosmic "
            "nightclub, she holds a LARGE gleaming chrome revolver "
            "prominently in her right hand at hip level — the revolver is "
            "oversized and catches every light source with mirror-like "
            "reflections, a few iridescent soap bubbles already floating "
            "from the gun barrel hinting at its magic power, "
            "behind her the night sky full of stars, ahead the warm glow "
            "of the party with disco ball light fragments, "
            "neon magenta and warm gold rim lighting, galaxy nebula "
            "projections on the walls, shot on 35mm f/1.4 cinematic, "
            "her right hand gripping the chrome revolver with all five "
            "fingers correctly wrapped around the handle"
        ),
    },
    {
        "name": "mp2-02-bubble-gun-closeup",
        "prompt": (
            f"Extreme close-up cinematic photograph, {TANIA_DRESSED}, "
            f"{OUTFIT_GUN}, "
            "holding a MASSIVE gleaming chrome revolver with both hands — "
            "the gun is large and prominent filling one-third of the frame, "
            "the revolver barrel is erupting with dozens of large "
            "iridescent soap bubbles, inside each soap bubble is a tiny "
            "spiral galaxy with stars and nebulae visible through the "
            "translucent surface, the chrome of the gun perfectly reflecting "
            "the rainbow prismatic light of the bubble-galaxies, "
            "her face visible behind the gun with a confident smirk, "
            "red lips, cowboy hat tilted slightly, dramatic warm golden "
            "backlight with magenta accents, shot on 85mm f/1.4, "
            "her hands have five correct fingers each gripping the gun"
        ),
    },
    {
        "name": "mp2-03-girls-enchanted",
        "prompt": (
            f"Wide cinematic party photograph, {TANIA_DRESSED}, "
            f"{OUTFIT_PARTY}, "
            "standing elevated on a small stage in the center, holding the "
            "LARGE chrome revolver pointed upward with her right arm fully "
            "extended — the oversized revolver firing hundreds of "
            "iridescent soap bubbles containing galaxies into the air, "
            "the bubbles raining down on a crowd of six beautiful young "
            "women in glamorous western party dresses — sparkly gowns, "
            "sequined tops, rhinestone cowboy hats — all looking up with "
            "huge genuine smiles, warm golden and magenta nightclub "
            "lighting, chrome western decor, galaxy projections on walls, "
            "28mm f/2.0 wide angle, every girl fully clothed, "
            "all hands in frame have correct five-finger anatomy"
        ),
    },
    {
        "name": "mp2-04-cosmic-dance",
        "prompt": (
            f"Dynamic dance floor photograph, {TANIA_DRESSED}, "
            f"{OUTFIT_DANCE}, "
            "dancing with arms raised gracefully in the center of a group "
            "of four beautiful women all in coordinated silver and black "
            "western party dresses, the chrome revolver tucked visibly "
            "in Tania's silver belt catching the light, the air filled "
            "with floating soap bubbles containing tiny galaxies, "
            "a massive disco ball above, light trails in magenta gold "
            "and cyan streaking through the bubble-filled air like "
            "aurora borealis, galaxy projections on the dance floor, "
            "24mm f/2.0 ultra-wide capturing full group energy"
        ),
    },
    {
        "name": "mp2-05-supernova-climax",
        "prompt": (
            f"Epic climax photograph, {TANIA_DRESSED}, "
            f"{OUTFIT_FINALE}, "
            "standing at the epicenter of a spectacular explosion of "
            "gold confetti and iridescent soap bubbles containing galaxies "
            "erupting outward in every direction, she holds the LARGE "
            "chrome revolver pointed straight up with her right arm "
            "extended high, blonde hair catching golden light, surrounded "
            "by eight beautiful women in glamorous western gowns all "
            "with arms raised celebrating, champagne spray mixing with "
            "stardust particles, soap bubble galaxies filling every "
            "corner, 28mm f/2.0 flash freezing the peak celebration, "
            "every person fully dressed, all hands have correct anatomy"
        ),
    },
]


def generate(scene, model_key, model_config):
    payload = {
        "prompt": scene["prompt"],
        "negative_prompt": MEGA_NEGATIVE,
        "modelId": model_config["modelId"],
        "width": 832,
        "height": 1472,
        "num_images": 1,
        "public": False,
        **model_config.get("extra", {}),
    }
    if model_config.get("use_element"):
        payload["userElements"] = [{"userLoraId": TANIA_ELEMENT_ID, "weight": 0.80}]

    name = f"{scene['name']}_{model_key}"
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
                    filepath = OUTPUT_DIR / f"{name}.jpg"
                    filepath.write_bytes(img_data)
                    return {"name": name, "gen_id": gen_id, "image_id": img_id,
                            "cost": cost, "model": model_key, "size_kb": len(img_data) // 1024}
                return {"name": name, "error": "No images"}
            elif status == "FAILED":
                return {"name": name, "error": "FAILED"}
        except Exception as e:
            time.sleep(5)

    return {"name": name, "error": "Timeout"}


def upscale_universal(image_id, name):
    """Upscale using Leonardo's Universal Upscaler (2x, creativity 3)."""
    resp = requests.post(
        f"{BASE}/variations/universal-upscaler",
        headers=headers,
        json={"generatedImageId": image_id, "creativityStrength": 3, "upscaleMultiplier": 2},
        timeout=30,
    )
    if resp.status_code != 200:
        return {"name": name, "error": f"Upscale API {resp.status_code}: {resp.text[:200]}"}

    data = resp.json()
    job_id = data.get("universalUpscaler", {}).get("id", "")
    cost = data.get("universalUpscaler", {}).get("apiCreditCost", 0)
    if not job_id:
        return {"name": name, "error": f"No job ID: {json.dumps(data)[:200]}"}

    print(f"    Upscale job: {job_id} | Cost: {cost} credits")

    # Poll for completion
    for _ in range(90):
        time.sleep(4)
        try:
            poll = requests.get(
                f"{BASE}/variations/{job_id}",
                headers=headers,
                timeout=30,
            )
            if poll.status_code == 200:
                pdata = poll.json()
                variations = pdata.get("generated_image_variation_generic", [])
                if variations:
                    for v in variations:
                        st = v.get("status", "")
                        if st == "COMPLETE":
                            url = v.get("url", "")
                            if url:
                                img_data = requests.get(url, timeout=120).content
                                up_path = OUTPUT_DIR / f"{name}_upscaled.jpg"
                                up_path.write_bytes(img_data)
                                return {"name": name, "cost": cost, "path": str(up_path),
                                        "size_kb": len(img_data) // 1024}
                        elif st == "FAILED":
                            return {"name": name, "error": "FAILED"}
        except Exception as e:
            time.sleep(5)

    return {"name": name, "error": "Timeout"}


def generate_video(name, image_id, prompt):
    """Generate Motion video from image."""
    payload = {"imageId": image_id, "imageType": "GENERATED", "prompt": prompt}
    resp = requests.post(f"{BASE}/generations-image-to-video", headers=headers,
                         json=payload, timeout=30)
    if resp.status_code != 200:
        return {"name": name, "error": f"Video API {resp.status_code}: {resp.text[:200]}"}

    data = resp.json()
    job = data.get("motionVideoGenerationJob", data.get("motionSvdGenerationJob", {}))
    gen_id = job.get("generationId", "")
    cost = job.get("apiCreditCost", 0)
    if not gen_id:
        return {"name": name, "error": "No gen ID"}

    print(f"    Video gen: {gen_id} | Cost: {cost}")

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


def postprocess(src_path, name):
    """Resize to 1080x1920, sharpen, enhance."""
    img = Image.open(src_path).convert("RGB")
    TW, TH = 1080, 1920
    src_ratio = img.width / img.height
    tgt_ratio = TW / TH
    if src_ratio > tgt_ratio:
        new_h = img.height
        new_w = int(new_h * tgt_ratio)
        left = (img.width - new_w) // 2
        img = img.crop((left, 0, left + new_w, new_h))
    elif src_ratio < tgt_ratio:
        new_w = img.width
        new_h = int(new_w / tgt_ratio)
        top = (img.height - new_h) // 2
        img = img.crop((0, top, new_w, top + new_h))
    img = img.resize((TW, TH), Image.LANCZOS)
    img = img.filter(ImageFilter.UnsharpMask(radius=1.5, percent=120, threshold=2))
    img = ImageEnhance.Contrast(img).enhance(1.06)
    img = ImageEnhance.Color(img).enhance(1.04)
    out = FINAL_DIR / f"{name}.jpg"
    img.save(out, "JPEG", quality=95)
    return str(out)


# Video motion prompts for each scene
VIDEO_PROMPTS = {
    "mp2-01-arrival": "woman walking through chrome doors into nightclub, wind blowing hair, neon lights, confident stride forward",
    "mp2-02-bubble-gun-closeup": "chrome revolver firing iridescent soap bubbles containing galaxies, bubbles floating upward, prismatic light refracting",
    "mp2-03-girls-enchanted": "soap bubbles raining down on group of beautiful women at party, everyone looking up smiling, bubbles catching colorful light",
    "mp2-04-cosmic-dance": "group of women dancing at party, disco ball light, soap bubbles floating, aurora-like light trails in the air",
    "mp2-05-supernova-climax": "explosion of gold confetti and soap bubbles, woman with chrome revolver pointed up, crowd celebrating, golden stardust blast",
}


def main():
    print("=" * 70)
    print("  MASTERPIECE v2 COMPLETE PIPELINE")
    print("=" * 70)

    all_results = []

    # Load existing Flux Dev results
    manifest_path = OUTPUT_DIR / "v2_manifest.json"
    if manifest_path.exists():
        existing = json.loads(manifest_path.read_text())
        flux_results = [e for e in existing if "image_id" in e and "flux_dev" in e.get("name", "")]
        all_results.extend(flux_results)
        print(f"\n  Loaded {len(flux_results)} existing Flux Dev images")

    # Step 1: Generate Lucid Origin versions
    print("\n=== STEP 1: Generate Lucid Origin versions ===")
    lucid_config = {
        "modelId": "7b592283-e8a7-4c5a-9ba6-d18c31f258b9",
        "use_element": False,
        "extra": {"presetStyle": "CINEMATIC"},
    }
    for i, scene in enumerate(SCENES):
        name = f"{scene['name']}_lucid_origin"
        existing_file = OUTPUT_DIR / f"{name}.jpg"
        if existing_file.exists():
            print(f"  [{i+1}/5] {name} — already exists, skip")
            continue
        print(f"\n  [{i+1}/5] {name}")
        result = generate(scene, "lucid_origin", lucid_config)
        if "error" in result:
            print(f"    ERROR: {result['error']}")
        else:
            print(f"    OK: {result['size_kb']}KB | {result['cost']} credits")
            all_results.append(result)
        time.sleep(1)

    # Save combined manifest
    manifest_path.write_text(json.dumps(all_results, indent=2))

    # Step 2: Universal upscale all successful images
    print("\n=== STEP 2: Universal Upscale (2x) ===")
    upscale_results = []
    for r in all_results:
        img_id = r.get("image_id", "")
        name = r.get("name", "")
        up_path = OUTPUT_DIR / f"{name}_upscaled.jpg"
        if up_path.exists():
            print(f"  {name} — already upscaled, skip")
            upscale_results.append({"name": name, "path": str(up_path)})
            continue
        if img_id:
            print(f"  {name}...")
            up = upscale_universal(img_id, name)
            if "error" in up:
                print(f"    ERROR: {up['error']}")
            else:
                print(f"    OK: {up['size_kb']}KB upscaled")
                upscale_results.append(up)
            time.sleep(1)

    # Step 3: Post-process to 1080x1920
    print("\n=== STEP 3: Post-process to 1080×1920 ===")
    # Use upscaled versions if available, otherwise originals
    best_frames = {}  # scene_name -> best file path
    for scene in SCENES:
        sname = scene["name"]
        # Prefer upscaled flux_dev
        candidates = [
            OUTPUT_DIR / f"{sname}_flux_dev_upscaled.jpg",
            OUTPUT_DIR / f"{sname}_lucid_origin_upscaled.jpg",
            OUTPUT_DIR / f"{sname}_flux_dev.jpg",
            OUTPUT_DIR / f"{sname}_lucid_origin.jpg",
        ]
        for c in candidates:
            if c.exists():
                best_frames[sname] = c
                break

    for sname, src in best_frames.items():
        print(f"  {sname}: {src.name}")
        postprocess(src, sname)

    # Also include the galaxy reference image
    galaxy_ref = Path(__file__).resolve().parent.parent / "output" / "tania_reels" / "14-double-exposure-galaxy.jpg"
    if galaxy_ref.exists():
        print(f"  galaxy-reference: {galaxy_ref.name}")
        postprocess(galaxy_ref, "mp2-00-galaxy-reference")

    # Step 4: Generate video clips
    print("\n=== STEP 4: Generate Video Clips ===")
    # Use original (non-upscaled) image IDs for video generation
    flux_map = {r["name"]: r["image_id"] for r in all_results
                if "image_id" in r and "flux_dev" in r.get("name", "")}

    for sname, prompt in VIDEO_PROMPTS.items():
        clip_path = CLIPS_DIR / f"{sname}.mp4"
        if clip_path.exists():
            print(f"  {sname} — already exists, skip")
            continue

        flux_name = f"{sname}_flux_dev"
        img_id = flux_map.get(flux_name, "")
        if not img_id:
            print(f"  {sname} — no image ID, skip")
            continue

        print(f"\n  {sname}")
        result = generate_video(sname, img_id, prompt)
        if "error" in result:
            print(f"    ERROR: {result['error']}")
        else:
            print(f"    OK: {result['size_kb']}KB")
        time.sleep(2)

    print(f"\n{'=' * 70}")
    print(f"  PIPELINE COMPLETE")
    print(f"  Final frames: {FINAL_DIR}")
    print(f"  Video clips: {CLIPS_DIR}")
    print(f"{'=' * 70}")


if __name__ == "__main__":
    main()
