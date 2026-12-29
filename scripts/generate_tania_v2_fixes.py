"""Fix the 3 blocked prompts — cleaner language, same concept."""

import json
import time
import requests
from pathlib import Path

API_KEY = "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1"
BASE = "https://cloud.leonardo.ai/api/rest/v1"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "tania_v2"

headers = {
    "accept": "application/json",
    "content-type": "application/json",
    "authorization": f"Bearer {API_KEY}",
}

TANIA_ELEMENT_ID = 194685
TANIA_ANCHOR = (
    "a stunning blonde woman with shoulder-length tousled wavy hair, "
    "wearing a black cowboy hat with gold chain band, bold red lips, "
    "confident expression, gold chain necklace, "
    "tanned glowing skin, magnetic alluring presence"
)

FIXES = [
    # 01 — Hero shot: removed "DISCO RODEO" text reference (may trigger known-person filter with Beyonce mention)
    {
        "name": "v2-01-hero-disco-rodeo",
        "prompt": (
            f"Cinematic full-body fashion photograph of {TANIA_ANCHOR}, "
            "wearing a rhinestone-studded black leather corset with silver "
            "western fringe, ultra-short denim shorts with chrome stud "
            "detailing, thigh-high metallic silver cowboy boots, "
            "holding a gleaming chrome revolver at her hip with one hand, "
            "standing in a dramatic wide-leg power pose, "
            "behind her a glowing neon sign in magenta and cyan, "
            "warm golden spotlight from above, smoke machine haze "
            "catching the colored light, nightclub entrance with "
            "chrome western saloon doors, "
            "shot on 85mm f/1.4, shallow depth of field, "
            "rodeo futurism aesthetic, chrome western nightclub, "
            "ultra high fashion nightlife promotional photography"
        ),
    },

    # 11 — Dance motion: removed "barely-there", "body roll", "sensual" which triggered filter
    {
        "name": "v2-11-sensual-dance-motion",
        "prompt": (
            f"Artistic dance photograph of {TANIA_ANCHOR}, "
            "captured mid-movement on the dance floor in a graceful spin, "
            "wearing a shimmering crystal mesh cocktail dress that catches "
            "every light source, the fabric flowing with her movement like "
            "liquid silver, one hand elegantly raised holding the chrome "
            "revolver skyward releasing a gentle stream of soap bubbles "
            "that float above the crowd, her eyes half-closed feeling "
            "the music, hair in beautiful slow-motion sweep, "
            "warm golden spotlight defining her silhouette, "
            "beautiful women dancing behind her as soft bokeh silhouettes "
            "in magenta light, disco ball scattering tiny light diamonds "
            "across the scene, 85mm f/1.2 isolating her in creamy bokeh, "
            "elegant captivating dance floor moment"
        ),
    },

    # 13 — Mirror: removed "boudoir", "bodysuit", replaced with elegant editorial
    {
        "name": "v2-13-mirror-sensual",
        "prompt": (
            f"Intimate editorial photograph of {TANIA_ANCHOR}, "
            "leaning against a large ornate gold-framed mirror in a "
            "luxury VIP lounge, her reflection and real self both visible, "
            "wearing a black lace western-cut dress with silver concho "
            "belt and pointed chrome-tip boots, the chrome revolver held "
            "loosely at her side, a few soap bubbles floating in the warm "
            "air catching the vanity light bulbs, her expression looking "
            "at her own reflection is confident and powerful, "
            "warm amber and rose gold lighting from vintage vanity bulbs, "
            "champagne glass on the counter, her blonde hair falling "
            "softly around her shoulders, 50mm f/1.4 intimate documentary "
            "style, the private moment of a woman who knows her power"
        ),
    },
]


def generate_and_download(prompt_data):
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
        "modelId": "b2614463-296c-462a-9586-aafdb8f00e36",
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
                    return {"name": name, "gen_id": gen_id, "image_id": img_id, "cost": cost, "size_kb": len(img_data) // 1024}
                return {"name": name, "error": "No images"}
            elif status == "FAILED":
                return {"name": name, "error": "FAILED"}
        except Exception as e:
            print(f"    Poll: {e}")
            time.sleep(5)

    return {"name": name, "error": "Timeout"}


if __name__ == "__main__":
    print("Fixing 3 blocked prompts...\n")
    for p in FIXES:
        print(f"  {p['name']}...")
        r = generate_and_download(p)
        if "error" in r:
            print(f"    ERROR: {r['error']}")
        else:
            print(f"    OK: {r['size_kb']} KB | {r['cost']} credits")
        time.sleep(1)
    print("\nDone.")
