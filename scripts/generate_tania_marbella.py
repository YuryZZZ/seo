"""
TANIA — MARBELLA GIRLS PARTY PROMO
Beyonce Disco Rodeo Theme Party Promotion
Tania as promoter — sensual, exotic, aspirational

Target: Young beautiful women in Marbella
Vibe: "You NEED to be at this party"
"""

import json
import time
import requests
from pathlib import Path

API_KEY = "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1"
BASE = "https://cloud.leonardo.ai/api/rest/v1"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "tania_reels"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

headers = {
    "accept": "application/json",
    "content-type": "application/json",
    "authorization": f"Bearer {API_KEY}",
}

TANIA_ELEMENT_ID = 194685

# ═══════════════════════════════════════════════════════════════════════
# 8 MARBELLA PARTY PROMO SCENES
#
# These are specifically designed as PARTY ADVERTISEMENT images:
#   - Tania as the host/promoter — magnetic, inviting, sensual
#   - Marbella setting — beach club, rooftop, pool party, sunset
#   - Disco rodeo theme — western meets nightclub meets Mediterranean
#   - Aspirational — makes every girl want to be there
#   - Warm summer night energy
# ═══════════════════════════════════════════════════════════════════════

PROMPTS = [
    # ── PROMO 1: THE INVITATION (hero image) ──
    {
        "name": "17-marbella-hero-invitation",
        "prompt": (
            "Stunning fashion portrait of a beautiful woman as a glamorous "
            "party host at a luxury Marbella beach club at sunset, wearing a "
            "custom white rhinestone cowboy hat and a figure-hugging champagne "
            "gold sequined mini dress with delicate fringe detail, one hand "
            "extended toward camera as if inviting you to join, warm smile "
            "with perfect teeth, tanned glowing skin, the Mediterranean Sea "
            "glowing amber and pink behind her, palm trees silhouetted against "
            "the sunset sky, fairy lights strung overhead creating warm bokeh, "
            "white VIP cabanas visible in background, the golden hour light "
            "wrapping around her body, shot on 85mm f/1.4 creating dreamy "
            "background, luxury Mediterranean summer party atmosphere, "
            "the image that makes every woman want to be there"
        ),
    },

    # ── PROMO 2: POOL PARTY QUEEN ──
    {
        "name": "18-marbella-pool-party",
        "prompt": (
            "Sensual summer photograph of a beautiful woman standing at the "
            "edge of an infinity pool overlooking the Mediterranean at a luxury "
            "Marbella villa, wearing a metallic silver bikini with a sheer "
            "rhinestone-studded sarong tied at the hip flowing in the warm "
            "breeze, mirrored cowboy hat tilted back on her head, holding a "
            "champagne flute catching the sunlight, water droplets glistening "
            "on her tanned skin, the pool reflecting turquoise and gold, "
            "white daybeds and tropical flowers in soft focus behind, "
            "late afternoon Spanish sun creating warm honeyed light on everything, "
            "aspirational luxury lifestyle, 70mm f/2 medium format quality, "
            "Sports Illustrated meets Marbella VIP summer editorial"
        ),
    },

    # ── PROMO 3: DANCE FLOOR MARBELLA ──
    {
        "name": "19-marbella-dancefloor-queen",
        "prompt": (
            "Electric nightclub photograph of a beautiful woman dancing "
            "naturally at a Marbella open-air beach club disco, wearing "
            "a crystal-covered denim corset top with silver western belt "
            "and a flowing asymmetric skirt that moves with her body, "
            "arms raised above her head in a natural dance movement, "
            "eyes half-closed feeling the music, hair flowing freely, "
            "colored laser beams in magenta and cyan cutting through "
            "warm Mediterranean night air, other partygoers as beautiful "
            "silhouettes in the background, "
            "DJ booth with neon western motifs visible, disco ball "
            "scattering light across the outdoor dance floor, "
            "warm skin tones against cool neon, natural movement not posed, "
            "nightlife photography 35mm f/1.4 capturing authentic joy"
        ),
    },

    # ── PROMO 4: ROOFTOP SUNSET TOAST ──
    {
        "name": "20-marbella-rooftop-toast",
        "prompt": (
            "Golden hour portrait of a beautiful woman on a luxury Marbella "
            "rooftop terrace raising a cocktail glass in a toast toward camera, "
            "wearing an off-shoulder white linen blouse with silver western "
            "collar tips and high-waisted vintage denim with a statement "
            "turquoise and silver belt buckle, natural wind-blown hair, "
            "the setting sun painting her face in warm amber and rose gold "
            "tones, Marbella old town and marina visible in the distant "
            "background as a dreamy blur, bougainvillea draped over the "
            "terrace railing in vibrant magenta, white Mediterranean "
            "architecture glowing in the last light, "
            "intimate personal connection with the viewer through the toast, "
            "85mm portrait lens, warm summer evening in Spain energy"
        ),
    },

    # ── PROMO 5: BACKSTAGE GETTING READY ──
    {
        "name": "21-marbella-getting-ready",
        "prompt": (
            "Behind the scenes getting-ready photograph, beautiful woman "
            "applying finishing touches in a luxurious Marbella villa "
            "bathroom with floor-to-ceiling windows showing Mediterranean "
            "sunset, wearing a silk robe half-open revealing a sparkly "
            "party outfit underneath, adjusting a mirrored cowboy hat in "
            "a large gold-framed mirror, natural confident smile at her "
            "reflection, warm vanity lighting mixing with the sunset glow "
            "coming through the windows, perfume bottles and flowers on "
            "the marble counter, the anticipation and excitement of getting "
            "ready for the biggest party of the summer, "
            "documentary intimate style 50mm f/1.8, "
            "the aspirational getting-ready moment every girl dreams of"
        ),
    },

    # ── PROMO 6: VIP TABLE QUEEN ──
    {
        "name": "22-marbella-vip-sparklers",
        "prompt": (
            "VIP nightlife photograph of a beautiful woman at a premium "
            "bottle service table at a Marbella beach club, sparklers "
            "blazing on champagne bottles creating dramatic light trails, "
            "wearing a slinky metallic mini dress with cowboy-inspired "
            "silver chain accessories and a tilted rhinestone cowboy hat, "
            "laughing naturally with champagne in hand, the sparkler light "
            "illuminating her face with warm golden flicker, premium bottles "
            "lined up on the table, luxurious white leather VIP seating, "
            "the dance floor visible behind with blurred colored lights, "
            "stars visible in the clear Marbella night sky above, "
            "35mm f/1.4 nightlife energy, the VIP experience everyone wants, "
            "authentic luxury party moment"
        ),
    },

    # ── PROMO 7: BEACH SUNRISE AFTERPARTY ──
    {
        "name": "23-marbella-sunrise-beach",
        "prompt": (
            "Dreamy sunrise portrait of a beautiful woman walking barefoot "
            "on Marbella beach at dawn after the party, carrying her cowboy "
            "boots in one hand and her hat in the other, still wearing her "
            "sequined party dress now with a relaxed boyfriend denim jacket "
            "over her shoulders, the first light of sunrise creating a soft "
            "pink and gold glow on the Mediterranean water, her footprints "
            "in the wet sand behind her, hair tousled and natural, content "
            "peaceful smile of a perfect night, gentle waves lapping at "
            "the shore, the feeling of the best night ever transitioning "
            "into a beautiful morning, "
            "shot on 50mm f/1.4 with morning light flare, "
            "cinematic closing moment of the ultimate summer night"
        ),
    },

    # ── PROMO 8: THE LINEUP (text-friendly) ──
    {
        "name": "24-marbella-promo-poster",
        "prompt": (
            "High fashion poster-style photograph of a beautiful woman "
            "striking a confident power pose against a deep black background, "
            "wearing a show-stopping custom outfit combining a rhinestone "
            "cowboy hat, chrome bustier with western fringe detail, "
            "high-waisted leather pants with silver stud detailing, "
            "and pointed chrome boots, one hand on hip other adjusting "
            "hat brim, full body visible head to toe, dramatic single "
            "spotlight from above creating sharp shadows and highlighting "
            "every sparkle and chrome surface, clean background perfect "
            "for text overlay, the hero image of a party campaign, "
            "shot on medium format 80mm with studio strobe, "
            "high end nightclub event promotional photography, "
            "clean sharp polished editorial campaign image"
        ),
    },
]


