"""
TANIA MASTERPIECE v2 — "The Cosmos Remembers Her Name"
══════════════════════════════════════════════════════

COMPLETE REDO with all fixes:
  ✓ CLOTHED in every frame — glamorous western outfits (Instagram-safe)
  ✓ Clear narrative scenario connecting every scene
  ✓ BIG prominent chrome revolvers — correct proportions
  ✓ Perfect hands — exhaustive negative prompts
  ✓ Multiple models: Flux Dev + Phoenix 1.0 + Kino XL (PhotoReal)
  ✓ Upscaling via Leonardo API
  ✓ 100x better negative prompts

SCENARIO: "The Cosmos Remembers Her Name"
  Tania arrives at a Cosmic Cowboy party in a glamorous western outfit.
  She pulls out a chrome revolver that shoots soap bubbles containing
  tiny galaxies. The bubbles enchant all the beautiful girls at the party.
  The night peaks with a cosmic celebration. Dawn — she walks away legendary.

5 SCENES × 2 seconds each = 10 second Instagram Reels ad
"""

import json
import time
import requests
from pathlib import Path

API_KEY = "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1"
BASE = "https://cloud.leonardo.ai/api/rest/v1"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "tania_masterpiece_v2"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

headers = {
    "accept": "application/json",
    "content-type": "application/json",
    "authorization": f"Bearer {API_KEY}",
}

TANIA_ELEMENT_ID = 194685

# ══════════════════════════════════════════════════════════════════════
# MEGA NEGATIVE PROMPT — eliminates all common AI artifacts
# Especially targeting: bad hands, deformed guns, nudity, text
# ══════════════════════════════════════════════════════════════════════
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

# ══════════════════════════════════════════════════════════════════════
# TANIA CHARACTER — Always clothed, always glamorous
# ══════════════════════════════════════════════════════════════════════
TANIA_DRESSED = (
    "a breathtaking blonde woman with shoulder-length tousled wavy hair, "
    "wearing a black cowboy hat with gold chain band, bold red lips, "
    "confident magnetic expression, gold chain necklace, "
    "tanned glowing skin"
)

# ══════════════════════════════════════════════════════════════════════
# OUTFIT for each scene — all Instagram-safe, fully covered
# ══════════════════════════════════════════════════════════════════════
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

