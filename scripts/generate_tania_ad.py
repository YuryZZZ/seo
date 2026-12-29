#!/usr/bin/env python3
"""
═══════════════════════════════════════════════════════════════════════════════
  TANIA — 10-SECOND AD CAMPAIGN GENERATOR
  MARBELLA NIGHTS EDITION
  "She Doesn't Enter Rooms. Rooms Rearrange Around Her."
═══════════════════════════════════════════════════════════════════════════════

  WORLD: MARBELLA — Sunset to sunrise. Beach to nightclub. Bikini to disco.
  Every setting lives inside ONE night in Marbella.

  FLEXIBLE TEMPLATE SYSTEM
  ────────────────────────
  This is NOT a single ad. It's an AD FACTORY.

  Every component is swappable:
    - SCENARIOS: Complete narrative arcs (5 beats × 2 seconds)
                 Each scenario uses 1 look (or max 2 with a natural transition).
                 The 10 costumes are a LIBRARY — swap per ad RUN, not per beat.
    - COSTUMES:  Full outfit + accessory + shoe descriptions (10 in library)
    - HAIR:      Hairstyle + color + texture + movement
    - MAKEUP:    Face + lips + eyes + skin + signature detail
    - SETTINGS:  Marbella locations — beach, pool, club, rooftop, backstage
    - MOODS:     Camera language + color grade + energy

  USAGE:
    python generate_tania_ad.py --list                           Show all options
    python generate_tania_ad.py --dry-run                        Preview prompts
    python generate_tania_ad.py --scenario queen_of_the_night    Pick scenario
    python generate_tania_ad.py --beat 2 --costume marbella_gold Override beat 2
    python generate_tania_ad.py --scenario golden_hour --dry-run Sunset scenario

  QUALITY GATE:
    Every generated image passes through the quality gate before upscaling.
    Shit images get sent to Phoenix repair. Still shit? Skipped entirely.
    No more burning credits on garbage.

═══════════════════════════════════════════════════════════════════════════════
"""

import argparse
import json
import sys
import time
import requests
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Any

# ── Pipeline imports ────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.image_pipeline.quality_gate import ImageQualityGate, QualityVerdict
from src.image_pipeline.leonardo_client import LeonardoClient

# ── Constants ───────────────────────────────────────────────────────────────
API_KEY = "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1"
BASE = "https://cloud.leonardo.ai/api/rest/v1"
TANIA_ELEMENT_ID = 194685
ELEMENT_WEIGHT = 0.68  # Validated: 0.65-0.70 range
GALAXY_IMAGE_ID = "41b3daec-fc1c-4d1b-8e97-b64b5a6bc004"

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "tania_production" / "outputs" / "stills"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR = Path(__file__).resolve().parent.parent / "tania_production" / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

headers = {
    "accept": "application/json",
    "content-type": "application/json",
    "authorization": f"Bearer {API_KEY}",
}

# ════════════════════════════════════════════════════════════════════════════
# ULTRA NEGATIVE — Universal across all Tania generations
# ════════════════════════════════════════════════════════════════════════════
ULTRA_NEGATIVE = (
    "worst quality, low quality, blurry, pixelated, jpeg artifacts, "
    "deformed face, asymmetrical face, bad eyes, bad lips, plastic skin, "
    "bad hands, extra fingers, missing fingers, fused fingers, "
    "twisted hands, extra limbs, duplicate arms, "
    "distorted gun, bent gun, melted gun, small gun, toy weapon, "
    "nudity, nipples, explicit, nsfw, "
    "cartoon, anime, illustration, 3d render, cgi look, "
    "watermark, text, logo, signature, "
    "boring outfits, plain black dresses, men in scene"
)


# ════════════════════════════════════════════════════════════════════════════
#
#   C O S T U M E   L I B R A R Y
#
#   Every costume is a complete look: outfit + shoes + accessories + props.
#   All designed for the Marbella world — beach, pool, club, rooftop.
#
# ════════════════════════════════════════════════════════════════════════════

