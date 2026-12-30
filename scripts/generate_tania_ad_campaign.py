"""
╔══════════════════════════════════════════════════════════════════════════════╗
║                                                                              ║
║   TANIA — FLEXIBLE AD CAMPAIGN TEMPLATE ENGINE                               ║
║   ════════════════════════════════════════════                                ║
║                                                                              ║
║   Modular production system for generating cinematic ad campaigns.           ║
║                                                                              ║
║   ARCHITECTURE:                                                              ║
║     Costumes (pluggable) × Scenes (composable) × Duration (flexible)        ║
║     + Quality Gate + Phoenix Repair + Upscale pipeline                       ║
║                                                                              ║
║   DEFAULT CAMPAIGN: "BORN FROM FIRE" — 10 seconds, 5 scenes, 3 looks        ║
║                                                                              ║
║   USAGE:                                                                     ║
║     python generate_tania_ad_campaign.py                    # full campaign  ║
║     python generate_tania_ad_campaign.py --scene 3          # single scene   ║
║     python generate_tania_ad_campaign.py --dry-run          # prompts only   ║
║     python generate_tania_ad_campaign.py --duration 30      # 30s version    ║
║     python generate_tania_ad_campaign.py --acts "I,III"     # pick acts      ║
║     python generate_tania_ad_campaign.py --costume frost    # single look    ║
║                                                                              ║
╚══════════════════════════════════════════════════════════════════════════════╝
"""

import argparse
import json
import time
import sys
import logging
import requests
from pathlib import Path
from datetime import datetime, timezone
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict, Any

# ── Project imports ──────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.image_pipeline.quality_gate import ImageQualityGate

# ── Configuration ────────────────────────────────────────────────────
API_KEY = "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1"
BASE = "https://cloud.leonardo.ai/api/rest/v1"
OUTPUT_BASE = Path(__file__).resolve().parent.parent / "output"

TANIA_ELEMENT_ID = 194685
ELEMENT_WEIGHT = 0.68
GALAXY_REF_ID = "41b3daec-fc1c-4d1b-8e97-b64b5a6bc004"
MODEL_FLUX_DEV = "b2614463-296c-462a-9586-aafdb8f00e36"
MODEL_PHOENIX = "de7d3faf-762f-48e0-b3b7-9d0ac3a3fcf3"

headers = {
    "accept": "application/json",
    "content-type": "application/json",
    "authorization": f"Bearer {API_KEY}",
}

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(message)s")
log = logging.getLogger("tania-campaign")

ULTRA_NEGATIVE = (
    "worst quality, low quality, blurry, pixelated, jpeg artifacts, "
    "deformed face, asymmetrical face, bad eyes, bad lips, plastic skin, "
    "bad hands, extra fingers, missing fingers, fused fingers, "
    "twisted hands, extra limbs, duplicate arms, "
    "distorted gun, bent gun, melted gun, small gun, toy weapon, "
    "nudity, nipples, explicit, nsfw, "
    "cartoon, anime, illustration, 3d render, cgi look, "
    "watermark, text, logo, signature, "
    "boring outfits, plain black dresses, men in scene, "
    "bad anatomy, mutation, bad proportions"
)


# ══════════════════════════════════════════════════════════════════════
# COSTUME SYSTEM — Pluggable looks with full direction
# ══════════════════════════════════════════════════════════════════════

@dataclass
class Costume:
    """A complete character look: outfit + makeup + hair + nails."""
    name: str
    code: str               # Short identifier: "frost", "desert", "supernova"
    mood: str               # Emotional direction
    color_palette: str      # Color world
    lighting: str           # Lighting direction
    description: str        # Full prompt-ready character description

    # Detailed breakdown for reference/documentation
    outfit: str = ""
    makeup: str = ""
    hair: str = ""
    nails: str = ""
    accessories: str = ""


# ── COSTUME LIBRARY ──────────────────────────────────────────────────

