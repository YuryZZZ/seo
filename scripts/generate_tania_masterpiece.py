"""
TANIA MASTERPIECE — 10-Second Cosmic Cowboy Ad
═══════════════════════════════════════════════

CONCEPT: "The Cosmos Remembers Her Name"

The galaxy double-exposure image IS Tania — her skin is made of nebulae,
her breath creates constellations, her revolver shoots universes.
This ad tells a 10-second story of a woman who IS the cosmos,
walking through a party that exists between stars.

5 SCENES × 2 seconds each = 10 second ad
Each scene is a VISUAL POEM — surreal, inventive, never-seen-before.

VISUAL LANGUAGE:
  - Double exposure: human skin × cosmic nebulae
  - Soap bubbles = tiny universes/planets
  - Chrome western = futuristic alien artifact
  - The party exists in a space between dimensions
  - Every frame should look like a page from a fashion editorial
    shot inside a nebula

NARRATIVE ARC:
  1. THE BIRTH — Tania materializes from stardust (opening hook)
  2. THE WEAPON — Her chrome revolver births soap-bubble galaxies
  3. THE CONGREGATION — Beautiful astral girls drawn to her gravity
  4. THE DANCE — Bodies moving like aurora borealis
  5. THE SUPERNOVA — Everything explodes in cosmic confetti + bubbles

ANCHOR IMAGE: 14-double-exposure-galaxy.jpg — used as Scene 0 (opener)
"""

import json
import time
import requests
from pathlib import Path

API_KEY = "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1"
BASE = "https://cloud.leonardo.ai/api/rest/v1"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "tania_masterpiece"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

headers = {
    "accept": "application/json",
    "content-type": "application/json",
    "authorization": f"Bearer {API_KEY}",
}

TANIA_ELEMENT_ID = 194685

# ══════════════════════════════════════════════════════════════════════
# TANIA — COSMIC FORM
# Based on the galaxy double-exposure reference: her skin IS the cosmos
# ══════════════════════════════════════════════════════════════════════
TANIA_COSMIC = (
    "a breathtaking blonde woman with shoulder-length tousled wavy hair "
    "shimmering with stardust, wearing a black cowboy hat with gold chain "
    "band, bold red lips like a dying star, gold chain necklace catching "
    "cosmic light, her skin painted with galaxy projections showing "
    "swirling nebulae in purple magenta and gold, double exposure effect "
    "merging her face with the Milky Way"
)

# ══════════════════════════════════════════════════════════════════════
# 5 SCENES — Each one a visual invention
# ══════════════════════════════════════════════════════════════════════

SCENES = [
    # ═══ SCENE 1: THE BIRTH — Tania materializes from stardust ═══
    {
        "name": "mp-01-birth-from-stardust",
        "prompt": (
            f"Surreal cinematic photograph of {TANIA_COSMIC}, "
            "her body materializing from a cloud of golden stardust and "
            "cosmic particles against pure black void, her lower body "
            "dissolving into a river of stars and glowing particles that "
            "trail downward like a comet tail, her upper body solid and "
            "luminous, eyes glowing faintly with warm amber light, "
            "thousands of tiny golden particles swirling around her like "
            "fireflies in slow motion, her cowboy hat perfectly defined "
            "against the star field, one hand reaching forward toward "
            "camera with fingers trailing ribbons of light, "
            "the exact moment a goddess takes physical form, "
            "black background with no environment — just her and the cosmos, "
            "fine art conceptual fashion photography, "
            "shot on medium format Hasselblad, f/2.0, "
            "otherworldly ethereal luminous transcendent"
        ),
    },

    # ═══ SCENE 2: THE WEAPON — Revolver births bubble-galaxies ═══
    {
        "name": "mp-02-revolver-births-galaxies",
        "prompt": (
            f"Extreme close-up photograph of a gleaming chrome revolver "
            "held by a woman's hand with galaxy-painted skin showing "
            "nebula patterns, the gun barrel erupting with a stream of "
            "giant iridescent soap bubbles, but INSIDE each soap bubble "
            "is a tiny perfect galaxy — spiral arms, stars, and nebulae "
            "visible within each translucent sphere, the bubbles ranging "
            "from marble-sized to basketball-sized, each one a miniature "
            "universe floating upward, the chrome of the gun reflecting "
            "the rainbow light of the bubble-galaxies, "
            "warm golden and magenta ambient light from the bubbles "
            "themselves illuminating the scene, "
            "against a dark void with distant stars, "
            "the tip of a black cowboy hat visible at the top of frame, "
            "macro photography meets astrophotography meets fashion, "
            "100mm f/2.8 macro with incredible detail on the bubbles, "
            "the most beautiful weapon ever imagined"
        ),
    },

    # ═══ SCENE 3: THE CONGREGATION — Astral girls drawn to her ═══
    {
        "name": "mp-03-astral-congregation",
        "prompt": (
            f"Ethereal wide photograph of {TANIA_COSMIC} standing at "
            "the center of a circle of five beautiful women, but all "
            "the women are connected to Tania by flowing ribbons of "
            "golden stardust and iridescent light that stream from her "
            "body to theirs like energy tendrils, the other women in "
            "glamorous disco rodeo outfits — sequined mini dresses, "
            "metallic cowboy hats, chrome accessories — all looking "
            "toward Tania with awe and joy, their skin also partially "
            "showing galaxy projections but fainter than Tania's, "
            "dozens of soap bubbles containing tiny galaxies floating "
            "around the group like orbiting planets, "
            "they stand on what appears to be a mirror floor reflecting "
            "the cosmos beneath their feet — standing on the universe, "
            "dramatic warm golden rim lighting on every figure, "
            "35mm f/1.4 with dreamy cosmic bokeh, "
            "the gravity of beauty pulling everyone into her orbit"
        ),
    },

    # ═══ SCENE 4: THE DANCE — Aurora borealis bodies ═══
    {
        "name": "mp-04-aurora-dance",
        "prompt": (
            f"Dynamic artistic photograph of {TANIA_COSMIC} dancing "
            "with arms raised gracefully, captured with a long exposure "
            "effect creating luminous trails of color following her "
            "movement — her body leaving traces of aurora borealis light "
            "in magenta, gold, cyan, and purple as she moves, "
            "three beautiful women dancing around her similarly leaving "
            "their own light trails in complementary colors, "
            "creating an abstract painting of intertwining light ribbons "
            "in the air, soap bubbles frozen mid-float catching the "
            "aurora light and multiplying it into prismatic fragments, "
            "a massive disco ball above reflects everything creating "
            "a constellation of moving stars on every surface, "
            "the dance floor is transparent showing the cosmos below, "
            "24mm ultra-wide with motion blur light painting effect, "
            "where choreography becomes visible music becomes color "
            "and the party transcends physical space"
        ),
    },

    # ═══ SCENE 5: THE SUPERNOVA — Cosmic confetti explosion ═══
    {
        "name": "mp-05-supernova-finale",
        "prompt": (
            f"Explosive climax photograph of {TANIA_COSMIC} at the "
            "epicenter of a spectacular detonation of gold confetti, "
            "iridescent soap bubbles containing galaxies, and streams "
            "of cosmic stardust all erupting outward from her in every "
            "direction like a supernova explosion, she holds two chrome "
            "revolvers pointed skyward having just fired the ultimate "
            "cosmic shot, her head tilted back in ecstasy, hair flying "
            "outward catching the golden light, eight beautiful women "
            "surrounding her all caught in the blast wave of joy — "
            "arms raised, mouths open laughing, covered in golden "
            "stardust and light fragments, the soap bubble galaxies "
            "filling every corner of the frame creating an impossible "
            "sky of a thousand tiny universes, champagne spray mixing "
            "with cosmic particles creating liquid gold streaks, "
            "28mm f/2.0 flash freezing the most spectacular moment, "
            "the big bang of the greatest party in the universe"
        ),
    },
]


