"""
TANIA v2 — DISCO RODEO / COSMIC COWBOY REELS
Complete redo with REAL Tania look + soap bubble gun + beautiful girls

Tania's REAL look (from reference photo):
  - Beautiful blonde woman, shoulder-length wavy/tousled hair
  - Black cowboy hat with gold chain band
  - Red lips, confident sensual expression
  - Chrome revolver (shoots SOAP BUBBLES)
  - Chain necklace, dark western-style outfit
  - Tanned glowing skin, magnetic presence

KEY CONCEPT: Chrome revolver shoots iridescent soap bubbles at
beautiful happy smiling girls at a Disco Rodeo party.

Aesthetic: Beyonce Cowboy Carter × Renaissance tour
  - Rodeo Futurism, chrome western, rhinestone denim
  - Holographic cowboy hats, disco balls, neon lasers
  - Warm golden + neon magenta/cyan palette
  - Mediterranean summer night energy
"""

import json
import time
import requests
from pathlib import Path

API_KEY = "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1"
BASE = "https://cloud.leonardo.ai/api/rest/v1"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "tania_v2"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

headers = {
    "accept": "application/json",
    "content-type": "application/json",
    "authorization": f"Bearer {API_KEY}",
}

TANIA_ELEMENT_ID = 194685

# ══════════════════════════════════════════════════════════════════════
# TANIA CHARACTER ANCHOR — embedded in every prompt for consistency
# This describes her REAL appearance from the reference photo
# ══════════════════════════════════════════════════════════════════════
TANIA_ANCHOR = (
    "a stunning blonde woman with shoulder-length tousled wavy hair, "
    "wearing a black cowboy hat with gold chain band, bold red lips, "
    "confident sensual expression, gold chain necklace, "
    "tanned glowing skin, magnetic alluring presence"
)

# ══════════════════════════════════════════════════════════════════════
# 16 SCENES — Disco Rodeo / Cosmic Cowboy Party Advertisement
#
# Structure:
#   ACT 1 (1-3): THE ARRIVAL — Tania solo, establishing her look
#   ACT 2 (4-7): THE BUBBLE GUN — The signature concept
#   ACT 3 (8-12): THE PARTY — Beautiful girls, dancing, energy
#   ACT 4 (13-16): THE CLIMAX + CLOSE — Peak sensuality, finale
# ══════════════════════════════════════════════════════════════════════