COSTUMES = {
    "frost": Costume(
        name="FROST QUEEN",
        code="frost",
        mood="Cold. Controlled. Dangerous beauty. Absolute precision.",
        color_palette="Silver, ice blue, white, platinum, crystalline",
        lighting="Hard blue-white from above, cold side light, ice refraction",
        outfit=(
            "Floor-length liquid silver gown with crystalline shoulder armor, "
            "ice-blue Swarovski crystals cascading down bodice like frozen water, "
            "chrome stiletto ankle boots with ice-blue soles"
        ),
        makeup=(
            "Porcelain skin with blue-undertone highlight on cheekbones, "
            "frosted lavender lips with silver micro-glitter center, "
            "icy silver smoky eye with white inner corner, "
            "crystalline false lashes with tiny silver beads at tips, "
            "silver-highlighted brows"
        ),
        hair=(
            "Platinum blonde blowout, ruler-straight, falling past shoulders, "
            "side-parted, tucked behind one ear to reveal crystal earring, "
            "hair catching light like fiber optic strands"
        ),
        nails="Chrome mirror finish, almond shape",
        accessories=(
            "Translucent frost-white cowboy hat with platinum chain band, "
            "platinum chain choker and layered silver pendants, "
            "elbow-length silver mesh gloves"
        ),
        description=(
            "a stunning blonde woman with ruler-straight platinum blonde hair "
            "falling past her shoulders side-parted, wearing a translucent "
            "frost-white cowboy hat with platinum chain band, frosted lavender "
            "lips with silver glitter, icy silver smoky eye makeup with white "
            "inner corner highlight, crystalline false lashes with tiny silver "
            "beads at tips, porcelain skin with blue-undertone highlight on "
            "cheekbones, silver-highlighted brows, platinum chain choker and "
            "layered silver pendants, elbow-length silver mesh gloves, "
            "floor-length liquid silver gown with crystalline shoulder armor "
            "and ice-blue Swarovski crystals cascading down the bodice, "
            "chrome stiletto ankle boots"
        ),
    ),

    "desert": Costume(
        name="DESERT REBEL",
        code="desert",
        mood="Free. Wild. Dangerous. Untamed beauty. Warrior spirit.",
        color_palette="Gold, terracotta, turquoise, amber, raw earth, copper",
        lighting="Golden hour sun, warm side light, dust particles glowing",
        outfit=(
            "Rhinestone-studded burnt sienna leather corset, "
            "raw-edge denim cutoff shorts with turquoise concho belt, "
            "fringed suede vest over bare shoulders, "
            "knee-high distressed cognac leather boots with silver spurs"
        ),
        makeup=(
            "Sun-kissed bronze skin with golden highlight across nose and cheeks, "
            "deep terracotta matte lips with gold shimmer overlay, "
            "warm copper smoky eye with smudged dark liner, "
            "gold dust scattered across temples and brow bone, "
            "two thin gold war paint lines under each eye"
        ),
        hair=(
            "Wild textured beach waves windblown, honey-caramel highlights, "
            "loose tendrils framing face, volume at crown, "
            "small braids woven with gold thread and turquoise beads"
        ),
        nails="Matte terracotta with gold foil accent on ring fingers",
        accessories=(
            "Oversized matte black cowboy hat with rattlesnake band and "
            "single eagle feather, stacked turquoise and silver bangles "
            "up both forearms"
        ),
        description=(
            "a beautiful sun-kissed blonde woman with wild textured beach waves "
            "and honey-caramel highlights, small braids woven with gold thread "
            "and turquoise beads, loose tendrils framing her face, wearing an "
            "oversized matte black cowboy hat with rattlesnake band and single "
            "eagle feather, deep terracotta matte lips with gold shimmer, warm "
            "copper smoky eye with smudged dark liner, gold dust scattered "
            "across temples, two thin gold war paint lines under each eye, "
            "golden bronze skin, rhinestone-studded burnt sienna leather corset "
            "over fringed suede vest on bare shoulders, raw-edge denim shorts "
            "with turquoise concho belt, stacked turquoise and silver bangles "
            "up both forearms, knee-high distressed cognac leather boots with "
            "silver spurs"
        ),
    ),

    "supernova": Costume(
        name="SUPERNOVA GODDESS",
        code="supernova",
        mood="UNSTOPPABLE. Euphoric. Maximum power. The climax.",
        color_palette="Crimson, fire orange, gold, hot white, deep red",
        lighting="Warm golden floods, fire light, disco balls, red lasers",
        outfit=(
            "Custom crimson bodysuit covered in thousands of fire-orange and "
            "gold sequins that shift color with movement, dramatic floor-length "
            "cape of sheer black tulle with hand-sewn gold and red crystal "
            "constellations, thigh-high patent red boots with gold stiletto heels"
        ),
        makeup=(
            "Luminous warm gold skin lit from within, true crimson red "
            "vinyl-finish lips overlined slightly, dramatic fire gradient "
            "eye makeup from inner gold to outer deep red with razor-sharp wings, "
            "ruby-red crystal false lashes, gold leaf fragments pressed along "
            "jawline and temples, warm coral blush high on cheekbones"
        ),
        hair=(
            "Voluminous old-Hollywood barrel curls bouncing, rich golden blonde "
            "with copper lowlights, side-swept over one shoulder for asymmetric "
            "drama, volume and height at the crown, editorial scale"
        ),
        nails="Long stiletto, crimson base with gold flame airbrushed tips",
        accessories=(
            "Black cowboy hat wrapped in orange-to-red gradient crystals "
            "creating living flame effect, massive gold chain harness over "
            "bodysuit, chrome revolvers in custom gold holsters at both hips"
        ),
        description=(
            "a breathtaking blonde woman with voluminous old-Hollywood barrel "
            "curls in rich golden blonde with copper lowlights, side-swept over "
            "one shoulder, dramatic volume at the crown, wearing a black cowboy "
            "hat covered in orange-to-red gradient crystals creating a living "
            "flame effect, true crimson vinyl-finish lips overlined slightly, "
            "dramatic fire-gradient eye makeup from inner gold to outer deep "
            "red with razor-sharp wings, ruby-red crystal false lashes, gold "
            "leaf fragments pressed along jawline and temples, luminous warm "
            "gold skin lit from within, custom crimson bodysuit covered in "
            "thousands of fire-orange and gold sequins, dramatic floor-length "
            "sheer black tulle cape with hand-sewn gold and red crystal "
            "constellations, massive gold chain harness, thigh-high patent red "
            "boots with gold stiletto heels"
        ),
    ),

    "midnight": Costume(
        name="MIDNIGHT VELVET",
        code="midnight",
        mood="Mysterious. Seductive. Shadowy elegance. Whispered power.",
        color_palette="Deep midnight blue, black, electric violet, silver stars",
        lighting="Cool moonlight, violet neon accents, starfield projections",
        outfit=(
            "Midnight blue velvet catsuit with thousands of tiny silver "
            "crystals sewn in constellation patterns across the entire surface, "
            "sheer black opera gloves, platform chrome boots with violet LED soles"
        ),
        makeup=(
            "Flawless matte skin with cool undertones, deep plum lips with "
            "subtle metallic sheen, dramatic midnight blue and electric violet "
            "smoky eye blended to perfection, silver star-shaped glitter "
            "fragments along outer corners, jet-black volumized lashes, "
            "highlighted cheekbones catching moonlight"
        ),
        hair=(
            "Sleek high ponytail pulled tight at crown, the tail falling in "
            "loose polished waves past shoulders, dark root shadow fading to "
            "icy platinum at the tips"
        ),
        nails="Stiletto, midnight blue with holographic star decals",
        accessories=(
            "Slim black cowboy hat with silver star studs and crescent moon "
            "pin, layered thin silver chains at throat, silver ear cuff with "
            "dangling star charm"
        ),
        description=(
            "a striking blonde woman with a sleek high ponytail pulled tight "
            "at the crown falling in loose polished waves with dark root shadow "
            "fading to icy platinum tips, wearing a slim black cowboy hat with "
            "silver star studs and crescent moon pin, deep plum lips with "
            "metallic sheen, dramatic midnight blue and electric violet smoky "
            "eye blended to perfection with silver star glitter fragments at "
            "outer corners, cool-toned flawless matte skin, layered thin silver "
            "chains at throat with silver ear cuff, midnight blue velvet catsuit "
            "with thousands of tiny silver crystals in constellation patterns, "
            "sheer black opera gloves, platform chrome boots with violet LED soles"
        ),
    ),

    "tropical": Costume(
        name="TROPICAL SIREN",
        code="tropical",
        mood="Sensual. Exotic. Magnetic. Summer heat radiating.",
        color_palette="Hot pink, electric coral, tropical green, gold, white",
        lighting="Warm sunset amber, neon pink accents, fairy lights",
        outfit=(
            "White crochet crop top with gold shell details, flowing sheer "
            "tropical-print maxi skirt slit to the hip in hot pink hibiscus "
            "pattern, barefoot with gold anklet chains and toe rings"
        ),
        makeup=(
            "Sun-drenched golden-bronze glow with dewy finish, electric coral "
            "lip gloss catching every light, soft pink and coral blended eye "
            "with gold shimmer on lids, sun-kissed freckles across nose and "
            "cheeks, brushed-up fluffy brows"
        ),
        hair=(
            "Wet-look tousled waves as if fresh from the ocean, pushed back "
            "off the face, tucked behind ears showing gold hoop earrings, "
            "natural beachy texture with salt-spray matte finish"
        ),
        nails="Short rounded, hot coral with white accent tips",
        accessories=(
            "White straw cowboy hat with pink silk scarf band, stacked gold "
            "bangles, multiple thin gold body chains across bare waist, "
            "oversized gold hoop earrings"
        ),
        description=(
            "a gorgeous sun-drenched blonde woman with wet-look tousled waves "
            "pushed back off her face, wearing a white straw cowboy hat with "
            "pink silk scarf band, electric coral lip gloss, soft pink and "
            "coral blended eye with gold shimmer on lids, sun-kissed freckles "
            "across nose, golden-bronze dewy skin, white crochet crop top "
            "with gold shell details and flowing sheer tropical-print maxi "
            "skirt slit to the hip in hot pink hibiscus pattern, stacked gold "
            "bangles and thin gold body chains across bare waist, oversized "
            "gold hoop earrings, barefoot with gold anklet chains"
        ),
    ),

    "neon": Costume(
        name="NEON OUTLAW",
        code="neon",
        mood="Electric. Rebellious. Underground rave meets rodeo.",
        color_palette="Neon green, hot magenta, electric blue, black, chrome",
        lighting="UV blacklight, neon tube light, strobe flashes",
        outfit=(
            "Cropped black leather biker jacket with neon green paint "
            "splatters and chrome studs, neon magenta latex mini skirt, "
            "fishnet tights with neon thread woven through, platform "
            "combat boots with chrome buckles and neon green laces"
        ),
        makeup=(
            "Matte porcelain skin under UV, neon magenta lip with sharp "
            "cupid's bow, graphic neon green liner extending past temples, "
            "electric blue inner corner highlight, UV-reactive glitter "
            "dusted across cheekbones and nose bridge"
        ),
        hair=(
            "Messy choppy bob at chin length, platinum with hidden neon "
            "green underlayer visible when she moves, piece-y texture, "
            "deliberately imperfect and raw"
        ),
        nails="Coffin shape, matte black with neon green drip art",
        accessories=(
            "Chrome cowboy hat with neon green LED strip along brim edge, "
            "chunky chain choker with padlock pendant, neon wristbands, "
            "chrome industrial earrings"
        ),
        description=(
            "a fierce blonde woman with a messy choppy platinum bob at chin "
            "length with hidden neon green underlayer, wearing a chrome cowboy "
            "hat with neon green LED strip along the brim edge, neon magenta "
            "lip with sharp cupid's bow, graphic neon green eyeliner extending "
            "past temples, electric blue inner corner highlight, UV-reactive "
            "glitter on cheekbones, cropped black leather biker jacket with "
            "neon green paint splatters and chrome studs, neon magenta latex "
            "mini skirt, fishnet tights with neon thread, platform combat "
            "boots with chrome buckles and neon green laces, chunky chain "
            "choker with padlock pendant"
        ),
    ),
}