def generate_and_download(prompt_data: dict) -> dict:
    """Generate one image via Flux Dev + Tania element."""
    payload = {
        "prompt": prompt_data["prompt"],
        "negative_prompt": (
            "text, words, letters, numbers, logo, watermark, signature, "
            "blurry, out of focus, low quality, low resolution, grainy, "
            "cartoon, anime, illustration, painting, drawing, 3d render, "
            "deformed, distorted, disfigured, bad anatomy, extra limbs, "
            "extra fingers, mutated hands, poorly drawn face, "
            "oversaturated, overexposed, flat lighting, harsh shadows, "
            "stiff pose, mannequin, plastic skin, uncanny valley, "
            "old, wrinkled, masculine features, ugly, aged, "
            "brown hair, brunette, dark hair, red hair, short hair, "
            "no hat, baseball cap, beanie, "
            "realistic gun violence, blood, gore, weapon danger"
        ),
        "modelId": "b2614463-296c-462a-9586-aafdb8f00e36",  # Flux Dev
        "width": 832,
        "height": 1472,
        "num_images": 1,
        "public": False,
        "userElements": [
            {"userLoraId": TANIA_ELEMENT_ID, "weight": 0.85}
        ],
    }

    name = prompt_data["name"]
    resp = requests.post(f"{BASE}/generations", headers=headers, json=payload, timeout=30)
    if resp.status_code != 200:
        return {"name": name, "error": f"API {resp.status_code}: {resp.text[:300]}"}

    data = resp.json()
    gen_id = data.get("sdGenerationJob", {}).get("generationId", "")
    cost = data.get("sdGenerationJob", {}).get("apiCreditCost", 0)
    if not gen_id:
        return {"name": name, "error": "No generation ID"}

    for attempt in range(90):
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
                        "size_kb": len(img_data) // 1024,
                    }
                return {"name": name, "error": "Complete but no images"}
            elif status == "FAILED":
                return {"name": name, "error": "FAILED"}
        except Exception as e:
            print(f"    Poll: {e}")
            time.sleep(5)

    return {"name": name, "error": "Timeout"}


def main():
    print("=" * 70)
    print("  TANIA MASTERPIECE — The Cosmos Remembers Her Name")
    print("  5 Scenes × Flux Dev + Tania Element × 832×1472")
    print("=" * 70)

    results = []
    total_cost = 0

    for i, scene in enumerate(SCENES):
        print(f"\n[{i+1}/5] {scene['name']}")
        result = generate_and_download(scene)
        if "error" in result:
            print(f"  ERROR: {result['error']}")
        else:
            print(f"  OK: {result['size_kb']} KB | {result['cost']} credits | ID: {result.get('image_id','?')}")
            total_cost += result.get("cost", 0)
        results.append(result)
        time.sleep(1)

    manifest = OUTPUT_DIR / "masterpiece_manifest.json"
    manifest.write_text(json.dumps(results, indent=2))

    successes = [r for r in results if "error" not in r]
    print(f"\n{'=' * 70}")
    print(f"  COMPLETE: {len(successes)}/5 images | {total_cost} credits")
    print(f"  Output: {OUTPUT_DIR}")
    print(f"{'=' * 70}")

    return results


if __name__ == "__main__":
    main()