PROMPTS = [
    # ═══ ACT 1: THE ARRIVAL — Establishing Tania ═══

    # 01 — HERO SHOT: Tania in full Disco Rodeo look
    {
        "name": "v2-01-hero-disco-rodeo",
        "prompt": (
            f"Cinematic full-body fashion photograph of {TANIA_ANCHOR}, "
            "wearing a rhinestone-studded black leather corset with silver "
            "western fringe, ultra-short denim cutoff shorts with chrome "
            "stud detailing, thigh-high metallic silver cowboy boots, "
            "holding a gleaming chrome revolver at her hip with one hand, "
            "standing in a dramatic wide-leg power pose, "
            "behind her a massive neon sign reading DISCO RODEO glowing "
            "magenta and cyan, warm golden spotlight from above, "
            "smoke machine haze catching the colored light, "
            "nightclub entrance with chrome western saloon doors, "
            "shot on 85mm f/1.4, shallow depth of field, "
            "Beyonce Cowboy Carter aesthetic, rodeo futurism, "
            "ultra high fashion nightlife promotional photography"
        ),
    },

    # 02 — CLOSE-UP: Face + hat + lips + attitude
    {
        "name": "v2-02-closeup-lips-hat",
        "prompt": (
            f"Extreme close-up beauty portrait of {TANIA_ANCHOR}, "
            "dramatic tight crop from chin to hat brim, "
            "glossy red lips slightly parted in a seductive half-smile, "
            "one eye visible under the tilted hat brim catching a glint "
            "of neon light, the gold chain on the hat catching warm light, "
            "skin glowing with warm golden highlights and cool cyan shadows, "
            "tiny iridescent soap bubbles floating in the foreground "
            "creating rainbow bokeh, "
            "dark moody background with magenta neon streak, "
            "macro 100mm f/2.0 beauty photography, "
            "skin texture visible, editorial cosmetics campaign quality, "
            "sensual dangerous mysterious energy"
        ),
    },

    # 03 — WALKING IN: The entrance moment
    {
        "name": "v2-03-entrance-strut",
        "prompt": (
            f"Dynamic full-body photograph of {TANIA_ANCHOR}, "
            "striding confidently through chrome saloon doors into a party, "
            "wearing a sheer black mesh bodysuit under a cropped leather "
            "western jacket with silver conchos, micro denim skirt with "
            "rhinestone belt, chrome pointed-toe ankle boots, "
            "the chrome revolver visible tucked in her waistband, "
            "wind from the door blowing her blonde hair back dramatically, "
            "behind her the night sky with stars, ahead of her the warm "
            "glow of the party with silhouettes of dancing girls visible, "
            "neon magenta and warm gold light sources creating rim lighting "
            "on her body, motion blur on her hair suggesting movement, "
            "35mm f/1.4 wide angle nightlife photography, "
            "the moment the queen arrives and everything changes"
        ),
    },

    # ═══ ACT 2: THE BUBBLE GUN — Signature Concept ═══

    # 04 — THE SHOT: Tania fires soap bubbles at camera
    {
        "name": "v2-04-bubble-gun-frontal",
        "prompt": (
            f"Action photograph of {TANIA_ANCHOR}, "
            "pointing a gleaming chrome revolver directly at the camera, "
            "the gun barrel erupting with hundreds of iridescent soap "
            "bubbles of all sizes instead of bullets, the bubbles catching "
            "rainbow reflections from disco ball light, some bubbles large "
            "and close to camera creating beautiful bokeh spheres, "
            "Tania's expression is playful and seductive with a wicked smile, "
            "wearing a sparkly silver halter top and black leather pants "
            "with silver chain belt, "
            "dramatic backlighting in warm gold, disco ball fragments "
            "of light scattered across the scene, "
            "dark nightclub environment with magenta and cyan lasers "
            "cutting through the bubble-filled air, "
            "50mm f/1.2 capturing the magical soap bubble explosion, "
            "this is the hero concept image — chrome gun shoots bubbles"
        ),
    },

    # 05 — BUBBLE SHOWER: Girls getting showered with bubbles
    {
        "name": "v2-05-bubble-shower-girls",
        "prompt": (
            f"Wide party photograph, {TANIA_ANCHOR} in the center "
            "holding the chrome revolver up, firing streams of glowing "
            "iridescent soap bubbles into the air above a crowd of "
            "six beautiful young women in glamorous party outfits — "
            "sequin dresses, crop tops, mini skirts — all looking up "
            "with huge genuine smiles and outstretched hands as hundreds "
            "of magical soap bubbles rain down on them like glitter, "
            "the bubbles catching disco ball light creating rainbow "
            "prismatic reflections everywhere, the girls laughing with "
            "pure joy, some bubbles landing on their skin and hair, "
            "warm golden party lighting mixed with neon magenta, "
            "VIP nightclub setting with leather booths visible, "
            "28mm f/2.0 wide angle capturing the full scene, "
            "authentic candid joy, the most magical party moment ever"
        ),
    },

    # 06 — PROFILE BUBBLE: Artistic side shot with bubbles
    {
        "name": "v2-06-profile-bubble-stream",
        "prompt": (
            f"Artistic profile photograph of {TANIA_ANCHOR}, "
            "seen from the side blowing a kiss while holding the chrome "
            "revolver which trails a long beautiful stream of soap bubbles "
            "spiraling through the air like a galaxy, the bubbles ranging "
            "from tiny to large, each one reflecting the neon lights of "
            "the club in miniature, Tania in silhouette with warm rim "
            "lighting defining her curves and the hat brim, "
            "wearing a backless sequined mini dress with cowboy boot "
            "silhouette visible, the bubble stream fills two-thirds "
            "of the frame creating an ethereal rainbow corridor, "
            "dark background with single magenta laser line, "
            "70mm f/1.8 fine art fashion photography, "
            "the intersection of western grit and fairy tale magic"
        ),
    },

    # 07 — DUAL GUNS: Tania with two bubble guns in action
    {
        "name": "v2-07-dual-bubble-guns",
        "prompt": (
            f"Epic action photograph of {TANIA_ANCHOR}, "
            "holding two chrome revolvers crossed in front of her chest "
            "with both guns shooting streams of luminous soap bubbles "
            "in opposite directions, creating a symmetrical explosion of "
            "iridescent spheres filling the entire frame, her expression "
            "fierce and seductive with eyes locked on camera, "
            "wearing a chrome bustier with black western fringe and "
            "ultra-short leather shorts, legs apart in a power stance, "
            "the bubbles creating natural lens flare and prismatic light, "
            "massive disco ball visible above her reflecting everything, "
            "beautiful party girls visible through the bubble curtain "
            "dancing as silhouettes in warm golden backlight, "
            "35mm f/1.4 dramatic nightclub photography, "
            "maximum energy maximum glamour maximum fantasy"
        ),
    },

    # ═══ ACT 3: THE PARTY — Beautiful Girls + Energy ═══

    # 08 — DANCE FLOOR: Tania dancing with beautiful girls
    {
        "name": "v2-08-dancefloor-girls",
        "prompt": (
            f"Electric dance floor photograph, {TANIA_ANCHOR} dancing "
            "sensually in the center of a circle of five gorgeous women "
            "in coordinated disco rodeo outfits — rhinestone cowboy hats, "
            "sparkly crop tops, fringe skirts, metallic boots — all "
            "dancing together with natural fluid body movement, "
            "Tania's arms raised above her head with the chrome revolver "
            "in one hand catching the light, her body mid-movement "
            "with hair swinging, all the girls smiling and lost in "
            "the music, iridescent soap bubbles floating everywhere "
            "like indoor snow, colored laser beams in magenta cyan "
            "and gold cutting through the bubble-filled air, "
            "professional strobe lighting freezing the motion, "
            "24mm f/2.0 wide angle overhead, authentic euphoric energy, "
            "the ultimate girls night party advertisement"
        ),
    },

    # 09 — CHAMPAGNE + BUBBLES: VIP moment
    {
        "name": "v2-09-vip-champagne-bubbles",
        "prompt": (
            f"Luxury VIP photograph, {TANIA_ANCHOR} at a premium "
            "bottle service table, pouring champagne while her chrome "
            "revolver rests on the table surrounded by soap bubbles "
            "that blend with the champagne fizz, three beautiful women "
            "sitting around the white leather VIP booth all raising "
            "their glasses toward Tania with adoring smiles, "
            "sparklers on bottles creating warm golden light trails, "
            "the soap bubbles floating up from the gun mixing with "
            "the sparkler light creating a magical warm glow, "
            "everyone in western-luxury party wear — rhinestones, "
            "chrome accessories, cowboy hats — "
            "intimate warm lighting with the dance floor glowing "
            "magenta and cyan in the background, "
            "50mm f/1.4 warm tone nightlife photography, "
            "aspirational VIP party moment"
        ),
    },

    # 10 — GIRLS SELFIE: Social media moment with bubble backdrop
    {
        "name": "v2-10-girls-selfie-bubbles",
        "prompt": (
            f"Fun social photograph, {TANIA_ANCHOR} in the center "
            "with four gorgeous smiling girlfriends all squeezed together "
            "for a group selfie pose, everyone making flirty faces at "
            "camera, Tania holding the chrome revolver up which is "
            "releasing a cascade of soap bubbles creating a magical "
            "backdrop behind the group, all wearing coordinated disco "
            "rodeo party outfits with cowboy hats rhinestones and "
            "chrome accessories, warm golden skin tones on everyone, "
            "fairy lights and neon DISCO RODEO sign visible behind, "
            "genuine laughing energy, soap bubbles catching the warm "
            "light creating dreamy rainbow bokeh in the background, "
            "front-facing flash aesthetic mixed with ambient warm light, "
            "the photo every girl wants to post from the party"
        ),
    },

    # 11 — SENSUAL DANCE: Tania's body in motion
    {
        "name": "v2-11-sensual-dance-motion",
        "prompt": (
            f"Sensual dance photograph of {TANIA_ANCHOR}, "
            "captured mid-movement in a slow body roll on the dance floor, "
            "wearing a barely-there crystal mesh dress that catches every "
            "light source, the fabric moving with her body like liquid "
            "silver, one hand trailing down her body the other holding "
            "the chrome revolver skyward releasing a gentle stream of "
            "soap bubbles that float above the crowd, "
            "her eyes half-closed feeling the music, lips parted, "
            "hair in slow-motion sweep, the warm golden spotlight "
            "defining every curve, beautiful women dancing behind her "
            "as soft bokeh silhouettes in magenta light, "
            "disco ball scattering tiny light diamonds across her skin, "
            "85mm f/1.2 isolating her in creamy bokeh, "
            "the most sensual moment on the dance floor"
        ),
    },

    # 12 — CROWD ENERGY: Wide shot showing the full party
    {
        "name": "v2-12-crowd-energy-wide",
        "prompt": (
            f"Wide cinematic photograph of a packed nightclub party, "
            f"{TANIA_ANCHOR} elevated on a small stage in the center, "
            "holding the chrome revolver high above her head shooting "
            "an enormous cloud of soap bubbles over a crowd of dozens "
            "of beautiful women with hands raised, the bubbles creating "
            "a glittering canopy over the entire dance floor, "
            "everyone in disco rodeo outfits — cowboy hats, sequins, "
            "fringe, chrome — all smiling ecstatic, the DJ booth "
            "visible with neon western motifs, massive disco ball "
            "overhead, laser beams in magenta and gold cutting through "
            "the bubble-filled haze, confetti mixed with bubbles, "
            "the full party energy captured in one epic wide shot, "
            "20mm f/2.8 ultra-wide, concert photography quality, "
            "this is THE party everyone needs to be at"
        ),
    },

    # ═══ ACT 4: CLIMAX + CLOSE ═══

    # 13 — MIRROR SHOT: Tania reflected, intimate sensual
    {
        "name": "v2-13-mirror-sensual",
        "prompt": (
            f"Intimate boudoir-style photograph of {TANIA_ANCHOR}, "
            "leaning against a large ornate gold-framed mirror in a "
            "VIP powder room, her reflection and real self both visible, "
            "wearing a black lace western-cut bodysuit with silver "
            "concho belt slung low on her hips, the chrome revolver "
            "held loosely at her thigh, a few soap bubbles floating "
            "in the warm air catching the vanity light bulbs, "
            "her expression looking at her own reflection is confident "
            "and seductive, warm amber and rose gold lighting from "
            "vintage vanity bulbs, lipstick and champagne glass on "
            "the counter, her blonde hair falling softly, "
            "50mm f/1.4 intimate documentary style, "
            "the private moment of a woman who knows her power"
        ),
    },

    # 14 — COSMIC: Double exposure with galaxy and bubbles
    {
        "name": "v2-14-cosmic-cowboy-galaxy",
        "prompt": (
            f"Double exposure artistic photograph merging {TANIA_ANCHOR} "
            "with a cosmic galaxy scene, her silhouette filled with "
            "swirling nebula colors in magenta purple and gold, "
            "the chrome revolver in her hand shooting soap bubbles that "
            "transform into stars and planets as they float upward, "
            "her cowboy hat outlined against a field of stars, "
            "the overlap creates the impression that she IS the cosmos, "
            "that the party IS the universe, iridescent soap bubbles "
            "merging with star clusters, warm golden rim light defining "
            "her figure against the cosmic background, "
            "fine art conceptual photography, "
            "the Cosmic Cowboy — where western meets infinite space, "
            "dreamy ethereal otherworldly magazine editorial"
        ),
    },

    # 15 — CONFETTI + BUBBLES: Peak celebration moment
    {
        "name": "v2-15-confetti-bubble-climax",
        "prompt": (
            f"Peak celebration photograph, {TANIA_ANCHOR} at the center "
            "of an explosion of gold confetti and iridescent soap bubbles "
            "simultaneously filling the air, she is laughing with pure "
            "joy head tilted back, chrome revolver pointed at the ceiling "
            "having just fired the ultimate bubble blast, surrounded by "
            "eight beautiful women all screaming with excitement arms "
            "raised catching confetti and bubbles, champagne spraying, "
            "everyone drenched in golden light, the moment of pure "
            "ecstasy at the peak of the best party ever, "
            "every girl beautiful every smile genuine every outfit "
            "sparkly western glamour, disco ball overhead, "
            "28mm f/2.0 flash photography freezing the chaos, "
            "the single image that sells out the next party"
        ),
    },

    # 16 — CLOSING: Tania walking away, dawn, satisfied
    {
        "name": "v2-16-dawn-walking-away",
        "prompt": (
            f"Cinematic closing photograph of {TANIA_ANCHOR}, "
            "walking away from camera down a Mediterranean beach at "
            "golden hour dawn, still wearing her party outfit — leather "
            "jacket over sparkly dress, cowboy boots in one hand, "
            "chrome revolver in the other trailing a few last soap "
            "bubbles that drift behind her catching the first sunrise "
            "light in pink and gold, her cowboy hat silhouetted against "
            "the dawn sky, footprints in the wet sand behind her, "
            "the remnants of the greatest party ever, "
            "her blonde hair catching wind and morning light, "
            "peaceful satisfied energy after an unforgettable night, "
            "the warm Mediterranean Sea glowing amber at the horizon, "
            "85mm f/1.4 with sunrise lens flare, "
            "the perfect ending that makes you desperate for the next one"
        ),
    },
]