# ══════════════════════════════════════════════════════════════════════
# 5 SCENES — Clear narrative, Instagram-safe, big guns, perfect hands
# ══════════════════════════════════════════════════════════════════════
SCENES = [
    # SCENE 1: THE ARRIVAL — Tania walks into the cosmic party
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
            "neon magenta and warm gold rim lighting defining her "
            "silhouette, wind blowing her blonde hair back dramatically, "
            "galaxy nebula projections on the walls and floor, "
            "shot on 35mm f/1.4 cinematic wide angle, "
            "the entrance of a cosmic legend, "
            "ultra high fashion nightlife editorial photography, "
            "her right hand gripping the chrome revolver with all five "
            "fingers correctly wrapped around the handle"
        ),
    },

    # SCENE 2: THE WEAPON — Close-up of the revolver shooting bubble-galaxies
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
            "translucent surface, the bubbles range from golf-ball to "
            "basketball-sized floating upward, the chrome of the gun "
            "perfectly reflecting the rainbow prismatic light of the "
            "bubble-galaxies, her face visible behind the gun with a "
            "confident smirk, red lips, cowboy hat tilted slightly, "
            "dramatic warm golden backlight with magenta accents, "
            "shot on 85mm f/1.4 with shallow depth of field, "
            "the bubbles in the foreground creating beautiful bokeh, "
            "her hands have five correct fingers each gripping the gun "
            "with proper natural hand position on the chrome handle"
        ),
    },

    # SCENE 3: THE ENCHANTMENT — Bubbles rain on beautiful girls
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
            "women in glamorous coordinated western party dresses — "
            "sparkly gowns, sequined tops, rhinestone cowboy hats — "
            "all the women looking up with huge genuine smiles and "
            "outstretched arms as the magical galaxy-bubbles cascade "
            "down like cosmic snow, the bubbles catching disco ball light "
            "creating rainbow prismatic reflections everywhere, "
            "warm golden and magenta nightclub lighting, chrome western "
            "decor, galaxy projections on the walls, "
            "28mm f/2.0 wide angle capturing the full magical scene, "
            "every girl fully clothed in beautiful western party attire, "
            "authentic joy, the most enchanting party moment ever, "
            "all hands in frame have correct five-finger anatomy"
        ),
    },

    # SCENE 4: THE DANCE — Group celebration with aurora energy
    {
        "name": "mp2-04-cosmic-dance",
        "prompt": (
            f"Dynamic dance floor photograph, {TANIA_DRESSED}, "
            f"{OUTFIT_DANCE}, "
            "dancing with arms raised gracefully in the center of a group "
            "of four beautiful women all in coordinated silver and black "
            "western party dresses, everyone moving to the music with "
            "natural fluid dance movement, the chrome revolver tucked "
            "visibly in Tania's silver belt catching the light, "
            "the air filled with floating soap bubbles containing tiny "
            "galaxies leftover from her earlier shots, the bubbles "
            "catching disco ball light and scattering prismatic rainbow "
            "fragments across everyone, "
            "a massive disco ball above reflecting galaxy patterns onto "
            "every surface, light trails in magenta gold and cyan "
            "streaking through the bubble-filled air like aurora borealis, "
            "galaxy nebula projections on the dance floor beneath them, "
            "24mm f/2.0 ultra-wide capturing the full group energy, "
            "every woman fully dressed in elegant western party attire, "
            "the peak of a cosmic dance party"
        ),
    },

    # SCENE 5: THE SUPERNOVA — Climactic cosmic celebration
    {
        "name": "mp2-05-supernova-climax",
        "prompt": (
            f"Epic climax photograph, {TANIA_DRESSED}, "
            f"{OUTFIT_FINALE}, "
            "standing at the epicenter of a spectacular explosion of "
            "gold confetti and iridescent soap bubbles containing galaxies "
            "erupting outward in every direction, she holds the LARGE "
            "chrome revolver pointed straight up with her right arm "
            "extended high — having just fired the ultimate cosmic shot, "
            "her head tilted back in ecstasy of the moment, blonde hair "
            "catching golden light, surrounded by eight beautiful women "
            "in glamorous western gowns all with arms raised celebrating, "
            "champagne spray catching the light mixing with stardust "
            "particles, the soap bubble galaxies filling every corner, "
            "confetti and bubbles and gold stardust creating the most "
            "spectacular party moment imaginable, disco ball overhead, "
            "28mm f/2.0 flash freezing the peak celebration, "
            "every person fully dressed in stunning western party attire, "
            "all hands visible have correct five-finger anatomy, "
            "the supernova moment of the greatest cosmic party"
        ),
    },
]

# ══════════════════════════════════════════════════════════════════════
# MODELS TO USE
# ══════════════════════════════════════════════════════════════════════
MODELS = {
    "flux_dev": {
        "modelId": "b2614463-296c-462a-9586-aafdb8f00e36",
        "use_element": True,
        "extra": {},
    },
    "lucid_origin": {
        "modelId": "7b592283-e8a7-4c5a-9ba6-d18c31f258b9",  # Lucid Origin — newest HD model
        "use_element": False,
        "extra": {
            "presetStyle": "CINEMATIC",
        },
    },
}


def generate(scene: dict, model_key: str) -> dict:
    """Generate one image with a specific model."""
    model = MODELS[model_key]
    payload = {
        "prompt": scene["prompt"],
        "negative_prompt": MEGA_NEGATIVE,
        "modelId": model["modelId"],
        "width": 832,
        "height": 1472,
        "num_images": 1,
        "public": False,
        **model["extra"],
    }

    if model["use_element"]:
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
                    return {
                        "name": name,
                        "gen_id": gen_id,
                        "image_id": img_id,
                        "cost": cost,
                        "model": model_key,
                        "size_kb": len(img_data) // 1024,
                    }
                return {"name": name, "error": "No images"}
            elif status == "FAILED":
                return {"name": name, "error": "FAILED"}
        except Exception as e:
            print(f"    Poll: {e}")
            time.sleep(5)

    return {"name": name, "error": "Timeout"}