# ══════════════════════════════════════════════════════════════════════
# SCENE TEMPLATES — Composable building blocks
# ══════════════════════════════════════════════════════════════════════

@dataclass
class Scene:
    """A single scene in the ad."""
    name: str
    act: str                    # Roman numeral: "I", "II", "III"
    costume_code: str           # Key into COSTUMES dict
    shot_type: str              # "ECU", "CU", "MS", "FS", "WIDE", "OVERHEAD"
    direction: str              # Director's written instructions
    scene_prompt: str           # The scene-specific part (combined with costume)
    video_prompt: str = ""      # Motion prompt for Phase 4 video
    props: str = ""             # Additional props for this scene
    environment: str = ""       # Location/set description
    camera: str = "ARRI Alexa 65"
    lens: str = "50mm f/1.4"


def build_full_prompt(scene: Scene, costume: Costume) -> str:
    """Combine costume description + scene direction into final prompt."""
    return f"{scene.shot_type} cinematic photograph, {costume.description}, {scene.scene_prompt}"


# ══════════════════════════════════════════════════════════════════════
# CAMPAIGN: "BORN FROM FIRE" — Default 10-second, 5-scene version
# ══════════════════════════════════════════════════════════════════════

CAMPAIGN_BORN_FROM_FIRE_10S = {
    "name": "BORN FROM FIRE",
    "duration_seconds": 10,
    "logline": (
        "A woman forged in cosmic fire walks through three worlds — "
        "ice, earth, and flame — transforming with each threshold."
    ),
    "narrative_arc": "Cold precision → wild freedom → unstoppable power",
    "music_direction": (
        "Bass-heavy atmospheric intro (0-3s) → driving western beat drop (3-6s) "
        "→ full disco explosion (6-10s)"
    ),
    "scenes": [
        # ── SCENE 1: THE AWAKENING (0–2s) — Frost Queen ──
        Scene(
            name="sc01-frost-awakening",
            act="I",
            costume_code="frost",
            shot_type="Extreme closeup",
            direction=(
                "Her eyes open in pure darkness. Ice-blue irises catch a single "
                "shaft of cold light. Frost crystals on her lashes. Breath "
                "visible as cold vapor. Pure mystery."
            ),
            scene_prompt=(
                "only her eyes and upper face visible emerging from pure "
                "black darkness, one shaft of cold blue-white light cutting "
                "across her ice-blue irises, individual frost crystals forming "
                "on her crystalline false lashes, the tiny silver beads on "
                "lash tips catching light like frozen dewdrops, her breath "
                "visible as delicate cold vapor, microscopic ice particles "
                "suspended in the air like frozen snow, extreme detail on "
                "skin texture and individual lash fibers, the background pure "
                "black void with faint suspended blue particles, cold clinical "
                "precision, Vogue beauty editorial"
            ),
            video_prompt=(
                "Eyes slowly opening revealing ice-blue irises, frost crystals "
                "forming on lashes, cold breath vapor drifting, suspended "
                "ice particles beginning to drift, single light shaft intensifying"
            ),
            camera="ARRI Alexa 65",
            lens="100mm macro f/2.0",
        ),

        # ── SCENE 2: THE THRONE (2–4s) — Frost Queen ──
        Scene(
            name="sc02-frost-throne",
            act="I",
            costume_code="frost",
            shot_type="Wide",
            direction=(
                "Pull back to reveal her seated on a massive ice throne in "
                "an ice cathedral. Silver gown pools on frozen floor. Chrome "
                "revolver on armrest. Five women in white kneel below."
            ),
            scene_prompt=(
                "seated regally on a massive throne carved from a single block "
                "of translucent blue ice in a vast ice cavern with giant ice "
                "pillars rising behind her refracting prismatic light, her "
                "floor-length liquid silver gown pooling on the frozen floor, "
                "a HUGE perfectly straight chrome revolver resting on the ice "
                "throne armrest, five beautiful women in long white sequined "
                "gowns with silver cowboy hats kneeling at the base of ice "
                "steps, thousands of tiny ice crystals suspended like stars "
                "overhead, frost vapor rising from floor, epic scale, "
                "Game of Thrones meets Helmut Newton"
            ),
            video_prompt=(
                "Slow pullback revealing ice throne room, frost vapor rising, "
                "ice crystals drifting, women raising heads, light refracting"
            ),
            props="HUGE chrome revolver on throne armrest, five kneeling women",
            environment="Ice cathedral with massive ice pillars and crystal ceiling",
            lens="24mm anamorphic",
        ),

        # ── SCENE 3: DESERT IGNITION (4–6s) — Transition to Desert ──
        Scene(
            name="sc03-desert-ignition",
            act="I→II",
            costume_code="desert",
            shot_type="Epic wide",
            direction=(
                "She walks out of a parting sandstorm in full desert rebel look. "
                "Wild hair whips in wind. Suede fringe flies. Behind her, the "
                "sandstorm forms the shape of two massive golden wings."
            ),
            scene_prompt=(
                "walking powerfully out of a massive parting sandstorm in a "
                "vast desert landscape, the sand curtains parting like biblical "
                "waters, her wild textured beach waves whipping dramatically, "
                "fringed suede vest flying, sand particles glowing like liquid "
                "gold in the low sun, behind her the sandstorm forming two "
                "enormous golden wings extending fifty feet on each side, "
                "cracked dry earth in warm terracotta, golden hour light "
                "wrapping around every edge, Dune meets Beyonce Cowboy Carter"
            ),
            video_prompt=(
                "Sandstorm parting to reveal her walking forward, hair whipping, "
                "fringe flying, golden sand swirling, wing-shaped clouds forming "
                "behind her, dramatic desert wind"
            ),
            environment="Vast desert with cracked earth and distant red rock formations",
            lens="24mm ultra wide",
        ),

        # ── SCENE 4: DUAL REVOLVERS (6–8s) — Supernova ──
        Scene(
            name="sc04-supernova-revolvers",
            act="III",
            costume_code="supernova",
            shot_type="Medium",
            direction=(
                "She draws both chrome revolvers and crosses them at her chest "
                "in an X. Slight knowing smile. Eight women in red and gold "
                "fan out behind her in V-formation. THE iconic poster shot."
            ),
            scene_prompt=(
                "holding two HUGE perfectly straight chrome revolvers crossed "
                "at her chest in an X formation with correct five-finger grips, "
                "barrels pointing upward, a slight knowing confident smile on "
                "her crimson vinyl lips, chrome surfaces reflecting disco ball "
                "and red laser beams, eight beautiful women in matching red and "
                "gold sequined outfits with black cowboy hats in V-formation "
                "behind her, gold confetti falling through red and amber stage "
                "lighting, iconic poster composition, THE defining campaign image"
            ),
            video_prompt=(
                "Drawing dual revolvers slow motion, crossing at chest, chrome "
                "reflecting disco lights, women forming V, gold confetti falling"
            ),
            props="Two chrome revolvers, gold confetti, disco balls",
            environment="Grand nightclub with gold columns and red laser beams",
            lens="50mm f/1.4",
        ),

        # ── SCENE 5: BUBBLE SUPERNOVA (8–10s) — Final Frame ──
        Scene(
            name="sc05-supernova-finale",
            act="III",
            costume_code="supernova",
            shot_type="Intimate beauty closeup",
            direction=(
                "Her face perfectly still amidst chaos. Fire-colored soap "
                "bubbles float past in slow motion. Gold confetti falls like "
                "snow. The slightest smile. Eyes into camera. One large bubble "
                "in foreground contains a swirling fire galaxy. FADE TO BLACK."
            ),
            scene_prompt=(
                "extreme closeup of her face perfectly still and serene amidst "
                "beautiful chaos, dozens of fire-colored iridescent soap bubbles "
                "floating past in slow motion at various depths, gold confetti "
                "falling like warm snow, her true crimson vinyl lips curved into "
                "the slightest knowing smile, dramatic fire-gradient eyes looking "
                "directly into camera with supreme confidence, ruby-red crystal "
                "lashes and gold leaf fragments on temples glowing, voluminous "
                "golden barrel curls framing her face like a halo, one large "
                "soap bubble near her face containing a swirling fire galaxy, "
                "warm golden bokeh of disco lights, the final frame that lingers "
                "in memory, beauty that stops time"
            ),
            video_prompt=(
                "Slow orbit around serene face, soap bubbles floating in slow "
                "motion, gold confetti drifting, her slight smile, calm amidst "
                "chaos, one large bubble drifting close, fade to warm black"
            ),
            lens="100mm f/1.2",
        ),
    ],
}


