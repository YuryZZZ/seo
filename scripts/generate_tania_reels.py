"""
TANIA — Cosmic Cowboy Disco Queen
Instagram Reels batch generation (9:16 vertical)
Beyonce Cowboy Carter × Renaissance × Rodeo Futurism aesthetic

Uses trained Tania element (ID: 194685, FLUX_DEV, Character)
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
# 16 SCENES — COSMIC COWBOY DISCO QUEEN
#
# Aesthetic DNA:
#   - Rodeo Futurism (chrome western meets neon future)
#   - Beyonce Cowboy Carter (rhinestone denim, fringe, holographic cowboy hats)
#   - Renaissance disco (mirror ball, silver sequins, warm amber spotlights)
#   - Natural dance movement (mid-motion, hair whip, fabric flow)
#   - Cinematic fashion editorial (not posed — CAUGHT in motion)
#   - Warm skin tones, cool metallic environments
#
# Camera language:
#   - 9:16 vertical for Instagram Reels
#   - Shallow depth of field for intimacy
#   - Motion blur on extremities, tack sharp on face
#   - Practical lighting (neon, disco balls, fire, lasers)
# ═══════════════════════════════════════════════════════════════════════

PROMPTS = [
    # ── SCENE 1: THE ENTRANCE ──
    {
        "name": "01-entrance-chrome-curtain",
        "prompt": (
            "Full body fashion editorial photograph, woman walking through "
            "a curtain of hanging chrome chains into a smoky underground disco, "
            "wearing a custom rhinestone-encrusted denim corset with silver fringe "
            "cascading from the waist, holographic cowboy hat catching prismatic "
            "light, thigh-high chrome stiletto boots, one hand pushing chains aside, "
            "hair mid-swing, warm amber spotlight from above mixing with cool cyan "
            "neon from the dance floor behind her, smoke swirling at her feet, "
            "shallow depth of field f/1.4, shot on 35mm film with natural grain, "
            "vertical composition full length portrait, fashion photography by "
            "Steven Meisel meets western americana"
        ),
    },

    # ── SCENE 2: MIRROR BALL GLOW ──
    {
        "name": "02-disco-ball-closeup",
        "prompt": (
            "Extreme close-up beauty portrait, woman's face illuminated by "
            "hundreds of tiny reflected disco ball light spots dancing across "
            "her skin, eyes looking directly into camera with quiet confidence, "
            "chrome lip gloss reflecting light, subtle rhinestone accents at "
            "temples, the brim of a mirrored cowboy hat casting a shadow across "
            "her forehead, warm golden skin tones against cool silver reflections, "
            "each light spot crisp and defined, natural skin texture visible, "
            "fine baby hairs catching backlight, 85mm f/1.2 lens creating "
            "dreamy background bokeh of scattered light, intimate editorial beauty "
            "shot, Vogue cover lighting"
        ),
    },

    # ── SCENE 3: DANCE FLOOR SPIN ──
    {
        "name": "03-dance-spin-fringe",
        "prompt": (
            "Dynamic mid-spin dance photograph, woman caught in a natural disco "
            "spin on a mirrored dance floor, wearing a silver sequined bodysuit "
            "with long metallic fringe that fans out in a perfect circle around "
            "her body from centrifugal force, one cowboy boot planted, the other "
            "lifted, hair flying in an arc, arms outstretched, pure joy on her "
            "face laughing naturally, overhead mirror ball casting constellation "
            "patterns on the floor, warm tungsten practicals in background, "
            "slight motion blur on fringe tips but face sharp, shot from low "
            "angle looking up, 24mm wide angle, high speed flash freezing the "
            "movement, Studio 54 energy captured in a single frame"
        ),
    },

    # ── SCENE 4: NEON RODEO BAR ──
    {
        "name": "04-neon-rodeo-bar-lean",
        "prompt": (
            "Cinematic portrait, woman leaning back casually against a vintage "
            "wooden bar in a futuristic neon-lit rodeo saloon, wearing distressed "
            "denim jacket with silver studs and crystal embroidery over a metallic "
            "mesh top, oversized turquoise belt buckle catching light, leather "
            "chaps over sequined pants, one elbow on the bar, other hand holding "
            "a glowing cocktail, neon signs in deep magenta and electric blue "
            "behind her spelling alien script, amber bar lights warm on her face, "
            "old wooden bar contrasting with holographic elements, "
            "50mm f/1.8 natural light feeling, David LaChapelle color palette "
            "meets Tarantino western"
        ),
    },

    # ── SCENE 5: FIRE AND CHROME ──
    {
        "name": "05-fire-ring-silhouette",
        "prompt": (
            "Dramatic backlit silhouette, woman standing inside a ring of real "
            "fire on a dark stage, chrome cowboy hat and fringe jacket creating "
            "a recognizable silhouette, flames licking upward around her casting "
            "warm orange light on the edges of her figure, face partially "
            "illuminated by the fire glow revealing confident expression, "
            "sparks floating upward like stars, smoke creating atmosphere, "
            "the rest of the frame dark and moody, one hand on hip in a power "
            "pose, fire reflecting off chrome boot tips, "
            "shot on anamorphic lens creating oval bokeh from flames, "
            "theatrical dramatic lighting, Beyonce concert tour visual"
        ),
    },

    # ── SCENE 6: DESERT GOLDEN HOUR ──
    {
        "name": "06-desert-golden-hour-walk",
        "prompt": (
            "Cinematic wide shot, woman walking alone across cracked desert "
            "earth at golden hour, long shadow stretching behind her, wearing "
            "a flowing white silk duster coat that catches the wind like wings, "
            "custom cowboy hat with delicate gold chain detail, brown leather "
            "boots kicking up fine dust with each step, her silhouette framed "
            "against a massive orange sunset sky, the coat billowing naturally "
            "in the warm desert wind, distant mesa formations on the horizon, "
            "magic hour backlight creating a golden halo around her hair, "
            "earth tones warm palette, shot on medium format Hasselblad, "
            "cinematic aspect, Terrence Malick golden hour poetry"
        ),
    },

    # ── SCENE 7: BACKSTAGE VANITY ──
    {
        "name": "07-backstage-vanity-mirror",
        "prompt": (
            "Intimate backstage moment, woman sitting at a vintage Hollywood "
            "vanity mirror surrounded by warm Edison bulbs, applying chrome "
            "lip color, reflection visible in the mirror creating a double "
            "portrait, wearing an embellished rodeo shirt unbuttoned with "
            "rhinestone collar, hair in loose natural waves, makeup scattered "
            "on the vanity, a mirrored cowboy hat resting on the counter, "
            "the mood is quiet and personal before the show, warm incandescent "
            "lighting flattering on skin, soft focus background, "
            "50mm f/1.4 intimate documentary feel, Annie Leibovitz portrait "
            "quality, natural and unguarded emotional moment"
        ),
    },

    # ── SCENE 8: STROBE FREEZE ──
    {
        "name": "08-strobe-dance-freeze",
        "prompt": (
            "High energy dance photograph frozen by strobe light, woman "
            "mid-hair-whip with hair forming a perfect arc of motion, "
            "wearing a crystal-covered catsuit that catches every strobe flash "
            "like a human disco ball, thousands of tiny light reflections "
            "scattered across her body, one knee bent in a natural dance move, "
            "arms in fluid motion, expression of pure ecstasy and freedom, "
            "pitch black background making her the only source of light, "
            "sweat droplets visible frozen mid-air catching the strobe, "
            "high speed photography 1/8000 shutter, multiple strobe exposure "
            "creating slight ghosting effect, raw dance energy, "
            "concert photography meets high fashion editorial"
        ),
    },

    # ── SCENE 9: CHROME HORSE ──
    {
        "name": "09-chrome-horse-standing",
        "prompt": (
            "Epic fashion editorial, woman standing beside a life-size chrome "
            "mirror-finish horse sculpture in an empty white gallery space, "
            "wearing a custom all-white western suit with silver piping and "
            "crystal shoulder epaulettes, white cowboy hat with silver band, "
            "one hand resting on the chrome horse's neck, both reflected in "
            "the polished floor, the chrome horse distorting her reflection, "
            "single dramatic overhead spotlight creating hard shadows, "
            "minimalist composition enormous negative space, "
            "the contrast between organic woman and mechanical horse, "
            "shot on medium format 80mm, Nick Knight editorial aesthetic, "
            "hyperreal glossy fashion campaign image"
        ),
    },

    # ── SCENE 10: RAIN AND NEON ──
    {
        "name": "10-rain-neon-street",
        "prompt": (
            "Cinematic street portrait in heavy rain at night, woman walking "
            "down a neon-soaked alley, rain droplets visible as streaks in "
            "the colored light, wearing a long black leather trench coat with "
            "silver western embroidery, wet hair slicked back, cowboy hat "
            "tilted forward with rain running off the brim, neon reflections "
            "in puddles creating a mirror world beneath her feet, magenta and "
            "cyan neon signs creating a split-tone color palette on her face, "
            "completely unbothered by the downpour radiating quiet power, "
            "35mm lens slight wide angle including environment, "
            "Blade Runner meets rodeo queen, Wong Kar-wai color palette "
            "and romantic urban mood"
        ),
    },

    # ── SCENE 11: LASSO LIGHT TRAIL ──
    {
        "name": "11-lasso-light-trail",
        "prompt": (
            "Long exposure creative photograph, woman swinging a glowing "
            "neon lasso above her head creating a perfect circle of light, "
            "the light trail crisp and bright cyan against a dark twilight "
            "desert sky, her face illuminated by the lasso glow, wearing "
            "a fitted suede jacket with fringe and silver studs, "
            "high-waisted vintage denim, natural confident stance feet planted "
            "wide, stars beginning to appear in the deep blue sky behind, "
            "the spinning lasso creating concentric light rings, "
            "dust particles catching the glow, "
            "2 second exposure sharp subject motion trail on lasso, "
            "creative western photography, National Geographic meets "
            "fashion editorial"
        ),
    },

    # ── SCENE 12: VELVET THRONE ──
    {
        "name": "12-velvet-throne-power",
        "prompt": (
            "Regal portrait, woman seated on an ornate vintage velvet throne "
            "in deep burgundy, legs crossed confidently, wearing a custom "
            "black sequined western blazer with exaggerated shoulders and "
            "crystal lapels, matching high-waisted sequined pants, pointed "
            "chrome toe boots, one hand draped over the armrest with rings "
            "catching light, crown-like cowboy hat with jewel embellishments, "
            "dark atmospheric background with a single warm spotlight creating "
            "Rembrandt lighting on her face, rich jewel tone color palette "
            "burgundy gold black, "
            "medium format portrait 105mm f/2, "
            "Peter Lindbergh dramatic lighting meets western royalty, "
            "commanding presence editorial power portrait"
        ),
    },

    # ── SCENE 13: SUNRISE ROOFTOP ──
    {
        "name": "13-sunrise-rooftop-freedom",
        "prompt": (
            "Golden sunrise portrait, woman standing on a rooftop at dawn "
            "with city skyline behind her, arms slightly raised to the sides "
            "palms open in a gesture of freedom, wearing a sheer gold-mesh "
            "overlay dress that catches the first sunlight like liquid metal "
            "over a nude bodysuit, delicate gold chain cowboy hat, wind "
            "lifting the mesh fabric creating ethereal flowing movement, "
            "the sun directly behind her creating a full body halo effect, "
            "lens flare intentional and beautiful, warm orange pink sky "
            "gradient, city lights still twinkling below in blue tones, "
            "85mm f/1.4 sun flare, golden hour magic, "
            "aspirational editorial freedom and empowerment"
        ),
    },

    # ── SCENE 14: DOUBLE EXPOSURE ──
    {
        "name": "14-double-exposure-galaxy",
        "prompt": (
            "Creative double exposure portrait, woman's profile overlaid with "
            "a swirling galaxy nebula, stars and cosmic dust appearing to flow "
            "through her silhouette, the outline of a cowboy hat filled with "
            "constellation patterns, her eye visible and sharp amidst the cosmic "
            "imagery, silver and purple and deep blue color palette, "
            "the galaxy seems to originate from within her, cosmic energy "
            "radiating outward, fine detail in both the facial features and "
            "the nebula textures, dark background making the double exposure "
            "pop, artistic conceptual portrait, "
            "created in-camera with practical double exposure technique, "
            "fine art photography meets cosmic western mythology"
        ),
    },

    # ── SCENE 15: CONFETTI CELEBRATION ──
    {
        "name": "15-confetti-celebration-joy",
        "prompt": (
            "Explosive celebration photograph, woman laughing with pure joy "
            "as silver and gold confetti rains down around her, catching it "
            "in her hands, wearing a dazzling rhinestone-covered denim jumpsuit "
            "with western-cut collar, hair wild and free with confetti tangled "
            "in it, mouth open in a genuine laugh, eyes crinkled with happiness, "
            "warm spotlight from above making each confetti piece sparkle, "
            "dark background isolating the moment, confetti at various distances "
            "creating depth some sharp some bokeh, metallic streamers curling "
            "in air, peak moment of celebration, "
            "high speed photography freezing the confetti, 85mm f/1.4, "
            "pure authentic joy and glamour combined, magazine cover energy"
        ),
    },

    # ── SCENE 16: THE EXIT ──
    {
        "name": "16-exit-walking-away",
        "prompt": (
            "Cinematic closing shot, woman walking away from camera down a "
            "long corridor of warm amber light, her silhouette growing smaller, "
            "wearing the flowing white silk duster from earlier now with "
            "silver sequin trail catching the light behind her like stardust, "
            "cowboy hat visible in profile, the corridor lined with vintage "
            "theater bulbs creating a tunnel of warm light, her reflection "
            "visible in the polished floor stretching toward camera, "
            "the walk is confident unhurried powerful, one hand trailing "
            "along the wall, atmosphere of a final bow after an iconic "
            "performance, shot on 35mm with anamorphic flare, "
            "cinematic finale energy, the last frame of a legendary night"
        ),
    },
]


def generate_and_download(prompt_data: dict) -> dict:
    """Submit generation with Tania element, poll, download."""
    payload = {
        "prompt": prompt_data["prompt"],
        "negative_prompt": (
            "text, words, letters, logo, watermark, signature, "
            "blurry, out of focus, low quality, low resolution, "
            "cartoon, anime, illustration, painting, drawing, "
            "deformed, distorted, disfigured, bad anatomy, "
            "extra fingers, mutated hands, poorly drawn face, "
            "oversaturated, overexposed, flat lighting, "
            "stiff pose, mannequin, plastic skin, uncanny valley"
        ),
        "modelId": "b2614463-296c-462a-9586-aafdb8f00e36",  # Flux Dev
        "width": 832,   # 9:16 vertical for Reels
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
        return {"name": name, "error": f"No generation ID: {data}"}

    # Poll
    for attempt in range(60):
        time.sleep(3)
        try:
            poll = requests.get(f"{BASE}/generations/{gen_id}", headers=headers, timeout=30)
            pdata = poll.json()
            status = pdata.get("generations_by_pk", {}).get("status", "UNKNOWN")

            if status == "COMPLETE":
                images = pdata.get("generations_by_pk", {}).get("generated_images", [])
                if not images:
                    return {"name": name, "error": "Complete but no images", "gen_id": gen_id}

                img_url = images[0].get("url", "")
                img_data = requests.get(img_url, timeout=60).content
                filepath = OUTPUT_DIR / f"{name}.jpg"
                filepath.write_bytes(img_data)

                return {
                    "name": name,
                    "gen_id": gen_id,
                    "url": img_url,
                    "cost": cost,
                    "size_kb": len(img_data) // 1024,
                    "prompt_words": len(prompt_data["prompt"].split()),
                }

            elif status == "FAILED":
                return {"name": name, "error": "Generation failed", "gen_id": gen_id}

        except Exception as e:
            print(f"    Poll error ({attempt+1}): {e}")
            time.sleep(5)

    return {"name": name, "error": "Timeout", "gen_id": gen_id}


def main():
    print("=" * 70)
    print("  TANIA — COSMIC COWBOY DISCO QUEEN")
    print("  16 Scenes × Flux Dev × Tania Element")
    print("  Format: 832×1472 (9:16 Instagram Reels)")
    print("=" * 70)

    results = []
    total_cost = 0
    failures = 0

    for i, p in enumerate(PROMPTS):
        print(f"\n[{i+1:02d}/16] {p['name']}")
        print(f"  Words: {len(p['prompt'].split())}")

        result = generate_and_download(p)

        if "error" in result:
            print(f"  ERROR: {result['error']}")
            failures += 1
        else:
            print(f"  OK: {result['size_kb']} KB, {result['cost']} credits")
            total_cost += result.get("cost", 0)

        results.append(result)
        time.sleep(1)

    # Save manifest
    manifest = OUTPUT_DIR / "manifest.json"
    manifest.write_text(json.dumps(results, indent=2))

    print(f"\n{'=' * 70}")
    print(f"  COMPLETE: {16 - failures}/16 succeeded")
    print(f"  Total cost: {total_cost} credits")
    print(f"  Output: {OUTPUT_DIR}")
    print(f"{'=' * 70}")


if __name__ == "__main__":
    main()