COSTUMES: Dict[str, Dict[str, str]] = {

    # ── 1. RODEO GODDESS — The OG Cosmic Cowboy queen ───────────────────
    "rodeo_goddess": {
        "name": "Rodeo Goddess",
        "outfit": (
            "wearing a custom fitted black dress with cascading silver fringe "
            "and thousands of hand-sewn rhinestones catching every light, "
            "concho belt with massive turquoise and silver buckle cinching "
            "her waist, thigh-high chrome stiletto boots reflecting the room"
        ),
        "accessories": (
            "black cowboy hat with gold chain band draped across the brim, "
            "layered gold chain necklaces, gold hoop earrings"
        ),
        "prop": (
            "HUGE perfectly straight chrome revolver held confidently "
            "with correct five-finger grip, metal catching prismatic light"
        ),
    },

    # ── 2. MARBELLA GOLD — Liquid gold party queen ──────────────────────
    "marbella_gold": {
        "name": "Marbella Gold",
        "outfit": (
            "wearing a skin-tight metallic gold mini dress that clings "
            "and shimmers like liquid mercury, deep plunging V-neck with "
            "delicate gold chain harness criss-crossing the chest, the hem "
            "dripping with gold sequin fringe that sways when she moves, "
            "strappy gold stiletto heels with ankle wrap"
        ),
        "accessories": (
            "oversized gold cowboy hat with mirror-finish catching every "
            "light source in the room, thick gold cuban link choker, "
            "multiple gold bangles on both wrists chiming as she gestures, "
            "gold body chain visible through the plunging neckline"
        ),
        "prop": (
            "gold-plated chrome revolver with diamond-encrusted grip, "
            "held casually at her thigh like a golden scepter"
        ),
    },

    # ── 3. SUNSET SIREN — Mediterranean bikini goddess ──────────────────
    "sunset_siren": {
        "name": "Sunset Siren",
        "outfit": (
            "wearing a white rhinestone-encrusted bikini top with gold "
            "hardware and a flowing sheer white chiffon sarong tied low "
            "on one hip, the sarong edged with tiny gold coins that "
            "catch the sunset light, bare golden sun-kissed skin glowing "
            "with body oil, bare feet with gold ankle chains"
        ),
        "accessories": (
            "white straw cowboy hat with a gold chain hatband and tiny "
            "shells woven into the brim, layered gold body chains draped "
            "across her torso and hips, tortoiseshell oversized sunglasses "
            "pushed up on the hat, cocktail ring catching the dying sun"
        ),
        "prop": (
            "champagne flute catching the last golden rays in one hand, "
            "chrome revolver tucked into the sarong waistband gleaming "
            "in the warm light"
        ),
    },

    # ── 4. DISCO WARRIOR — Rhinestone combat couture ────────────────────
    "disco_warrior": {
        "name": "Disco Warrior",
        "outfit": (
            "wearing a custom crystal-encrusted corset bodysuit covered "
            "in ten thousand Swarovski crystals creating a mirror-ball "
            "effect on her entire body, silver fringe cascading from "
            "the hips like chainmail, thigh-high silver boots with "
            "crystal-studded platform heels reflecting the disco ball"
        ),
        "accessories": (
            "holographic cowboy hat throwing rainbow prisms across the "
            "room, chrome chain harness over the shoulders connecting "
            "to a chrome spine piece running down her back, silver "
            "ear cuffs connected by a delicate chain to the hat brim"
        ),
        "prop": (
            "twin chrome revolvers, one in each hand, raised at "
            "forty-five degrees like a disco gunslinger, barrels "
            "catching fragments of mirror ball light"
        ),
    },

    # ── 5. WHITE QUEEN — Bridal nightclub couture ───────────────────────
    "white_queen": {
        "name": "White Queen",
        "outfit": (
            "wearing a structured white leather corset dress with chrome "
            "hardware and buckle detailing, asymmetric layered white "
            "tulle skirt slashed to mid-thigh on one side, the tulle "
            "edges dipped in liquid chrome catching light like mercury, "
            "white strappy heels with chrome stiletto blade heels"
        ),
        "accessories": (
            "white cowboy hat with chrome chain drip detail, chrome "
            "crown worn over the hat like a tiara of thorns, single "
            "chrome chain veil draped from the crown over one eye, "
            "white fingerless leather gloves with chrome knuckle plates"
        ),
        "prop": (
            "chrome revolver with mother-of-pearl grip and tiny diamonds "
            "set along the barrel, held against her chest like a prayer"
        ),
    },

    # ── 6. PUNK PRINCESS — Destroyed luxury rebellion ───────────────────
    "punk_princess": {
        "name": "Punk Princess",
        "outfit": (
            "wearing a deconstructed vintage tweed blazer with one sleeve "
            "ripped off and safety pins holding it at impossible angles, "
            "underneath a black latex bustier with chrome rivets, "
            "ripped fishnet stockings over leather hot pants, destroyed "
            "combat boots spray-painted chrome with rhinestones glued "
            "in chaotic patterns"
        ),
        "accessories": (
            "spiked chrome dog collar with a diamond padlock, one ear "
            "stacked with fifteen mismatched silver earrings from lobe "
            "to helix, rosary of chrome bullets worn as a necklace, "
            "smudged black eyeliner as deliberate warpaint"
        ),
        "prop": (
            "chrome revolver wrapped in black electrical tape with a "
            "single white rose jammed in the barrel, held like a mic "
            "she's about to drop"
        ),
    },

    # ── 7. VELVET EMPRESS — Old Hollywood dark glamour ──────────────────
    "velvet_empress": {
        "name": "Velvet Empress",
        "outfit": (
            "wearing a plunging deep burgundy velvet gown with dramatic "
            "mermaid silhouette, entire back open to the base of the "
            "spine, long black opera gloves extending past the elbow, "
            "the velvet catching club light in rich wine-dark waves, "
            "sable fur stole draped off one shoulder"
        ),
        "accessories": (
            "massive art-deco diamond and ruby choker covering half "
            "her neck, matching chandelier earrings swaying with every "
            "head turn, thin diamond headband like a constellation "
            "woven through her hair"
        ),
        "prop": (
            "chrome revolver with mother-of-pearl grip inlaid with "
            "tiny rubies, resting on her shoulder like a parrot on "
            "a pirate queen"
        ),
    },

    # ── 8. COSMIC MESH — Barely-there neon future ───────────────────────
    "cosmic_mesh": {
        "name": "Cosmic Mesh",
        "outfit": (
            "wearing a barely-there black mesh bodysuit with strategic "
            "chrome panels covering key areas, the mesh embedded with "
            "fiber-optic threads that pulse with faint neon magenta light, "
            "over it a cropped holographic jacket that shifts from pink "
            "to cyan as she moves, platform chrome boots with transparent "
            "heels containing swirling neon liquid"
        ),
        "accessories": (
            "slim chrome visor sunglasses with a single magenta LED strip, "
            "thin chrome choker with a dangling crystal pendant, chrome "
            "chain belt hanging loose at the hips"
        ),
        "prop": (
            "chrome revolver customized with a neon magenta light strip "
            "running the barrel length, glowing in the dark club like "
            "a lightsaber"
        ),
    },

    # ── 9. POOL PARTY QUEEN — Wet luxury Mediterranean ──────────────────
    "pool_queen": {
        "name": "Pool Party Queen",
        "outfit": (
            "wearing a metallic silver one-piece swimsuit with deep "
            "plunge front and high-cut legs, rhinestone trim catching "
            "every glint of water and sun, a sheer gold kaftan hanging "
            "open off one shoulder dripping with water, skin glistening "
            "with water droplets and golden body shimmer"
        ),
        "accessories": (
            "mirrored cowboy hat tilted back on her head with water "
            "beading on the brim, oversized gold hoop earrings, "
            "gold waterproof watch catching the light, thin gold "
            "chain around her waist"
        ),
        "prop": (
            "champagne bottle in one hand spraying a golden arc "
            "catching the sunlight, chrome revolver tucked in the "
            "kaftan belt like she was born with it there"
        ),
    },

    # ── 10. AFTERPARTY GODDESS — Cosmic disco dawn ─────────────────────
    "afterparty_goddess": {
        "name": "Afterparty Goddess",
        "outfit": (
            "wearing a loose oversized vintage band tee cropped and "
            "tied at the waist over a crystal-studded bralette, the "
            "tee slipping off one shoulder, low-slung rhinestone "
            "cowboy chaps over bare legs, bare feet with gold toe "
            "rings, the whole look beautifully undone like she's been "
            "dancing since midnight and owns every second of it"
        ),
        "accessories": (
            "cowboy hat slightly askew and battered from the night, "
            "smudged glitter on her collarbones and shoulders, one "
            "remaining gold earring (the other lost on the dancefloor), "
            "wristbands and festival bracelets stacked up her forearm"
        ),
        "prop": (
            "chrome revolver dangling loosely from one finger by the "
            "trigger guard, held behind her back as she walks into "
            "the sunrise"
        ),
    },
}


# ════════════════════════════════════════════════════════════════════════════
#
#   H A I R S T Y L E   L I B R A R Y
#
# ════════════════════════════════════════════════════════════════════════════

HAIRSTYLES: Dict[str, Dict[str, str]] = {

    "tousled_waves": {
        "name": "Tousled Waves (Signature)",
        "description": (
            "shoulder-length tousled wavy blonde hair with golden highlights "
            "and natural beach texture, strands catching the light, "
            "effortlessly windswept with volume at the crown"
        ),
    },

    "wet_slick": {
        "name": "Wet Slicked Back",
        "description": (
            "slicked-back wet-look platinum blonde hair pulled tight against "
            "the skull, the wet sheen reflecting every light source, "
            "sharp clean hairline revealing the full face, hair ends "
            "dripping crystalline drops"
        ),
    },

    "high_ponytail": {
        "name": "Power Ponytail",
        "description": (
            "ultra-high sleek ponytail of golden blonde hair pulled tight "
            "from the face creating a facelift effect, the ponytail "
            "cascading in a thick glossy waterfall past her shoulders, "
            "wrapped at the base with gold chain"
        ),
    },

    "braided_crown": {
        "name": "Braided Crown",
        "description": (
            "elaborate braided crown of golden blonde hair woven with "
            "thin gold chains and tiny crystals, two loose face-framing "
            "tendrils softening the structure, the braid thick and "
            "sculptural like a golden wreath"
        ),
    },

    "wild_lioness": {
        "name": "Wild Lioness Volume",
        "description": (
            "massive voluminous blow-out of golden blonde hair exploding "
            "outward like a lion's mane, wild and untamed with extreme "
            "body and movement, strands catching backlight creating a "
            "golden halo effect around her face"
        ),
    },

    "beach_waves": {
        "name": "Salty Beach Waves",
        "description": (
            "long loose beach waves of sun-bleached blonde hair with "
            "salt texture and natural volume, pushed to one side revealing "
            "her neck and jawline, the kind of hair that only looks this "
            "good after a day in the Mediterranean sea"
        ),
    },

    "messy_updo": {
        "name": "Messy Night-Out Updo",
        "description": (
            "loosely pinned updo with golden strands escaping everywhere, "
            "deliberately undone and sexy like she put it up mid-dance, "
            "wispy face-framing pieces sticking to her temples from the "
            "heat, held with a single gold clip"
        ),
    },

    "vintage_hollywood": {
        "name": "Old Hollywood Waves",
        "description": (
            "perfectly set 1940s finger waves of warm golden blonde "
            "cascading past her shoulders in sculpted S-curves, "
            "a deep side part creating a peek-a-boo wave over one eye, "
            "glossy and immaculate like a vintage film star"
        ),
    },

    "half_up_chains": {
        "name": "Half-Up Gold Chains",
        "description": (
            "half-up half-down blonde hair with the top section pulled "
            "back and wrapped with thin gold chains creating a goddess "
            "crown effect, the bottom half falling in loose waves past "
            "her shoulders, face fully visible and framed"
        ),
    },

    "post_party": {
        "name": "Post-Party Tousle",
        "description": (
            "beautifully wrecked blonde hair that tells the story of "
            "the whole night — slightly tangled, volume collapsed on one "
            "side, a few strands stuck to her lip gloss, glitter caught "
            "in the waves, somehow more gorgeous than any styled version"
        ),
    },
}