def upscale_image(image_id: str) -> dict:
    """Upscale an image via Leonardo's upscaler."""
    resp = requests.post(
        f"{BASE}/variations/upscale",
        headers=headers,
        json={"id": image_id},
        timeout=30,
    )
    if resp.status_code != 200:
        return {"error": f"Upscale API {resp.status_code}: {resp.text[:200]}"}

    data = resp.json()
    variation_id = data.get("sdUpscaleJob", {}).get("id", "")
    if not variation_id:
        # Try alternative response structure
        variation_id = data.get("sdUpscaleJob", {}).get("generationId", "")

    if not variation_id:
        return {"error": f"No upscale job ID: {json.dumps(data)[:200]}"}

    # Poll for upscale completion
    for _ in range(60):
        time.sleep(3)
        try:
            poll = requests.get(
                f"{BASE}/variations/{variation_id}",
                headers=headers,
                timeout=30,
            )
            if poll.status_code == 200:
                pdata = poll.json()
                variations = pdata.get("generated_image_variation_generic", [])
                if variations:
                    for v in variations:
                        status = v.get("status", "")
                        if status == "COMPLETE":
                            return {"url": v.get("url", ""), "id": v.get("id", "")}
                        elif status == "FAILED":
                            return {"error": "Upscale FAILED"}
        except Exception as e:
            print(f"    Upscale poll: {e}")
            time.sleep(5)

    return {"error": "Upscale timeout"}


def main():
    print("=" * 70)
    print("  TANIA MASTERPIECE v2 — The Cosmos Remembers Her Name")
    print("  5 Scenes × 2 Models (Flux Dev + Phoenix) = 10 generations")
    print("  Instagram-safe | Big guns | Perfect hands | Mega negatives")
    print("=" * 70)

    all_results = []
    total_cost = 0

    for i, scene in enumerate(SCENES):
        for model_key in ["flux_dev", "lucid_origin"]:
            name = f"{scene['name']}_{model_key}"
            print(f"\n[{i+1}/5] {scene['name']} ({model_key})")
            result = generate(scene, model_key)
            if "error" in result:
                print(f"  ERROR: {result['error']}")
            else:
                print(f"  OK: {result['size_kb']}KB | {result['cost']} credits | {result.get('image_id','')[:12]}")
                total_cost += result.get("cost", 0)
            all_results.append(result)
            time.sleep(1)

    manifest = OUTPUT_DIR / "v2_manifest.json"
    manifest.write_text(json.dumps(all_results, indent=2))

    successes = [r for r in all_results if "error" not in r]
    print(f"\n{'=' * 70}")
    print(f"  GENERATED: {len(successes)}/10 images | {total_cost} credits")
    print(f"  Output: {OUTPUT_DIR}")
    print(f"{'=' * 70}")

    # Now upscale the best from each scene
    print("\n  UPSCALING best images...")
    for r in successes:
        img_id = r.get("image_id", "")
        if img_id:
            print(f"  Upscaling {r['name']}...")
            up = upscale_image(img_id)
            if "url" in up:
                img_data = requests.get(up["url"], timeout=60).content
                up_path = OUTPUT_DIR / f"{r['name']}_upscaled.jpg"
                up_path.write_bytes(img_data)
                print(f"    OK: {len(img_data) // 1024}KB upscaled")
                r["upscaled_path"] = str(up_path)
            else:
                print(f"    {up.get('error', 'Unknown error')}")

    # Save updated manifest with upscale info
    manifest.write_text(json.dumps(all_results, indent=2))

    return all_results


if __name__ == "__main__":
    main()