def generate_and_download(prompt_data: dict) -> dict:
    payload = {
        "prompt": prompt_data["prompt"],
        "negative_prompt": (
            "text, words, letters, logo, watermark, signature, "
            "blurry, out of focus, low quality, low resolution, "
            "cartoon, anime, illustration, painting, drawing, "
            "deformed, distorted, disfigured, bad anatomy, "
            "extra fingers, mutated hands, poorly drawn face, "
            "oversaturated, overexposed, flat lighting, "
            "stiff pose, mannequin, plastic skin, uncanny valley, "
            "old, wrinkled, masculine features"
        ),
        "modelId": "b2614463-296c-462a-9586-aafdb8f00e36",
        "width": 832,
        "height": 1472,
        "num_images": 1,
        "public": False,
        "userElements": [
            {"userLoraId": TANIA_ELEMENT_ID, "weight": 1.0}
        ],
    }

    name = prompt_data["name"]
    resp = requests.post(f"{BASE}/generations", headers=headers, json=payload, timeout=30)
    if resp.status_code != 200:
        return {"name": name, "error": f"API {resp.status_code}: {resp.text[:200]}"}

    data = resp.json()
    gen_id = data.get("sdGenerationJob", {}).get("generationId", "")
    cost = data.get("sdGenerationJob", {}).get("apiCreditCost", 0)
    if not gen_id:
        return {"name": name, "error": "No gen ID"}

    for attempt in range(60):
        time.sleep(3)
        try:
            poll = requests.get(f"{BASE}/generations/{gen_id}", headers=headers, timeout=30)
            pdata = poll.json()
            status = pdata.get("generations_by_pk", {}).get("status", "UNKNOWN")
            if status == "COMPLETE":
                images = pdata["generations_by_pk"].get("generated_images", [])
                if images:
                    img_url = images[0]["url"]
                    img_data = requests.get(img_url, timeout=60).content
                    filepath = OUTPUT_DIR / f"{name}.jpg"
                    filepath.write_bytes(img_data)
                    return {"name": name, "gen_id": gen_id, "cost": cost, "size_kb": len(img_data) // 1024}
                return {"name": name, "error": "No images"}
            elif status == "FAILED":
                return {"name": name, "error": "Failed"}
        except Exception as e:
            print(f"    Poll error: {e}")
            time.sleep(5)

    return {"name": name, "error": "Timeout"}


def main():
    print("=" * 70)
    print("  TANIA — MARBELLA GIRLS PARTY PROMO")
    print("  Beyonce Disco Rodeo Theme × Mediterranean Summer")
    print("  8 Party Promo Scenes × 832×1472 (9:16 Reels)")
    print("=" * 70)

    results = []
    total_cost = 0

    for i, p in enumerate(PROMPTS):
        print(f"\n[{i+1:02d}/08] {p['name']}")
        result = generate_and_download(p)
        if "error" in result:
            print(f"  ERROR: {result['error']}")
        else:
            print(f"  OK: {result['size_kb']} KB, {result['cost']} credits")
            total_cost += result.get("cost", 0)
        results.append(result)
        time.sleep(1)

    manifest = OUTPUT_DIR / "marbella_manifest.json"
    manifest.write_text(json.dumps(results, indent=2))
    successes = [r for r in results if "error" not in r]
    print(f"\n{'=' * 70}")
    print(f"  COMPLETE: {len(successes)}/8 | Cost: {total_cost} credits")
    print(f"{'=' * 70}")


if __name__ == "__main__":
    main()