# ════════════════════════════════════════════════════════════════════════════
#
#   M A K E U P   L I B R A R Y
#
# ════════════════════════════════════════════════════════════════════════════

MAKEUPS: Dict[str, Dict[str, str]] = {

    "signature_red": {
        "name": "Signature Red (Classic Tania)",
        "description": (
            "bold glossy red lips like wet lacquer, flawless luminous skin "
            "with a natural golden glow, subtle smoky bronze eye with warm "
            "champagne shimmer on the lids, defined brows with a natural "
            "arch, peachy blush on high cheekbones catching the light, "
            "skin so perfect it looks lit from within"
        ),
    },

    "golden_goddess": {
        "name": "Golden Goddess",
        "description": (
            "lips painted in liquid gold with a metallic finish, entire "
            "face dusted in golden shimmer that catches every photon, "
            "golden eyeshadow blended into amber and bronze across the "
            "lids and up to the brow bone, golden highlight on the bridge "
            "of the nose and cupids bow, tanned glowing skin radiating "
            "warm honey light"
        ),
    },

    "dark_editorial": {
        "name": "Dark Editorial",
        "description": (
            "matte deep burgundy almost-black lips, dramatic smoky black "
            "eye blended to the temples creating a haunted beauty effect, "
            "skin matte and porcelain-pale, sharp contoured cheekbones "
            "that could cut glass, one single rhinestone tear glued below "
            "the left eye"
        ),
    },

    "bronze_sun": {
        "name": "Sun-Kissed Bronze",
        "description": (
            "nude glossy lips with a warm peachy tint, sun-bronzed skin "
            "glowing with natural warmth, subtle bronze eyeshadow blending "
            "into the tan, sun freckles across the nose and cheeks, "
            "dewy finish like she just stepped off the beach, barely-there "
            "mascara on naturally curled lashes"
        ),
    },

    "neon_party": {
        "name": "Neon Party",
        "description": (
            "hot pink neon lipstick that seems to glow under club UV light, "
            "graphic neon cyan eyeliner in a sharp geometric wing extending "
            "to the temple, glass-skin dewy finish, tiny holographic stars "
            "placed along the cheekbone, brows bold and dark creating "
            "fierce contrast against the neon"
        ),
    },

    "galaxy_paint": {
        "name": "Galaxy Face Paint",
        "description": (
            "lips painted in deep purple shifting to blue in the light, "
            "galaxy double exposure painted across one side of the face — "
            "nebula swirls of purple magenta and gold blended from the "
            "forehead across the cheek, tiny painted stars along the brow "
            "bone, the other side clean and natural creating a half-cosmic "
            "half-human duality"
        ),
    },

    "smudged_rebel": {
        "name": "Smudged Rebel",
        "description": (
            "red lipstick deliberately smudged at the corner of her mouth, "
            "black eyeliner smeared and runny from hours of dancing, "
            "mascara slightly bleeding under the lash line, skin glowing "
            "with sweat and heat, glitter remnants caught on her cheeks "
            "and forehead, raw and unapologetic and real"
        ),
    },

    "champagne_glow": {
        "name": "Champagne Glow",
        "description": (
            "nude pink lips with a champagne shimmer finish, luminous "
            "skin with a wet glass-like glow, champagne gold eyeshadow "
            "shimmering on the lids, highlight so bright on the cheekbones "
            "it looks like light is passing through her, soft rosy blush, "
            "the kind of makeup that makes people ask if she's even wearing any"
        ),
    },
}


# ════════════════════════════════════════════════════════════════════════════
#
#   S E T T I N G S   L I B R A R Y
#
#   ALL MARBELLA. One world. Sunset to sunrise.
#
# ════════════════════════════════════════════════════════════════════════════

SETTINGS: Dict[str, Dict[str, str]] = {

    # ── THE CLUB — Where the night lives ────────────────────────────────
    "marbella_club": {
        "name": "Marbella Nightclub",
        "description": (
            "luxury Marbella nightclub with massive disco ball casting "
            "fractured light across white leather VIP booths and a packed "
            "dance floor, neon magenta and cyan LED strips lining the "
            "ceiling, fog machine haze catching laser beams, champagne "
            "sparklers blazing on bottle-service tables, confetti "
            "suspended in strobe-lit air"
        ),
        "lighting": "warm amber VIP light mixed with cool cyan dance floor wash, neon rim",
        "extras": (
            "four beautiful women in sparkly rhinestone disco outfits "
            "and cowboy hats dancing behind her in warm golden bokeh, "
            "champagne bottles with sparklers on a VIP table"
        ),
    },

    # ── THE SUNSET — Golden hour on the Mediterranean ───────────────────
    "marbella_sunset": {
        "name": "Marbella Sunset Beach",
        "description": (
            "luxury Marbella beach club at golden hour, the Mediterranean "
            "Sea glowing amber and molten pink on the horizon, white "
            "VIP daybeds and flowing white curtains, palm trees silhouetted "
            "black against the burning orange sky, fairy lights beginning "
            "to glow as the sun drops, warm sand underfoot"
        ),
        "lighting": "blazing Mediterranean golden hour backlight wrapping her entire body",
        "extras": (
            "three women in summer dresses lounging on daybeds in soft "
            "warm bokeh, a DJ booth silhouette in the distance"
        ),
    },

    # ── THE POOL — Infinity edge Mediterranean luxury ───────────────────
    "marbella_pool": {
        "name": "Marbella Infinity Pool",
        "description": (
            "infinity pool on a hillside overlooking the Mediterranean, "
            "the water surface reflecting both the sky and underwater "
            "LED lights creating a glowing turquoise mirror, white marble "
            "pool edge, tropical plants and bougainvillea in deep pink, "
            "late afternoon Spanish sun creating honeyed warm light"
        ),
        "lighting": "warm Spanish afternoon sun mixed with turquoise pool reflection glow",
        "extras": (
            "two women in metallic bikinis lounging at the pool edge "
            "in soft sun-drenched bokeh"
        ),
    },

    # ── THE ROOFTOP — Mediterranean panorama at twilight ────────────────
    "marbella_rooftop": {
        "name": "Marbella Luxury Rooftop",
        "description": (
            "white luxury rooftop terrace high above Marbella, panoramic "
            "view of the Mediterranean coast and marina lights below, "
            "the sky transitioning from deep blue to purple twilight, "
            "hundreds of candles and fairy lights creating warm pools "
            "of light, flowing white curtains billowing in the warm "
            "sea breeze, champagne ice buckets on every surface"
        ),
        "lighting": "twilight blue sky above mixed with warm candle and fairy-light glow below",
        "extras": (
            "five women in glamorous evening wear scattered across the "
            "terrace in warm candlelit bokeh, marina lights twinkling below"
        ),
    },

    # ── THE BACKSTAGE — Intimate vanity moment ──────────────────────────
    "backstage_vanity": {
        "name": "Backstage Vanity",
        "description": (
            "intimate VIP dressing room at the Marbella club, a Hollywood "
            "vanity mirror surrounded by warm round bulbs, champagne "
            "bottles and lipstick tubes scattered on the counter, racks "
            "of glittering outfits hanging behind her, her reflection "
            "caught in a vintage gold-framed mirror at another angle"
        ),
        "lighting": "warm tungsten vanity bulbs creating intimate golden glow on her face",
        "extras": "",
    },

    # ── THE DANCEFLOOR — Peak energy center of the storm ────────────────
    "marbella_dancefloor": {
        "name": "Marbella Dancefloor",
        "description": (
            "center of a packed Marbella club dance floor, bodies moving "
            "in every direction, massive overhead disco ball and mirror "
            "panels reflecting a thousand points of light, CO2 cannons "
            "blasting white fog, confetti cannons erupting gold and silver, "
            "LED panels flashing behind the DJ booth"
        ),
        "lighting": "chaotic mix of strobe white, neon pink, UV purple, and warm amber spots",
        "extras": (
            "seven beautiful women in rhinestone and sparkle outfits "
            "dancing around her with hands raised, confetti in their "
            "hair, champagne spraying, total euphoria"
        ),
    },

    # ── THE AFTERPARTY — Cosmic dawn on the beach ───────────────────────
    "marbella_afterparty": {
        "name": "Marbella Afterparty Beach",
        "description": (
            "Marbella beach at the blue hour just before sunrise, the sky "
            "a gradient from deep purple to pale gold on the horizon, "
            "remnants of the party scattered on the sand — champagne "
            "bottles, a cowboy hat, glitter catching the first light, "
            "the Mediterranean perfectly calm like glass reflecting "
            "the pre-dawn colors, cosmic serenity"
        ),
        "lighting": "soft pre-dawn blue hour light with first golden rays on the horizon",
        "extras": (
            "two women in the distance walking barefoot along the water's "
            "edge, silhouettes in the early light"
        ),
    },

    # ── THE VIP BOOTH — Champagne kingdom ───────────────────────────────
    "marbella_vip": {
        "name": "Marbella VIP Booth",
        "description": (
            "exclusive VIP section with white leather U-shaped booth, "
            "a table overflowing with champagne bottles and sparklers, "
            "private velvet rope visible at the edge, overhead neon sign "
            "casting warm pink glow, the club raging beyond the rope "
            "in bokeh blur"
        ),
        "lighting": "warm champagne-gold overhead mixed with pink neon accent",
        "extras": (
            "three women in glamorous outfits lounging in the booth, "
            "sparklers blazing on champagne bottles, glasses raised"
        ),
    },
}