# ══════════════════════════════════════════════════════════════════════
# EXTENDED SCENE LIBRARY — Mix and match for longer campaigns
# ══════════════════════════════════════════════════════════════════════

EXTRA_SCENES = {
    "frost_walk": Scene(
        name="frost-mirror-walk",
        act="I",
        costume_code="frost",
        shot_type="Low angle tracking",
        direction="She walks through a frozen corridor of mirrors toward camera.",
        scene_prompt=(
            "walking powerfully toward camera through a frozen corridor lined "
            "with floor-to-ceiling ice mirrors reflecting her infinitely, "
            "silver gown trailing three feet behind on cracked ice floor, "
            "ice fracture patterns spreading from each chrome stiletto step, "
            "holding a HUGE chrome revolver at her side barrel down with "
            "correct five-finger grip through silver mesh gloves, perfectly "
            "calm expression like a glacier, frost particles in the air"
        ),
        video_prompt="Walking through ice mirrors, gown trailing, ice cracking",
        lens="35mm ground level",
    ),

    "frost_thaw": Scene(
        name="frost-thaw-transition",
        act="I→II",
        costume_code="frost",
        shot_type="Medium",
        direction="She fires the revolver. Golden heat erupts. Ice world shatters.",
        scene_prompt=(
            "raising a HUGE chrome revolver with correct five-finger grip and "
            "firing upward, warm golden light erupting from the barrel instead "
            "of a bullet, ice world cracking with warm amber light flooding "
            "through fractures, her silver gown dissolving into golden sand "
            "particles at the hem, hair tips curling and warming to honey-gold, "
            "half the frame cold blue half warm gold, dual temperature split, "
            "surreal transitional energy"
        ),
        video_prompt="Revolver fires golden blast, ice shattering, costume transforming",
        lens="50mm f/1.4",
    ),

    "desert_horse": Scene(
        name="desert-chrome-horse",
        act="II",
        costume_code="desert",
        shot_type="Dynamic tracking",
        direction="She rides a chrome mirror horse at full gallop with a golden lasso.",
        scene_prompt=(
            "riding a life-size chrome mirror horse at full gallop across "
            "cracked desert, body fluid leaning forward, braids with gold "
            "thread streaming behind, holding a lasso of pure golden light "
            "energy twirling above her head, three women on white horses in "
            "V-formation behind in turquoise sequined outfits, dust clouds "
            "from chrome hooves, motion blur on horses but sharp on face, "
            "western action cinematography"
        ),
        video_prompt="Galloping chrome horse, dust billowing, golden lasso spinning",
        lens="85mm from moving vehicle",
    ),

    "desert_campfire": Scene(
        name="desert-campfire-circle",
        act="II",
        costume_code="desert",
        shot_type="Overhead bird's eye",
        direction="She sits at the center of a circle of women around a campfire under stars.",
        scene_prompt=(
            "sitting cross-legged at the center of a perfect circle of six "
            "beautiful women around a blazing campfire under a spectacular "
            "Milky Way sky, warm orange firelight on her bronze skin, gold "
            "war paint glowing, turquoise concho belt catching amber, dozens "
            "of soap bubbles floating between them reflecting fire amber and "
            "starlight blue, geometric composition, ritual energy"
        ),
        video_prompt="Slow overhead rotation, flames flickering, bubbles drifting upward",
        lens="drone overhead",
    ),

    "supernova_entrance": Scene(
        name="supernova-grand-entrance",
        act="III",
        costume_code="supernova",
        shot_type="Low angle full body",
        direction="She stands atop a grand staircase in a massive nightclub. Cape billows.",
        scene_prompt=(
            "standing at the top of a grand sweeping staircase in a massive "
            "opulent nightclub, thousands of fire-orange and gold sequins "
            "shimmering, black tulle cape billowing behind like dark wings "
            "with crystal constellations twinkling, two chrome revolvers in "
            "gold holsters, a hundred dancers below looking up in awe, red "
            "and gold lasers cutting through smoke, giant disco balls overhead, "
            "baroque architecture with gold columns, the most powerful entrance"
        ),
        video_prompt="Slow motion staircase descent, cape billowing, sequins shimmering",
        lens="24mm from ground level",
    ),

    "supernova_fire_bubbles": Scene(
        name="supernova-bubble-explosion",
        act="III",
        costume_code="supernova",
        shot_type="Spectacular wide",
        direction="Both revolvers fire simultaneously — explosions of fire-colored bubbles.",
        scene_prompt=(
            "firing both HUGE chrome revolvers simultaneously upward, massive "
            "explosions of fire-colored iridescent soap bubbles erupting from "
            "barrels, inside each bubble a tiny galaxy made of fire in orange "
            "gold and crimson, hundreds of bubbles expanding filling the entire "
            "nightclub, champagne spray mixing with bubble reflections, gold "
            "confetti erupting, eight women with hands raised in euphoric joy, "
            "disco balls casting fractured golden light, absolute peak spectacle"
        ),
        video_prompt="Dual revolvers firing bubble explosions, champagne, confetti, frenzy",
        lens="24mm ultra wide",
    ),

    # ── Midnight costume scenes ──
    "midnight_rooftop": Scene(
        name="midnight-rooftop-silhouette",
        act="II",
        costume_code="midnight",
        shot_type="Wide silhouette",
        direction="She stands on a rooftop edge overlooking a neon cityscape at midnight.",
        scene_prompt=(
            "standing on the edge of a luxury rooftop overlooking a vast neon "
            "cityscape at midnight, her velvet catsuit constellation crystals "
            "mirroring the city lights below, wind catching her platinum-tipped "
            "ponytail, crescent moon pin on her hat catching moonlight, violet "
            "neon signs from below casting electric purple rim light on her "
            "silhouette, the city stretching to the horizon, contemplative power"
        ),
        video_prompt="Wind in hair, city lights twinkling below, neon flickering",
        lens="35mm f/2",
    ),

    # ── Tropical costume scenes ──
    "tropical_sunset_invite": Scene(
        name="tropical-sunset-invitation",
        act="II",
        costume_code="tropical",
        shot_type="Medium portrait",
        direction="She extends one hand toward camera at a sunset beach club, inviting you.",
        scene_prompt=(
            "at a luxury Marbella beach club at golden hour, one hand extended "
            "toward camera as if inviting you to join, warm smile with perfect "
            "teeth, the Mediterranean Sea glowing amber and pink behind her, "
            "palm trees silhouetted, fairy lights creating warm bokeh overhead, "
            "white VIP cabanas in background, golden hour light wrapping around "
            "her body, the image that makes every woman want to be there"
        ),
        video_prompt="Hand reaching toward camera, sunset light, fairy lights twinkling",
        lens="85mm f/1.4",
    ),

    "tropical_pool": Scene(
        name="tropical-pool-queen",
        act="II",
        costume_code="tropical",
        shot_type="Medium",
        direction="Standing at an infinity pool edge overlooking the Mediterranean.",
        scene_prompt=(
            "standing at the edge of an infinity pool overlooking the "
            "Mediterranean at a luxury villa, her sheer tropical-print skirt "
            "flowing in the warm breeze, holding a champagne flute catching "
            "sunlight, water droplets glistening on golden-bronze skin, the "
            "pool reflecting turquoise and gold, white daybeds and tropical "
            "flowers in soft focus, late afternoon Spanish sun, aspirational "
            "luxury lifestyle"
        ),
        video_prompt="Breeze in skirt, pool water rippling, champagne bubbles rising",
        lens="70mm f/2",
    ),

    # ── Neon costume scenes ──
    "neon_underground": Scene(
        name="neon-underground-entrance",
        act="II",
        costume_code="neon",
        shot_type="Full body",
        direction="She pushes through chrome chains into a UV-lit underground club.",
        scene_prompt=(
            "pushing through a curtain of hanging chrome chains into a smoky "
            "underground rave, UV blacklight making the neon green paint "
            "splatters on her jacket glow electric, the neon magenta latex "
            "skirt luminous under blacklight, UV-reactive glitter on her "
            "cheekbones blazing, the neon green LED strip on her cowboy hat "
            "brim cutting through the dark, strobe lights freezing motion, "
            "smoke machines and laser grid behind, punk energy"
        ),
        video_prompt="Pushing through chrome chains, UV glowing, strobes flashing",
        lens="35mm f/1.4",
    ),
}