def check_balance():
    """Check remaining API credits."""
    resp = requests.get(f"{BASE}/users/self", headers=headers, timeout=15)
    if resp.ok:
        info = resp.json().get("user_details", [{}])
        if info:
            tokens = info[0].get("apiConcurrencySlots", 0)
            plan = info[0].get("apiPlanTokenRenewalDate", "")
            print(f"  API tokens: {tokens} | Renewal: {plan}")
    return resp


def generate_and_download(prompt_data: dict) -> dict:
    """Generate one image via Flux Dev + Tania element and download it."""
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
        return {"name": name, "error": "No generation ID returned"}

    # Poll for completion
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
                return {"name": name, "error": "Generation FAILED"}

        except Exception as e:
            print(f"    Poll error: {e}")
            time.sleep(5)

    return {"name": name, "error": "Timeout after 4.5 min"}


def main():
    print("=" * 70)
    print("  TANIA v2 — DISCO RODEO / COSMIC COWBOY")
    print("  16 Scenes × Flux Dev + Tania Element × 832×1472")
    print("  Soap Bubble Gun | Beautiful Girls | Sensual Party")
    print("=" * 70)

    check_balance()

    results = []
    total_cost = 0

    for i, p in enumerate(PROMPTS):
        print(f"\n[{i+1:02d}/16] {p['name']}")
        result = generate_and_download(p)
        if "error" in result:
            print(f"  ERROR: {result['error']}")
        else:
            print(f"  OK: {result['size_kb']} KB | {result['cost']} credits | ID: {result.get('image_id', '?')}")
            total_cost += result.get("cost", 0)
        results.append(result)
        time.sleep(1)

    # Save manifest
    manifest = OUTPUT_DIR / "v2_manifest.json"
    manifest.write_text(json.dumps(results, indent=2))

    successes = [r for r in results if "error" not in r]
    print(f"\n{'=' * 70}")
    print(f"  COMPLETE: {len(successes)}/16 images")
    print(f"  Total cost: {total_cost} credits")
    print(f"  Output: {OUTPUT_DIR}")
    print(f"{'=' * 70}")

    return results


if __name__ == "__main__":
    main()