# ════════════════════════════════════════════════════════════════════════════
#
#   S C E N A R I O S  —  Complete 5-Beat Narrative Arcs
#
#   Each scenario tells ONE NIGHT in Marbella.
#   5 beats × 2 seconds = 10-second ad.
#
# ════════════════════════════════════════════════════════════════════════════

SCENARIOS: Dict[str, Dict[str, Any]] = {

    # ═══════════════════════════════════════════════════════════════════
    # SCENARIO 1: QUEEN OF THE NIGHT
    # She arrives. She conquers. She stays until sunrise.
    # ═══════════════════════════════════════════════════════════════════
    "queen_of_the_night": {
        "name": "Queen of the Night",
        "tagline": "Marbella has a new owner.",
        "default_costume": "rodeo_goddess",
        "default_hair": "tousled_waves",
        "default_makeup": "signature_red",
        "beats": [
            {
                "id": "beat01",
                "name": "The Arrival",
                "duration": "0-2s",
                "shot": "medium close-up",
                "action": (
                    "emerging from the darkness of the club entrance, "
                    "disco ball light fracturing across her face for the "
                    "first time, eyes catching the light with slow magnetic "
                    "confidence, one hand adjusting her cowboy hat"
                ),
                "camera": "ARRI Alexa 65 85mm f/1.4, slow push-in, shallow DOF",
                "emotion": "mystery, anticipation, every eye in the room pulls to her",
                "setting": "marbella_club",
                "video_prompt": (
                    "slow push-in on a woman's face emerging from darkness "
                    "into fractured disco ball light, golden warm tones, "
                    "atmospheric haze catching light beams, nightclub energy "
                    "building, hypnotic reveal, Marbella luxury"
                ),
            },
            {
                "id": "beat02",
                "name": "Power Stance",
                "duration": "2-4s",
                "shot": "full body",
                "action": (
                    "standing in full power stance at the edge of the "
                    "dance floor, chrome revolver held at hip level, chin "
                    "lifted, the club lights orbiting around her, girls "
                    "turning to look, champagne sparklers blazing behind"
                ),
                "camera": "wide 35mm anamorphic, disco ball lens flare, slow orbit",
                "emotion": "raw authority, the room reorganizes around her gravity",
                "setting": "marbella_club",
                "video_prompt": (
                    "slow cinematic orbit around a woman in full power "
                    "stance, chrome revolver glinting, disco ball light "
                    "cascading, party girls turning heads, champagne "
                    "sparklers blazing in background, Marbella nightclub"
                ),
            },
            {
                "id": "beat03",
                "name": "The Trigger",
                "duration": "4-6s",
                "shot": "dynamic low angle",
                "action": (
                    "on the dance floor, arm rising, chrome revolver "
                    "aimed at the disco ball above, the whole club "
                    "holding its breath, strobe lights pulsing in "
                    "sync with the bass, anticipation electric"
                ),
                "camera": "50mm low angle looking up at her and the disco ball, dramatic",
                "emotion": "electric tension, the drop is coming, the room knows it",
                "setting": "marbella_dancefloor",
                "video_prompt": (
                    "dramatic low angle of arm raising chrome revolver "
                    "toward a disco ball, strobe lights pulsing, crowd "
                    "anticipation building, fog and laser beams, tension "
                    "before the drop, Marbella club energy"
                ),
            },
            {
                "id": "beat04",
                "name": "The Eruption",
                "duration": "6-8s",
                "shot": "ultra wide cinematic",
                "action": (
                    "the dance floor EXPLODES — chrome revolver firing "
                    "hundreds of iridescent soap bubbles and golden confetti, "
                    "CO2 cannons blasting, champagne spraying in arcs, "
                    "every girl with hands raised screaming, laser beams "
                    "going wild, the peak of the night captured in a "
                    "single frozen moment"
                ),
                "camera": "24mm ultra wide, maximum chaos in frame, strobe freeze",
                "emotion": "pure euphoria, the peak, the moment everyone came here for",
                "setting": "marbella_dancefloor",
                "video_prompt": (
                    "explosive party eruption, hundreds of iridescent "
                    "soap bubbles and golden confetti filling the air, "
                    "CO2 cannons blasting, champagne spraying, women "
                    "dancing euphoric with hands raised, disco ball "
                    "spinning, pure Marbella celebration"
                ),
            },
            {
                "id": "beat05",
                "name": "Queen's Stillness",
                "duration": "8-10s",
                "shot": "slow orbit close-up",
                "action": (
                    "standing perfectly still at the center of the chaos, "
                    "soap bubbles floating like planets around her head, "
                    "confetti falling in slow motion on her shoulders, "
                    "a faint knowing smile — she caused all of this and "
                    "she knows it, the party rages on but time has stopped "
                    "for her"
                ),
                "camera": "85mm, slow orbit, maximum bokeh, time feels suspended",
                "emotion": "serene power in the eye of the storm, total command",
                "setting": "marbella_club",
                "video_prompt": (
                    "slow cinematic orbit around a still figure in a "
                    "nightclub, soap bubbles floating like planets, golden "
                    "confetti falling in extreme slow motion, warm party "
                    "bokeh, serene power, Marbella queen"
                ),
            },
        ],
    },

    # ═══════════════════════════════════════════════════════════════════
    # SCENARIO 2: GOLDEN HOUR — Sunset bikini → nightclub dress
    # ONE natural transition: beach to club (user-approved concept).
    # Bikini for beats 1-2, vanity transition beat 3, club dress 4-5.
    # ═══════════════════════════════════════════════════════════════════
    "golden_hour": {
        "name": "Golden Hour",
        "tagline": "The sun set because she arrived.",
        "default_costume": "sunset_siren",
        "default_hair": "beach_waves",
        "default_makeup": "bronze_sun",
        "beats": [
            {
                "id": "beat01",
                "name": "Sunset Queen",
                "duration": "0-2s",
                "shot": "medium shot, sun behind",
                "action": (
                    "standing at the water's edge on a Marbella beach at "
                    "golden hour, Mediterranean lapping at her bare feet, "
                    "sarong flowing in the warm breeze, champagne glass "
                    "raised toward the burning sky in a silent toast, "
                    "the entire world glowing amber and gold"
                ),
                "camera": "85mm, blazing backlight sun flare, golden warmth, dreamy",
                "emotion": "warm invitation, the night hasn't started yet but she's already queen",
                "setting": "marbella_sunset",
                "video_prompt": (
                    "woman standing at water's edge at golden hour, "
                    "Mediterranean waves lapping at bare feet, sarong "
                    "flowing in warm breeze, champagne glass raised to "
                    "burning sunset, golden particles in the air, Marbella"
                ),
            },
            {
                "id": "beat02",
                "name": "Last Light",
                "duration": "2-4s",
                "shot": "close-up, golden backlight",
                "action": (
                    "turning away from the sunset to face camera, the "
                    "last golden rays outlining her silhouette, sarong "
                    "slipping off one shoulder, a knowing look that says "
                    "the beach was the opening act — the real show starts "
                    "now, chrome revolver tucked in her sarong catching "
                    "the dying light"
                ),
                "camera": "85mm f/1.4, extreme backlight sun flare, face in warm glow",
                "emotion": "transition energy, the sun is handing the night to her",
                "setting": "marbella_sunset",
                "video_prompt": (
                    "woman turning from sunset toward camera, golden "
                    "backlight silhouette, sarong flowing, warm amber "
                    "tones, Mediterranean behind, knowing smile, last "
                    "light of day, Marbella beach transition moment"
                ),
            },
            {
                "id": "beat03",
                "name": "The Transformation",
                "duration": "4-6s",
                "shot": "intimate close-up",
                "action": (
                    "sitting at the vanity mirror, applying bold red "
                    "lipstick with precision, her reflection caught in "
                    "the warm bulbs, a rack of glittering outfits visible "
                    "behind her — the beach goddess becoming the night queen"
                ),
                "camera": "macro-to-medium pull, vanity bulb bokeh, intimate",
                "emotion": "ritual, transformation, the quiet power of preparation",
                "setting": "backstage_vanity",
                "costume_override": "marbella_gold",
                "hair_override": "high_ponytail",
                "makeup_override": "signature_red",
                "video_prompt": (
                    "close-up of lips being painted red in a warm-lit "
                    "vanity mirror, champagne glass nearby, glittering "
                    "outfits on rack in background, intimate transformation "
                    "moment, warm golden bulb light, getting ready"
                ),
            },
            {
                "id": "beat04",
                "name": "Nightclub Ignition",
                "duration": "6-8s",
                "shot": "full body wide",
                "action": (
                    "striding onto the Marbella club dancefloor in full "
                    "gold glory, completely transformed from the beach "
                    "goddess, the disco ball catching her metallic dress "
                    "and scattering gold light across the room, chrome "
                    "revolver swinging at her hip, every head turning"
                ),
                "camera": "35mm wide, disco ball scatter light, power entrance",
                "emotion": "the metamorphosis is complete, the night belongs to her now",
                "setting": "marbella_dancefloor",
                "costume_override": "marbella_gold",
                "hair_override": "high_ponytail",
                "makeup_override": "signature_red",
                "video_prompt": (
                    "woman striding onto dance floor in gold dress, disco "
                    "ball scattering light off metallic fabric, crowd "
                    "parting, champagne sparklers blazing, chrome revolver "
                    "swinging, power entrance, Marbella nightclub"
                ),
            },
            {
                "id": "beat05",
                "name": "Golden Eruption",
                "duration": "8-10s",
                "shot": "wide cinematic explosion",
                "action": (
                    "chrome revolver aimed high, firing a shower of golden "
                    "confetti and iridescent soap bubbles, the whole "
                    "dancefloor erupting, champagne bottles popping, girls "
                    "catching bubbles and confetti in their hair, the "
                    "gold of her dress reflecting the gold of the chaos "
                    "she created"
                ),
                "camera": "24mm wide, strobe freeze, maximum gold chaos",
                "emotion": "pure gold euphoria, she IS the party",
                "setting": "marbella_dancefloor",
                "costume_override": "marbella_gold",
                "hair_override": "high_ponytail",
                "makeup_override": "signature_red",
                "video_prompt": (
                    "golden confetti explosion on dance floor, soap bubbles "
                    "erupting, champagne spraying, women celebrating, "
                    "disco ball going wild, metallic gold dress reflecting "
                    "everything, peak Marbella party energy"
                ),
            },
        ],
    },

    # ═══════════════════════════════════════════════════════════════════
    # SCENARIO 3: COSMIC AFTERPARTY — Disco queen through the night
    # ONE look for the club (disco_warrior, beats 1-4), then a soft
    # "morning after" version for the dawn walk (beat 5 only).
    # The transition is natural: the night wore her down beautifully.
    # ═══════════════════════════════════════════════════════════════════
    "cosmic_afterparty": {
        "name": "Cosmic Afterparty",
        "tagline": "The party doesn't end. It transcends.",
        "default_costume": "disco_warrior",
        "default_hair": "wild_lioness",
        "default_makeup": "neon_party",
        "beats": [
            {
                "id": "beat01",
                "name": "Last Dance",
                "duration": "0-2s",
                "shot": "dynamic medium shot, motion blur",
                "action": (
                    "mid-spin on the Marbella dance floor at 4am, crystal "
                    "bodysuit scattering a galaxy of light across the room, "
                    "hair whipping in an arc, fringe chainmail flying, "
                    "twin revolvers in both hands catching strobe light, "
                    "the last dance of the night and it's all hers"
                ),
                "camera": "35mm, slight motion blur on hair and fringe, tack sharp on face",
                "emotion": "ecstatic abandon, the night reaching its fever peak",
                "setting": "marbella_dancefloor",
                "video_prompt": (
                    "woman spinning on dance floor, crystal bodysuit "
                    "scattering light, hair whipping, fringe flying, "
                    "strobe lights pulsing, surrounded by dancers, "
                    "late night Marbella energy, ecstatic movement"
                ),
            },
            {
                "id": "beat02",
                "name": "VIP Kingdom",
                "duration": "2-4s",
                "shot": "medium shot, warm and intimate",
                "action": (
                    "lounging in the VIP booth like a throne, crystal "
                    "bodysuit catching the warm sparkler light, one arm "
                    "draped along the back, champagne bottle held loosely "
                    "by the neck, girls around her laughing and toasting, "
                    "sparklers blazing on the table casting warm sparks, "
                    "she surveys her kingdom through half-closed eyes"
                ),
                "camera": "50mm, warm champagne-gold light, shallow DOF, intimate",
                "emotion": "lazy power, she owns this room and everyone knows it",
                "setting": "marbella_vip",
                "video_prompt": (
                    "woman lounging in VIP booth, crystal bodysuit "
                    "catching sparkler light, champagne bottle in hand, "
                    "girls laughing around her, warm golden intimate "
                    "light, lazy power, late night Marbella VIP energy"
                ),
            },
            {
                "id": "beat03",
                "name": "Cosmic Trigger",
                "duration": "4-6s",
                "shot": "close-up face, galaxy reflections",
                "action": (
                    "on the dance floor one last time, galaxy projections "
                    "from the club lights painting her face with nebula "
                    "swirls of purple and gold, soap bubbles floating "
                    "past her face like tiny planets, she raises the "
                    "chrome revolver and the whole club goes silent"
                ),
                "camera": "85mm macro close-up, galaxy light on skin, bubbles in foreground",
                "emotion": "cosmic transcendence, the party is becoming something bigger",
                "setting": "marbella_club",
                "video_prompt": (
                    "extreme close-up of face with galaxy projections "
                    "dancing across skin, soap bubbles floating past, "
                    "purple and gold nebula light, chrome revolver rising "
                    "into frame, cosmic nightclub atmosphere"
                ),
            },
            {
                "id": "beat04",
                "name": "Bubble Supernova",
                "duration": "6-8s",
                "shot": "ultra wide cinematic",
                "action": (
                    "the chrome revolver fires a SUPERNOVA of iridescent "
                    "soap bubbles — hundreds filling the entire club, "
                    "each bubble reflecting disco ball light like a tiny "
                    "universe, confetti erupting from every direction, "
                    "the whole room bathed in cosmic disco light, girls "
                    "reaching for bubbles in ecstatic slow motion"
                ),
                "camera": "24mm ultra wide, strobe freeze, controlled cosmic chaos",
                "emotion": "the climax, where the party becomes the cosmos",
                "setting": "marbella_dancefloor",
                "video_prompt": (
                    "massive bubble explosion filling nightclub, hundreds "
                    "of iridescent bubbles reflecting disco light, golden "
                    "confetti erupting, girls reaching for bubbles in "
                    "slow motion, cosmic disco energy, Marbella supernova"
                ),
            },
            {
                "id": "beat05",
                "name": "Dawn Walk",
                "duration": "8-10s",
                "shot": "wide cinematic silhouette",
                "action": (
                    "walking barefoot on the Marbella beach at first light, "
                    "the party finally over, cowboy hat slightly askew, "
                    "chrome revolver dangling loosely from one finger, "
                    "the Mediterranean perfectly still reflecting pre-dawn "
                    "purple and gold, soap bubbles from the club still "
                    "drifting on the sea breeze around her, glitter on "
                    "her skin catching the first ray of sun"
                ),
                "camera": "50mm, pre-dawn blue light, golden horizon, poetic stillness",
                "emotion": "transcendent peace, the party didn't end — it became the sunrise",
                "setting": "marbella_afterparty",
                "costume_override": "afterparty_goddess",
                "hair_override": "post_party",
                "makeup_override": "smudged_rebel",
                "video_prompt": (
                    "woman walking barefoot on beach at dawn, cowboy hat "
                    "askew, chrome revolver dangling from finger, soap "
                    "bubbles drifting on sea breeze, pre-dawn purple and "
                    "gold sky, Mediterranean still as glass, glitter on "
                    "skin catching first light, transcendent peace"
                ),
            },
        ],
    },

    # ═══════════════════════════════════════════════════════════════════
    # SCENARIO 4: VELVET THRONE — Dark glamour VIP domination
    # ONE look throughout (velvet_empress). She never leaves the throne.
    # The story is power, not transformation. Camera does all the work.
    # ═══════════════════════════════════════════════════════════════════
    "velvet_throne": {
        "name": "Velvet Throne",
        "tagline": "She doesn't go to the party. The party comes to her.",
        "default_costume": "velvet_empress",
        "default_hair": "vintage_hollywood",
        "default_makeup": "dark_editorial",
        "beats": [
            {
                "id": "beat01",
                "name": "The Silhouette",
                "duration": "0-2s",
                "shot": "dramatic silhouette, backlit",
                "action": (
                    "a dark silhouette in the VIP booth doorway, the club "
                    "raging in neon behind her, only the diamond choker "
                    "catching light — two sharp glints in the darkness, "
                    "she hasn't stepped in yet but the room already knows "
                    "she's there"
                ),
                "camera": "50mm, extreme backlight, silhouette reveal, noir",
                "emotion": "mystery, dark power arriving, the room holds its breath",
                "setting": "marbella_club",
                "video_prompt": (
                    "dark silhouette in nightclub doorway, neon light "
                    "behind, diamond choker catching two points of light, "
                    "dramatic noir reveal, Marbella club atmosphere, "
                    "mystery and anticipation building"
                ),
            },
            {
                "id": "beat02",
                "name": "The Throne",
                "duration": "2-4s",
                "shot": "medium close-up, regal",
                "action": (
                    "seated in the center of the VIP booth like a throne, "
                    "deep burgundy velvet gown pooling around her, opera "
                    "gloves resting on the leather, champagne glass held "
                    "at lip level, looking over the rim with dark smoky "
                    "eyes, the diamond choker catching every flicker of "
                    "warm VIP light, completely still while chaos rages "
                    "beyond the velvet rope"
                ),
                "camera": "85mm f/1.4, warm champagne light, shallow DOF, Old Hollywood",
                "emotion": "absolute command through stillness, effortless dark glamour",
                "setting": "marbella_vip",
                "video_prompt": (
                    "woman seated in VIP booth like a throne, burgundy "
                    "velvet gown, diamond choker, champagne glass at lips, "
                    "warm golden sparkler light, Old Hollywood glamour, "
                    "total stillness amid club energy, Marbella VIP"
                ),
            },
            {
                "id": "beat03",
                "name": "The Weapon",
                "duration": "4-6s",
                "shot": "detail close-up, hands and gun",
                "action": (
                    "close-up of her opera-gloved hand lifting the chrome "
                    "revolver from the VIP table, ruby-inlaid grip catching "
                    "warm light, her fingers wrapping around it with slow "
                    "deliberate grace, the fur stole shifting on her bare "
                    "shoulder, lips barely curving into a dark smile"
                ),
                "camera": "100mm macro, extreme shallow DOF, warm intimate, tack sharp on gun",
                "emotion": "controlled menace wrapped in silk, beauty and danger merging",
                "setting": "marbella_vip",
                "video_prompt": (
                    "close-up of opera-gloved hand lifting chrome revolver, "
                    "ruby grip catching light, fur stole on bare shoulder, "
                    "dark smile forming, warm VIP booth light, intimate "
                    "detail shot, dangerous elegance"
                ),
            },
            {
                "id": "beat04",
                "name": "The Toast",
                "duration": "6-8s",
                "shot": "wide establishing, VIP kingdom",
                "action": (
                    "raising her champagne glass in a silent toast, the "
                    "chrome revolver resting casually on her shoulder like "
                    "a scepter, three beautiful women in the booth raising "
                    "their glasses in response, sparklers blazing on "
                    "champagne bottles, the whole VIP section glowing gold "
                    "while the dancefloor rages in cyan blur beyond"
                ),
                "camera": "35mm wide, warm vs cool contrast, VIP gold vs dance floor blue",
                "emotion": "she controls the room without standing up, silent toast as command",
                "setting": "marbella_vip",
                "video_prompt": (
                    "woman raising champagne glass in VIP booth, revolver "
                    "on shoulder, beautiful women toasting, sparklers "
                    "blazing, warm gold VIP light contrasting cool blue "
                    "dancefloor beyond, silent power, Marbella royalty"
                ),
            },
            {
                "id": "beat05",
                "name": "The Smile",
                "duration": "8-10s",
                "shot": "slow push-in, extreme close-up",
                "action": (
                    "extreme close-up pushing in on her face, dark "
                    "editorial makeup flawless, the single rhinestone "
                    "tear below her left eye catching a sparkler flash, "
                    "deep burgundy lips parting into a slow knowing smile, "
                    "soap bubbles drifting past from the dancefloor, "
                    "she looks directly into the lens and the whole ad "
                    "becomes a dare"
                ),
                "camera": "85mm slow push to extreme CU, sparkler flare, hypnotic",
                "emotion": "the final dare — she saw you watching and she doesn't mind",
                "setting": "marbella_vip",
                "video_prompt": (
                    "slow push-in on woman's face, dark editorial makeup, "
                    "rhinestone tear catching light, burgundy lips forming "
                    "knowing smile, soap bubbles drifting past, direct "
                    "eye contact with lens, hypnotic, intimate, Marbella "
                    "nightclub VIP, the final dare"
                ),
            },
        ],
    },
}