# ══════════════════════════════════════════════════════════════════════
# CAMPAIGN BUILDER — Compose any campaign from parts
# ══════════════════════════════════════════════════════════════════════

def build_campaign(
    name: str = "BORN FROM FIRE",
    duration: int = 10,
    scenes: Optional[List[Scene]] = None,
    acts_filter: Optional[List[str]] = None,
    costume_filter: Optional[str] = None,
) -> dict:
    """
    Build a campaign config from scenes.

    Args:
        name: Campaign name
        duration: Total seconds
        scenes: Custom scene list (uses default if None)
        acts_filter: Only include these acts ["I", "II", "III"]
        costume_filter: Only include scenes with this costume code
    """
    if scenes is None:
        scenes = CAMPAIGN_BORN_FROM_FIRE_10S["scenes"]

    # Apply filters
    if acts_filter:
        scenes = [s for s in scenes if any(a in s.act for a in acts_filter)]
    if costume_filter:
        scenes = [s for s in scenes if s.costume_code == costume_filter]

    if not scenes:
        raise ValueError("No scenes match the given filters")

    # Calculate timing
    time_per_scene = duration / len(scenes)
    for i, scene in enumerate(scenes):
        start = i * time_per_scene
        end = (i + 1) * time_per_scene
        scene._timing = f"{start:.1f}-{end:.1f}s"

    return {
        "name": name,
        "duration_seconds": duration,
        "scene_count": len(scenes),
        "costumes_used": list(set(s.costume_code for s in scenes)),
        "scenes": scenes,
    }


# ══════════════════════════════════════════════════════════════════════
# GENERATION ENGINE — Quality-gated pipeline
# ══════════════════════════════════════════════════════════════════════

quality_gate = ImageQualityGate()


def submit_generation(
    prompt: str,
    num_images: int = 4,
    width: int = 832,
    height: int = 1472,
    use_style_ref: bool = True,
) -> str:
    """Submit generation to Leonardo AI. Returns generation_id."""
    payload = {
        "prompt": prompt,
        "modelId": MODEL_FLUX_DEV,
        "width": width,
        "height": height,
        "num_images": num_images,
        "alchemy": True,
        "public": False,
        "userElements": [
            {"userLoraId": TANIA_ELEMENT_ID, "weight": ELEMENT_WEIGHT}
        ],
    }

    if use_style_ref:
        payload["controlnets"] = [{
            "initImageId": GALAXY_REF_ID,
            "initImageType": "GENERATED",
            "preprocessorId": 299,
            "strengthType": "Low",
        }]

    resp = requests.post(f"{BASE}/generations", headers=headers, json=payload, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    gen_id = data["sdGenerationJob"]["generationId"]
    cost = data["sdGenerationJob"].get("apiCreditCost", "?")
    log.info("  Submitted → gen_id=%s (cost=%s credits)", gen_id, cost)
    return gen_id


def poll_generation(gen_id: str, max_attempts: int = 60) -> list:
    """Poll until complete. Returns image data list."""
    for attempt in range(max_attempts):
        time.sleep(min(3.0 * (1.2 ** attempt), 10))
        resp = requests.get(f"{BASE}/generations/{gen_id}", headers=headers, timeout=15)
        resp.raise_for_status()
        gen = resp.json().get("generations_by_pk", {})
        status = gen.get("status", "")
        if status == "COMPLETE":
            images = gen.get("generated_images", [])
            log.info("  Complete: %d images", len(images))
            return images
        elif status == "FAILED":
            log.error("  FAILED: %s", gen.get("failReason", "unknown"))
            return []
    log.error("  Timed out")
    return []


def download_image(url: str, image_id: str, out_dir: Path) -> str:
    """Download image, return path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    resp = requests.get(url, timeout=60)
    resp.raise_for_status()
    path = out_dir / f"{image_id}.png"
    path.write_bytes(resp.content)
    return str(path)


def quality_select(images: list, out_dir: Path) -> tuple:
    """Run quality gate on all candidates. Returns (image_data, path, verdict) or Nones."""
    best_score = -1.0
    best = (None, None, None)

    for i, img in enumerate(images):
        url = img.get("url", "")
        iid = img.get("id", "")
        if not url:
            continue
        path = download_image(url, iid, out_dir)
        verdict = quality_gate.evaluate(path)
        log.info("  [%d/%d] score=%.3f pass=%s%s",
                 i+1, len(images), verdict.composite_score, verdict.should_upscale,
                 f" — {verdict.rejection_reason}" if not verdict.should_upscale else "")
        if verdict.should_upscale and verdict.composite_score > best_score:
            best_score = verdict.composite_score
            best = (img, path, verdict)
    return best


def attempt_repair(source_id: str, prompt: str, out_dir: Path) -> tuple:
    """Phoenix repair fallback. Returns (image_data, path, verdict) or Nones."""
    log.info("  Attempting Phoenix repair...")
    payload = {
        "prompt": prompt[:500],
        "negative_prompt": ULTRA_NEGATIVE,
        "modelId": MODEL_PHOENIX,
        "width": 832,
        "height": 1472,
        "num_images": 4,
        "alchemy": True,
        "public": False,
        "init_generation_image_id": source_id,
        "init_strength": 0.42,
    }
    try:
        resp = requests.post(f"{BASE}/generations", headers=headers, json=payload, timeout=30)
        resp.raise_for_status()
        gen_id = resp.json()["sdGenerationJob"]["generationId"]
        images = poll_generation(gen_id)
        if images:
            return quality_select(images, out_dir / "repair")
    except Exception as e:
        log.error("  Repair error: %s", e)
    return (None, None, None)


def upscale_image(image_id: str) -> dict:
    """Upscale via Universal Upscaler (Ultra mode)."""
    payload = {
        "generatedImageId": image_id,
        "ultraUpscaleStyle": "REALISTIC",
        "creativityStrength": 3,
        "upscaleMultiplier": 2.0,
        "similarity": 8,
        "detailContrast": 5,
    }
    resp = requests.post(
        f"{BASE}/variations/universal-upscaler",
        headers=headers, json=payload, timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    var_id = (
        data.get("sdUpscaleJob", {}).get("id")
        or data.get("universalUpscaler", {}).get("id")
        or data.get("id", "")
    )
    cost = data.get("sdUpscaleJob", {}).get("apiCreditCost") or data.get("apiCreditCost")
    log.info("  Upscale submitted: var=%s cost=%s", var_id, cost)

    for attempt in range(60):
        time.sleep(min(3.0 * (1.2 ** attempt), 10))
        resp = requests.get(f"{BASE}/variations/{var_id}", headers=headers, timeout=15)
        resp.raise_for_status()
        items = resp.json().get("generated_image_variation_generic", [])
        if items:
            if items[0].get("status") == "COMPLETE":
                log.info("  Upscale complete")
                return {"variation_id": var_id, "cost": cost, "data": items[0]}
            elif items[0].get("status") == "FAILED":
                log.error("  Upscale FAILED")
                return {}
    return {}


def generate_scene(scene: Scene, scene_num: int, output_dir: Path) -> dict:
    """Full pipeline: Generate → Quality Gate → Repair fallback → Upscale."""
    costume = COSTUMES[scene.costume_code]
    prompt = build_full_prompt(scene, costume)
    scene_dir = output_dir / scene.name
    timing = getattr(scene, '_timing', '?')

    log.info("═" * 60)
    log.info("SCENE %02d: %s [Act %s] %s", scene_num, scene.name, scene.act, timing)
    log.info("Costume: %s | Shot: %s | Lens: %s", costume.name, scene.shot_type, scene.lens)
    log.info("═" * 60)

    # Generate
    gen_id = submit_generation(prompt)
    images = poll_generation(gen_id)
    if not images:
        return {"scene": scene.name, "success": False, "error": "No images returned"}

    # Quality gate
    best_data, best_path, verdict = quality_select(images, scene_dir)

    # Repair fallback
    if best_data is None:
        log.warning("  All images failed quality — trying Phoenix repair")
        best_data, best_path, verdict = attempt_repair(
            images[0].get("id", ""), prompt, scene_dir
        )

    if best_data is None:
        log.error("  SCENE FAILED — no image passed quality gate")
        return {"scene": scene.name, "success": False, "error": "Quality rejected all"}

    best_id = best_data.get("id", "")
    log.info("  SELECTED: %s (score=%.3f)", best_id, verdict.composite_score)

    # Upscale
    upscale = upscale_image(best_id)
    upscaled_url = upscale.get("data", {}).get("url", "")
    upscaled_path = None
    if upscaled_url:
        upscaled_path = download_image(upscaled_url, f"{best_id}_upscaled", scene_dir)

    return {
        "scene": scene.name,
        "act": scene.act,
        "timing": timing,
        "costume": costume.name,
        "success": True,
        "generation_id": gen_id,
        "selected_image_id": best_id,
        "quality_score": verdict.composite_score,
        "quality_metrics": verdict.summary(),
        "base_path": best_path,
        "upscaled_path": upscaled_path,
        "upscale_cost": upscale.get("cost"),
        "video_prompt": scene.video_prompt,
        "direction": scene.direction,
        "full_prompt": prompt,
    }


# ══════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="Tania Ad Campaign Generator")
    parser.add_argument("--scene", type=int, help="Generate single scene (1-indexed)")
    parser.add_argument("--dry-run", action="store_true", help="Print prompts only")
    parser.add_argument("--duration", type=int, default=10, help="Ad duration in seconds")
    parser.add_argument("--acts", type=str, help="Comma-separated acts to include: I,II,III")
    parser.add_argument("--costume", type=str, help="Only scenes with this costume code")
    parser.add_argument("--campaign", type=str, default="born_from_fire",
                        help="Campaign name for output directory")
    parser.add_argument("--width", type=int, default=832, help="Image width")
    parser.add_argument("--height", type=int, default=1472, help="Image height")
    args = parser.parse_args()

    # Build campaign
    acts_filter = args.acts.split(",") if args.acts else None
    campaign = build_campaign(
        duration=args.duration,
        acts_filter=acts_filter,
        costume_filter=args.costume,
    )
    scenes = campaign["scenes"]

    output_dir = OUTPUT_BASE / f"tania_{args.campaign}"
    output_dir.mkdir(parents=True, exist_ok=True)

    log.info("╔══════════════════════════════════════════════════════════╗")
    log.info("║  TANIA — %s — %ds Ad Campaign", campaign["name"], campaign["duration_seconds"])
    log.info("║  %d Scenes × Costumes: %s",
             len(scenes), ", ".join(campaign["costumes_used"]))
    log.info("╚══════════════════════════════════════════════════════════╝")

    if args.dry_run:
        for i, scene in enumerate(scenes):
            costume = COSTUMES[scene.costume_code]
            prompt = build_full_prompt(scene, costume)
            timing = getattr(scene, '_timing', '?')
            print(f"\n{'═' * 60}")
            print(f"SCENE {i+1}: {scene.name} [{scene.act}] {timing}")
            print(f"Costume: {costume.name} | Shot: {scene.shot_type} | Lens: {scene.lens}")
            print(f"Direction: {scene.direction}")
            print(f"{'─' * 60}")
            print(f"PROMPT:\n{prompt}")
            print(f"{'─' * 60}")
            print(f"VIDEO PROMPT:\n{scene.video_prompt}")
        return

    if args.scene:
        if 1 <= args.scene <= len(scenes):
            result = generate_scene(scenes[args.scene - 1], args.scene, output_dir)
            print(json.dumps(result, indent=2, default=str))
        else:
            print(f"Scene must be 1-{len(scenes)}")
        return

    # Full run
    start = time.time()
    manifest = {
        "campaign": campaign["name"],
        "duration": campaign["duration_seconds"],
        "started": datetime.now(timezone.utc).isoformat(),
        "costumes": campaign["costumes_used"],
        "scenes": [],
    }

    for i, scene in enumerate(scenes):
        result = generate_scene(scene, i + 1, output_dir)
        manifest["scenes"].append(result)
        if result.get("success"):
            log.info("  ✓ Scene %02d complete", i + 1)
        else:
            log.error("  ✗ Scene %02d failed: %s", i + 1, result.get("error"))
        if i < len(scenes) - 1:
            time.sleep(2)

    duration = time.time() - start
    successful = sum(1 for s in manifest["scenes"] if s.get("success"))
    manifest["duration_total"] = duration
    manifest["completed"] = datetime.now(timezone.utc).isoformat()
    manifest["successful"] = successful
    manifest["estimated_cost"] = successful * 35

    manifest_path = output_dir / "production_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, default=str))

    log.info("")
    log.info("═" * 60)
    log.info("PRODUCTION COMPLETE")
    log.info("  Scenes: %d/%d | Duration: %.0fs | Est. cost: ~%d credits",
             successful, len(scenes), duration, manifest["estimated_cost"])
    log.info("  Manifest: %s", manifest_path)


if __name__ == "__main__":
    main()