# ════════════════════════════════════════════════════════════════════════════
#
#   P R O M P T   A S S E M B L E R
#
# ════════════════════════════════════════════════════════════════════════════

TANIA_IDENTITY = (
    "taniarq woman, a breathtaking blonde woman with sharp jawline, "
    "piercing blue eyes"
)


MAX_PROMPT_CHARS = 1500  # Leonardo API hard limit


def assemble_prompt(
    beat: Dict[str, Any],
    costume_key: str,
    hair_key: str,
    makeup_key: str,
    setting_key: Optional[str] = None,
) -> str:
    """
    Assembles a complete Leonardo AI prompt from modular components.
    Auto-truncates to MAX_PROMPT_CHARS (1500) by progressively dropping
    lower-priority layers from the tail.

    Prompt architecture (order matters for AI attention — highest first):
    1. Shot type + camera (tells the AI what kind of image)
    2. Identity (Tania's face/body — locked by LoRA)
    3. Makeup (face details — close to identity)
    4. Hair (head area — pairs with face)
    5. Costume outfit (body — full outfit description)
    6. Costume accessories
    7. Costume prop
    8. Action (what she's doing)
    9. Setting description
    10. Setting lighting
    11. Setting extras (background characters)
    12. Technical (lens, film stock, quality)
    """
    costume = COSTUMES[costume_key]
    hair = HAIRSTYLES[hair_key]
    makeup = MAKEUPS[makeup_key]

    s_key = setting_key or beat.get("setting", "marbella_club")
    setting = SETTINGS[s_key]

    # Priority-ordered layers (last items get dropped first when over limit)
    layers = [
        f"ultra cinematic {beat['shot']} photograph",
        TANIA_IDENTITY,
        makeup["description"],
        hair["description"],
        costume["outfit"],
        costume["accessories"],
        costume["prop"],
        beat["action"],
        setting["description"],
        setting["lighting"],
        setting.get("extras", ""),
        beat["camera"] + ", ultra realistic, fashion photography masterpiece",
    ]

    # Build prompt, dropping from the tail if over limit
    while layers:
        prompt = ", ".join(p for p in layers if p.strip())
        if len(prompt) <= MAX_PROMPT_CHARS:
            return prompt
        layers.pop(-2)  # Drop extras/lighting/setting before technical tail

    return prompt[:MAX_PROMPT_CHARS]


# ════════════════════════════════════════════════════════════════════════════
#
#   G E N E R A T I O N   E N G I N E
#
# ════════════════════════════════════════════════════════════════════════════

def generate_beat(
    beat: Dict[str, Any],
    scenario: Dict[str, Any],
    costume_key: str,
    hair_key: str,
    makeup_key: str,
    setting_key: Optional[str] = None,
    dry_run: bool = False,
    enable_upscale: bool = True,
    enable_video: bool = False,
) -> Dict[str, Any]:
    """Generate a single beat's image through the full quality pipeline."""

    prompt = assemble_prompt(beat, costume_key, hair_key, makeup_key, setting_key)

    result = {
        "beat_id": beat["id"],
        "beat_name": beat["name"],
        "scenario": scenario["name"],
        "costume": COSTUMES[costume_key]["name"],
        "hair": HAIRSTYLES[hair_key]["name"],
        "makeup": MAKEUPS[makeup_key]["name"],
        "setting": SETTINGS[setting_key or beat.get("setting", "marbella_club")]["name"],
        "prompt_length": len(prompt),
        "prompt": prompt,
        "video_prompt": beat.get("video_prompt", ""),
    }

    if dry_run:
        result["status"] = "DRY_RUN"
        print(f"\n{'═' * 70}")
        print(f"  BEAT {beat['id'].upper()}: {beat['name']}")
        print(f"  {beat['duration']} — {beat['emotion']}")
        print(f"{'─' * 70}")
        print(f"  Costume: {COSTUMES[costume_key]['name']}")
        print(f"  Hair:    {HAIRSTYLES[hair_key]['name']}")
        print(f"  Makeup:  {MAKEUPS[makeup_key]['name']}")
        print(f"  Setting: {SETTINGS[setting_key or beat.get('setting', 'marbella_club')]['name']}")
        print(f"{'─' * 70}")
        print(f"  Prompt ({len(prompt)} chars):")
        words = prompt.split()
        line = "  "
        for w in words:
            if len(line) + len(w) > 68:
                print(line)
                line = "  " + w
            else:
                line += " " + w if line.strip() else "  " + w
        if line.strip():
            print(line)
        print(f"{'═' * 70}")
        return result

    # ── LIVE GENERATION ─────────────────────────────────────────────
    client = LeonardoClient(output_dir=str(OUTPUT_DIR / "images"))
    quality_gate = ImageQualityGate()

    payload = {
        "prompt": prompt,
        "negative_prompt": ULTRA_NEGATIVE,
        "modelId": "b2614463-296c-462a-9586-aafdb8f00e36",  # Flux Dev
        "width": 832,
        "height": 1472,  # 9:16 vertical
        "num_images": 2,  # Flux Dev max = 2 per call
        "public": False,
        # NOTE: alchemy=True is NOT supported on Flux Dev
        "userElements": [
            {"userLoraId": TANIA_ELEMENT_ID, "weight": ELEMENT_WEIGHT}
        ],
    }

    print(f"\n  Generating {beat['id']}: {beat['name']}...")

    try:
        response = requests.post(
            f"{BASE}/generations",
            headers=headers,
            json=payload,
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
        generation_id = data.get("sdGenerationJob", {}).get("generationId", "")

        if not generation_id:
            result["status"] = "FAILED"
            result["error"] = f"No generation ID: {data}"
            return result

        result["generation_id"] = generation_id
        result["cost"] = data.get("sdGenerationJob", {}).get("apiCreditCost")
        print(f"  Submitted: {generation_id} (cost: {result['cost']})")

        # Poll for completion
        images_data = _poll_generation(generation_id)
        if not images_data:
            result["status"] = "POLL_FAILED"
            return result

        # Download all images
        downloaded = []
        for img_data in images_data:
            img = client._download_image_sync(img_data, generation_id)
            if img:
                downloaded.append(img)

        if not downloaded:
            result["status"] = "DOWNLOAD_FAILED"
            return result

        result["images_generated"] = len(downloaded)

        # ── Quality Gate ────────────────────────────────────────────
        best_image = None
        best_verdict = None
        best_score = -1

        for i, img in enumerate(downloaded):
            image_path = img.webp_path or img.local_path
            if not image_path:
                continue

            verdict = quality_gate.evaluate(image_path)
            print(f"    Image {i+1}/{len(downloaded)}: score={verdict.composite_score:.3f} "
                  f"{'PASS' if verdict.should_upscale else 'FAIL'}")

            if verdict.should_upscale and verdict.composite_score > best_score:
                best_image = img
                best_verdict = verdict
                best_score = verdict.composite_score

        if best_image:
            result["quality_passed"] = True
            result["quality_score"] = best_verdict.composite_score
            result["selected_image_id"] = best_image.image_id
            result["selected_image_path"] = best_image.webp_path or best_image.local_path

            # ── Upscale ─────────────────────────────────────────────
            if enable_upscale:
                print(f"  Upscaling {best_image.image_id}...")
                upscaled = client.upscale(
                    generated_image_id=best_image.image_id,
                    style="REALISTIC",
                    upscale_multiplier=2.0,
                    creativity_strength=3,
                    similarity=8,
                )
                if upscaled:
                    result["upscaled"] = True
                    result["upscaled_path"] = upscaled.webp_path or upscaled.local_path
                    result["upscaled_dimensions"] = f"{upscaled.width}x{upscaled.height}"
                    print(f"  Upscaled: {upscaled.width}x{upscaled.height}")

                    if enable_video and beat.get("video_prompt"):
                        print(f"  Generating video...")
                        video = client.generate_video(
                            image_id=upscaled.image_id or best_image.image_id,
                            motion_prompt=beat["video_prompt"],
                        )
                        if video:
                            result["video"] = video
                            print(f"  Video: {video.get('local_path')}")
                else:
                    result["upscaled"] = False
                    print(f"  Upscale failed — using base image")
        else:
            result["quality_passed"] = False
            print(f"  ALL {len(downloaded)} images failed quality gate")

            # ── Phoenix Repair ──────────────────────────────────────
            repair_source = downloaded[0]
            print(f"  Phoenix repair on {repair_source.image_id}...")

            repair_candidates = client.repair_candidates(
                base_image_id=repair_source.image_id,
                repair_prompt=(
                    "flawless anatomical hands, correct finger count, "
                    "straight weapon geometry, perfect facial symmetry"
                ),
            )

            for i, img in enumerate(repair_candidates):
                image_path = img.webp_path or img.local_path
                if not image_path:
                    continue
                verdict = quality_gate.evaluate(image_path)
                print(f"    Repair {i+1}/{len(repair_candidates)}: "
                      f"score={verdict.composite_score:.3f} "
                      f"{'PASS' if verdict.should_upscale else 'FAIL'}")
                if verdict.should_upscale:
                    best_image = img
                    result["repair_succeeded"] = True
                    result["quality_passed"] = True
                    result["quality_score"] = verdict.composite_score
                    break

            if not best_image:
                result["status"] = "QUALITY_REJECTED"
                result["repair_succeeded"] = False

        result["status"] = result.get("status", "COMPLETE")

    except Exception as e:
        result["status"] = "ERROR"
        result["error"] = str(e)
        print(f"  ERROR: {e}")

    return result


def _poll_generation(generation_id: str) -> list:
    """Poll for generation completion."""
    for attempt in range(60):
        time.sleep(min(3.0 * (1.2 ** attempt), 10))
        try:
            resp = requests.get(
                f"{BASE}/generations/{generation_id}",
                headers=headers,
                timeout=15,
            )
            resp.raise_for_status()
            gen = resp.json().get("generations_by_pk", {})
            status = gen.get("status", "")
            if status == "COMPLETE":
                images = gen.get("generated_images", [])
                print(f"  Complete: {len(images)} images")
                return images
            elif status == "FAILED":
                print(f"  Generation failed: {gen.get('failReason')}")
                return []
        except Exception as e:
            if attempt % 5 == 0:
                print(f"  Poll {attempt}: {e}")
    print(f"  Timed out")
    return []


# ════════════════════════════════════════════════════════════════════════════
#
#   C A M P A I G N   R U N N E R
#
# ════════════════════════════════════════════════════════════════════════════

def run_campaign(
    scenario_key: str = "queen_of_the_night",
    costume_override: Optional[str] = None,
    hair_override: Optional[str] = None,
    makeup_override: Optional[str] = None,
    setting_override: Optional[str] = None,
    beat_filter: Optional[int] = None,
    dry_run: bool = False,
    enable_upscale: bool = True,
    enable_video: bool = False,
) -> Dict[str, Any]:
    """Run a full scenario or single beat."""

    scenario = SCENARIOS[scenario_key]
    print(f"\n{'═' * 70}")
    print(f"  {scenario['name']}")
    print(f"  \"{scenario['tagline']}\"")
    print(f"  {'DRY RUN' if dry_run else 'LIVE GENERATION'}")
    print(f"{'═' * 70}")

    campaign_result = {
        "scenario": scenario_key,
        "name": scenario["name"],
        "tagline": scenario["tagline"],
        "timestamp": datetime.now().isoformat(),
        "dry_run": dry_run,
        "beats": [],
        "total_cost": 0,
    }

    beats = scenario["beats"]
    if beat_filter is not None:
        beats = [b for b in beats if int(b["id"].replace("beat", "").lstrip("0") or "0") == beat_filter]

    for beat in beats:
        c_key = costume_override or beat.get("costume_override") or scenario["default_costume"]
        h_key = hair_override or beat.get("hair_override") or scenario["default_hair"]
        m_key = makeup_override or beat.get("makeup_override") or scenario["default_makeup"]
        s_key = setting_override or beat.get("setting")

        beat_result = generate_beat(
            beat=beat,
            scenario=scenario,
            costume_key=c_key,
            hair_key=h_key,
            makeup_key=m_key,
            setting_key=s_key,
            dry_run=dry_run,
            enable_upscale=enable_upscale,
            enable_video=enable_video,
        )

        campaign_result["beats"].append(beat_result)
        campaign_result["total_cost"] += beat_result.get("cost", 0) or 0

    manifest_path = LOG_DIR / f"campaign_{scenario_key}_{int(time.time())}.json"
    manifest_path.write_text(json.dumps(campaign_result, indent=2, default=str))
    print(f"\n  Manifest saved: {manifest_path}")

    return campaign_result


def list_options():
    """Print all available options."""
    print(f"\n{'═' * 70}")
    print(f"  TANIA AD CAMPAIGN — MARBELLA NIGHTS")
    print(f"  Available Options")
    print(f"{'═' * 70}")

    print(f"\n  SCENARIOS ({len(SCENARIOS)}):")
    for k, v in SCENARIOS.items():
        print(f"    {k:25s} — {v['name']}")
        print(f"    {'':25s}   \"{v['tagline']}\"")

    print(f"\n  COSTUMES ({len(COSTUMES)}):")
    for k, v in COSTUMES.items():
        print(f"    {k:25s} — {v['name']}")

    print(f"\n  HAIRSTYLES ({len(HAIRSTYLES)}):")
    for k, v in HAIRSTYLES.items():
        print(f"    {k:25s} — {v['name']}")

    print(f"\n  MAKEUPS ({len(MAKEUPS)}):")
    for k, v in MAKEUPS.items():
        print(f"    {k:25s} — {v['name']}")

    print(f"\n  SETTINGS ({len(SETTINGS)}):")
    for k, v in SETTINGS.items():
        print(f"    {k:25s} — {v['name']}")

    total = len(COSTUMES) * len(HAIRSTYLES) * len(MAKEUPS) * len(SETTINGS) * len(SCENARIOS)
    print(f"\n  TOTAL UNIQUE COMBINATIONS: {total:,}")
    print(f"{'═' * 70}")


# ════════════════════════════════════════════════════════════════════════════
#
#   C L I
#
# ════════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="TANIA — 10-Second Ad Campaign Generator (Marbella Nights)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --list                                      Show all options
  %(prog)s --dry-run                                   Preview default scenario
  %(prog)s --scenario golden_hour --dry-run            Sunset-to-club scenario
  %(prog)s --scenario cosmic_afterparty --dry-run      Afterparty at dawn
  %(prog)s --scenario velvet_throne --dry-run            Dark VIP domination
  %(prog)s --beat 2 --costume pool_queen               Generate beat 2 poolside
  %(prog)s --costume velvet_empress --hair vintage_hollywood  Override all beats
        """,
    )
    parser.add_argument("--list", action="store_true", help="List all available options")
    parser.add_argument("--scenario", default="queen_of_the_night", choices=list(SCENARIOS.keys()))
    parser.add_argument("--costume", choices=list(COSTUMES.keys()), help="Override costume")
    parser.add_argument("--hair", choices=list(HAIRSTYLES.keys()), help="Override hairstyle")
    parser.add_argument("--makeup", choices=list(MAKEUPS.keys()), help="Override makeup")
    parser.add_argument("--setting", choices=list(SETTINGS.keys()), help="Override setting")
    parser.add_argument("--beat", type=int, help="Generate only this beat (1-5)")
    parser.add_argument("--dry-run", action="store_true", help="Preview prompts only")
    parser.add_argument("--enable-upscale", action="store_true", default=True)
    parser.add_argument("--no-upscale", action="store_true", help="Skip upscaling")
    parser.add_argument("--enable-video", action="store_true", help="Generate Motion videos")

    args = parser.parse_args()

    if args.list:
        list_options()
        return

    run_campaign(
        scenario_key=args.scenario,
        costume_override=args.costume,
        hair_override=args.hair,
        makeup_override=args.makeup,
        setting_override=args.setting,
        beat_filter=args.beat,
        dry_run=args.dry_run,
        enable_upscale=not args.no_upscale,
        enable_video=args.enable_video,
    )


if __name__ == "__main__":
    main()
