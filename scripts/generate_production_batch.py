"""
Production batch image generation for Red.Builders using PhotoReal V2.

Generates 2-3 images per service (14 services) = ~35-40 images.
Each uses the new dynamic prompt builder with PhotoReal V2 + Kino XL.
"""

import json
import os
import sys
import time
import requests
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.image_pipeline.prompt_builder import PromptBuilder, LeonardoPrompt
from src.image_pipeline.page_analyzer import PageUnderstanding
from src.image_pipeline.intent_classifier import IntentProfile, ArticleType, UserGoal
from src.image_pipeline.image_decisioner import ImageDecision, ImageType, CompositionApproach

API_KEY = "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1"
BASE = "https://cloud.leonardo.ai/api/rest/v1"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "production_v2"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

headers = {
    "accept": "application/json",
    "content-type": "application/json",
    "authorization": f"Bearer {API_KEY}",
}

builder = PromptBuilder()

# ── Service definitions ──────────────────────────────────────────────
# Each service gets 2-3 variants with different image types and compositions

BATCH = [
    # === LOFT CONVERSION (3 images) ===
    {
        "name": "loft-hero",
        "page_id": "loft-conversion-hero",
        "subject": "Loft Conversion London",
        "url": "https://redbuilt.co.uk/services/loft-conversion",
        "themes": ["loft conversion", "dormer", "Victorian terrace", "extra bedroom"],
        "image_type": ImageType.ARCHITECTURAL_SCENE,
        "composition": CompositionApproach.RULE_OF_THIRDS,
        "focal": "completed loft conversion bedroom",
    },
    {
        "name": "loft-editorial",
        "page_id": "loft-conversion-editorial",
        "subject": "Loft Conversion London",
        "url": "https://redbuilt.co.uk/services/loft-conversion",
        "themes": ["loft conversion", "dormer", "skylights", "natural light"],
        "image_type": ImageType.EDITORIAL_HERO,
        "composition": CompositionApproach.WIDE_PANORAMIC,
        "focal": "loft conversion with skylights",
    },
    {
        "name": "loft-detail",
        "page_id": "loft-conversion-detail",
        "subject": "Loft Conversion London",
        "url": "https://redbuilt.co.uk/services/loft-conversion",
        "themes": ["loft conversion", "built-in storage", "eaves"],
        "image_type": ImageType.PRODUCT_RENDER,
        "composition": CompositionApproach.CLOSE_UP_DETAIL,
        "focal": "built-in wardrobe under eaves",
    },

    # === EXTENSION (3 images) ===
    {
        "name": "extension-hero",
        "page_id": "extension-hero-rear",
        "subject": "House Extensions London",
        "url": "https://redbuilt.co.uk/services/extension",
        "themes": ["rear extension", "bi-fold doors", "open plan", "kitchen diner"],
        "image_type": ImageType.ARCHITECTURAL_SCENE,
        "composition": CompositionApproach.WIDE_PANORAMIC,
        "focal": "completed rear extension",
    },
    {
        "name": "extension-side-return",
        "page_id": "extension-side-return",
        "subject": "Side Return Extension",
        "url": "https://redbuilt.co.uk/services/side-return-extension",
        "themes": ["side return", "glazed roof", "kitchen", "natural light"],
        "image_type": ImageType.EDITORIAL_HERO,
        "composition": CompositionApproach.LAYERED_DEPTH,
        "focal": "side return extension with glazed roof",
    },
    {
        "name": "extension-exterior",
        "page_id": "extension-exterior-view",
        "subject": "House Extension Exterior",
        "url": "https://redbuilt.co.uk/services/extension",
        "themes": ["glass extension", "period property", "contemporary design"],
        "image_type": ImageType.ENVIRONMENTAL_CONTEXT,
        "composition": CompositionApproach.RULE_OF_THIRDS,
        "focal": "glass box extension on period house",
    },

    # === BASEMENT (2 images) ===
    {
        "name": "basement-luxury",
        "page_id": "basement-conversion-luxury",
        "subject": "Basement Conversion London",
        "url": "https://redbuilt.co.uk/services/basement-conversion",
        "themes": ["basement conversion", "lightwell", "townhouse", "luxury"],
        "image_type": ImageType.ARCHITECTURAL_SCENE,
        "composition": CompositionApproach.LAYERED_DEPTH,
        "focal": "luxury basement living space",
    },
    {
        "name": "basement-cinema",
        "page_id": "basement-home-cinema",
        "subject": "Basement Home Cinema",
        "url": "https://redbuilt.co.uk/services/basement-conversion",
        "themes": ["basement", "home cinema", "acoustic panels", "tiered seating"],
        "image_type": ImageType.FEATURE_IMAGE,
        "composition": CompositionApproach.CENTERED_SUBJECT,
        "focal": "basement home cinema room",
    },

    # === KITCHEN (2 images) ===
    {
        "name": "kitchen-luxury",
        "page_id": "kitchen-luxury-island",
        "subject": "Kitchen Extension London",
        "url": "https://redbuilt.co.uk/services/kitchen-extension",
        "themes": ["kitchen extension", "marble island", "bi-fold doors", "open plan"],
        "image_type": ImageType.EDITORIAL_HERO,
        "composition": CompositionApproach.RULE_OF_THIRDS,
        "focal": "luxury kitchen with marble island",
    },
    {
        "name": "kitchen-shaker",
        "page_id": "kitchen-shaker-style",
        "subject": "Kitchen Design London",
        "url": "https://redbuilt.co.uk/services/kitchen-extension",
        "themes": ["kitchen", "shaker style", "sage green", "brass handles"],
        "image_type": ImageType.FEATURE_IMAGE,
        "composition": CompositionApproach.WIDE_PANORAMIC,
        "focal": "shaker-style kitchen in period house",
    },

    # === BATHROOM (2 images) ===
    {
        "name": "bathroom-ensuite",
        "page_id": "bathroom-luxury-ensuite",
        "subject": "Bathroom Renovation London",
        "url": "https://redbuilt.co.uk/services/bathroom-renovation",
        "themes": ["bathroom renovation", "ensuite", "rainfall shower", "luxury"],
        "image_type": ImageType.ARCHITECTURAL_SCENE,
        "composition": CompositionApproach.CENTERED_SUBJECT,
        "focal": "luxury ensuite bathroom",
    },
    {
        "name": "bathroom-period",
        "page_id": "bathroom-victorian-period",
        "subject": "Period Bathroom Renovation",
        "url": "https://redbuilt.co.uk/services/bathroom-renovation",
        "themes": ["bathroom", "Victorian", "roll-top bath", "metro tiles"],
        "image_type": ImageType.FEATURE_IMAGE,
        "composition": CompositionApproach.RULE_OF_THIRDS,
        "focal": "Victorian-style family bathroom",
    },

    # === JOINERY (2 images) ===
    {
        "name": "joinery-wardrobes",
        "page_id": "joinery-fitted-wardrobes",
        "subject": "Bespoke Joinery London",
        "url": "https://redbuilt.co.uk/services/joinery",
        "themes": ["bespoke joinery", "fitted wardrobes", "eaves storage"],
        "image_type": ImageType.PRODUCT_RENDER,
        "composition": CompositionApproach.CENTERED_SUBJECT,
        "focal": "fitted wardrobes in loft conversion",
    },
    {
        "name": "joinery-alcove",
        "page_id": "joinery-alcove-shelving",
        "subject": "Bespoke Shelving London",
        "url": "https://redbuilt.co.uk/services/joinery",
        "themes": ["joinery", "alcove shelving", "fireplace", "bookshelves"],
        "image_type": ImageType.FEATURE_IMAGE,
        "composition": CompositionApproach.SYMMETRICAL,
        "focal": "alcove bookshelves flanking fireplace",
    },

    # === NEW BUILD (2 images) ===
    {
        "name": "newbuild-exterior",
        "page_id": "newbuild-contemporary",
        "subject": "New Build Homes London",
        "url": "https://redbuilt.co.uk/services/new-build",
        "themes": ["new build", "contemporary", "residential", "modern design"],
        "image_type": ImageType.ARCHITECTURAL_SCENE,
        "composition": CompositionApproach.RULE_OF_THIRDS,
        "focal": "completed contemporary new-build house",
    },
    {
        "name": "newbuild-interior",
        "page_id": "newbuild-open-plan",
        "subject": "New Build Interior London",
        "url": "https://redbuilt.co.uk/services/new-build",
        "themes": ["new build", "open plan", "modern kitchen", "contemporary"],
        "image_type": ImageType.EDITORIAL_HERO,
        "composition": CompositionApproach.WIDE_PANORAMIC,
        "focal": "new-build open plan living space",
    },

    # === GARAGE CONVERSION (1 image) ===
    {
        "name": "garage-office",
        "page_id": "garage-conversion-office",
        "subject": "Garage Conversion London",
        "url": "https://redbuilt.co.uk/services/garage-conversion",
        "themes": ["garage conversion", "home office", "glass doors"],
        "image_type": ImageType.FEATURE_IMAGE,
        "composition": CompositionApproach.CENTERED_SUBJECT,
        "focal": "garage converted to home office",
    },

    # === COMMERCIAL (2 images) ===
    {
        "name": "commercial-office",
        "page_id": "commercial-office-fitout",
        "subject": "Commercial Fit-Out London",
        "url": "https://redbuilt.co.uk/services/commercial-fit-out",
        "themes": ["commercial fit-out", "office", "workspace", "modern"],
        "image_type": ImageType.ARCHITECTURAL_SCENE,
        "composition": CompositionApproach.WIDE_PANORAMIC,
        "focal": "modern office fit-out",
    },
    {
        "name": "commercial-restaurant",
        "page_id": "commercial-restaurant-fitout",
        "subject": "Restaurant Fit-Out London",
        "url": "https://redbuilt.co.uk/services/commercial-fit-out",
        "themes": ["restaurant fit-out", "hospitality", "bar", "industrial chic"],
        "image_type": ImageType.EDITORIAL_HERO,
        "composition": CompositionApproach.LAYERED_DEPTH,
        "focal": "restaurant interior after fit-out",
    },

    # === PERIOD PROPERTY (2 images) ===
    {
        "name": "period-hallway",
        "page_id": "period-property-hallway",
        "subject": "Period Property Renovation London",
        "url": "https://redbuilt.co.uk/services/period-property-renovation",
        "themes": ["period property", "Victorian", "restoration", "heritage"],
        "image_type": ImageType.ARCHITECTURAL_SCENE,
        "composition": CompositionApproach.LAYERED_DEPTH,
        "focal": "restored Victorian hallway",
    },
    {
        "name": "period-reception",
        "page_id": "period-property-reception",
        "subject": "Period Property Interior",
        "url": "https://redbuilt.co.uk/services/period-property-renovation",
        "themes": ["period property", "Georgian", "fireplace", "cornicing"],
        "image_type": ImageType.FEATURE_IMAGE,
        "composition": CompositionApproach.SYMMETRICAL,
        "focal": "Georgian reception room after renovation",
    },

    # === STRUCTURAL (2 images) ===
    {
        "name": "structural-steelwork",
        "page_id": "structural-rsj-installation",
        "subject": "Structural Works London",
        "url": "https://redbuilt.co.uk/services/structural-works",
        "themes": ["structural works", "RSJ", "steel beam", "load-bearing wall"],
        "image_type": ImageType.FEATURE_IMAGE,
        "composition": CompositionApproach.CENTERED_SUBJECT,
        "focal": "steel beam installation in Victorian house",
    },
    {
        "name": "structural-underpinning",
        "page_id": "structural-underpinning-work",
        "subject": "Underpinning London",
        "url": "https://redbuilt.co.uk/services/structural-works",
        "themes": ["underpinning", "foundation", "structural engineering"],
        "image_type": ImageType.ENVIRONMENTAL_CONTEXT,
        "composition": CompositionApproach.RULE_OF_THIRDS,
        "focal": "underpinning works on London property",
    },

    # === PLANNING (1 image) ===
    {
        "name": "planning-consultation",
        "page_id": "planning-permission-service",
        "subject": "Planning Permission London",
        "url": "https://redbuilt.co.uk/services/planning-permission",
        "themes": ["planning permission", "architectural drawings", "building regulations"],
        "image_type": ImageType.FEATURE_IMAGE,
        "composition": CompositionApproach.FLAT_LAY,
        "focal": "architectural plans and drawings",
    },

    # === REFURBISHMENT (2 images) ===
    {
        "name": "refurb-completed",
        "page_id": "refurbishment-whole-house",
        "subject": "House Refurbishment London",
        "url": "https://redbuilt.co.uk/services/house-refurbishment",
        "themes": ["refurbishment", "whole house", "renovation", "transformation"],
        "image_type": ImageType.EDITORIAL_HERO,
        "composition": CompositionApproach.WIDE_PANORAMIC,
        "focal": "completed whole-house refurbishment",
    },
    {
        "name": "refurb-before-after",
        "page_id": "refurbishment-transformation",
        "subject": "House Renovation London",
        "url": "https://redbuilt.co.uk/services/house-refurbishment",
        "themes": ["renovation", "transformation", "before after", "modernisation"],
        "image_type": ImageType.FEATURE_IMAGE,
        "composition": CompositionApproach.RULE_OF_THIRDS,
        "focal": "renovated living space",
    },

    # === LONDON AREA PAGES (2 images) ===
    {
        "name": "london-streetscape",
        "page_id": "london-residential-street",
        "subject": "London Residential Construction",
        "url": "https://redbuilt.co.uk/areas/london",
        "themes": ["London", "Victorian terrace", "residential street", "construction"],
        "image_type": ImageType.ENVIRONMENTAL_CONTEXT,
        "composition": CompositionApproach.WIDE_PANORAMIC,
        "focal": "London Victorian terraced street with modern extensions",
    },
    {
        "name": "london-aerial",
        "page_id": "london-aerial-rooftops",
        "subject": "London Loft Conversions Aerial",
        "url": "https://redbuilt.co.uk/areas/london",
        "themes": ["London", "rooftops", "loft conversion", "aerial view"],
        "image_type": ImageType.ENVIRONMENTAL_CONTEXT,
        "composition": CompositionApproach.BIRD_EYE,
        "focal": "London rooftops with loft conversions",
    },

    # === BLOG/EDITORIAL (3 images) ===
    {
        "name": "blog-site-meeting",
        "page_id": "blog-construction-meeting",
        "subject": "Construction Site Meeting",
        "url": "https://redbuilt.co.uk/blog/planning-your-extension",
        "themes": ["site meeting", "project manager", "client consultation"],
        "image_type": ImageType.EDITORIAL_HERO,
        "composition": CompositionApproach.RULE_OF_THIRDS,
        "focal": "site meeting between builder and client",
    },
    {
        "name": "blog-tools-flatlay",
        "page_id": "blog-construction-tools",
        "subject": "Construction Tools and Plans",
        "url": "https://redbuilt.co.uk/blog/choosing-right-builder",
        "themes": ["construction tools", "plans", "measuring", "building"],
        "image_type": ImageType.FEATURE_IMAGE,
        "composition": CompositionApproach.FLAT_LAY,
        "focal": "construction tools and architectural plans",
    },
    {
        "name": "blog-team-portrait",
        "page_id": "blog-team-construction",
        "subject": "Construction Team London",
        "url": "https://redbuilt.co.uk/about/our-team",
        "themes": ["construction team", "builders", "professional", "London"],
        "image_type": ImageType.EDITORIAL_HERO,
        "composition": CompositionApproach.CENTERED_SUBJECT,
        "focal": "professional construction team",
    },
]


def build_prompt_for_batch_item(item: dict) -> LeonardoPrompt:
    """Build a LeonardoPrompt from a batch item definition."""
    pu = PageUnderstanding()
    pu.page_id = item["page_id"]
    pu.primary_subject = item["subject"]
    pu.primary_subject_category = "construction"
    pu.topic_cluster = "residential_construction"
    pu.key_themes = item["themes"]
    pu.url = item["url"]
    pu.dominant_imagery_words = ["professional", "premium", "London"]
    pu.avoid_in_visuals = []

    ip = IntentProfile()
    ip.article_type = ArticleType.LANDING_PAGE
    ip.primary_user_goal = UserGoal.EVALUATE

    dec = ImageDecision()
    dec.image_type = item["image_type"]
    dec.composition = item["composition"]
    dec.focal_subject = item["focal"]
    dec.supporting_elements = item["themes"][:2]
    dec.atmosphere = "professional, premium quality"
    dec.width = 1472
    dec.height = 832
    dec.abstraction_level = "low"
    dec.should_generate = True
    dec.decision_rationale = f"Production image for {item['name']}"

    return builder.build(
        page_understanding=pu,
        intent_profile=ip,
        image_decision=dec,
    )


def generate_and_download(prompt: LeonardoPrompt, name: str) -> dict:
    """Submit generation, poll, download, return result."""
    payload = prompt.to_api_payload()

    # Submit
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

                # Download first image
                img_url = images[0].get("url", "")
                img_id = images[0].get("id", "")
                if not img_url:
                    return {"name": name, "error": "No image URL", "gen_id": gen_id}

                img_resp = requests.get(img_url, timeout=60)
                filename = f"{name}.jpg"
                filepath = OUTPUT_DIR / filename
                filepath.write_bytes(img_resp.content)

                return {
                    "name": name,
                    "filename": filename,
                    "gen_id": gen_id,
                    "image_id": img_id,
                    "url": img_url,
                    "cost": cost,
                    "size_kb": len(img_resp.content) // 1024,
                    "prompt": prompt.prompt,
                    "model": prompt.model_name,
                    "preset_style": prompt.preset_style,
                }

            elif status == "FAILED":
                return {"name": name, "error": "Generation failed", "gen_id": gen_id}

        except Exception as e:
            print(f"    Poll error (attempt {attempt+1}): {e}")
            time.sleep(5)

    return {"name": name, "error": "Timeout after 60 polls", "gen_id": gen_id}


def main():
    print(f"Generating {len(BATCH)} production images for Red.Builders")
    print(f"Output: {OUTPUT_DIR}")
    print(f"Model: PhotoReal V2 + Kino XL")
    print(f"{'=' * 60}")

    results = []
    total_cost = 0
    failures = 0

    for i, item in enumerate(BATCH):
        print(f"\n[{i+1}/{len(BATCH)}] {item['name']}")

        # Build prompt
        prompt = build_prompt_for_batch_item(item)
        print(f"  Prompt ({len(prompt.prompt.split())} words): {prompt.prompt[:100]}...")
        print(f"  Model: {prompt.model_name}, Preset: {prompt.preset_style}")

        # Generate
        result = generate_and_download(prompt, item["name"])

        if "error" in result:
            print(f"  ERROR: {result['error']}")
            failures += 1
        else:
            print(f"  OK: {result['filename']} ({result['size_kb']} KB, {result['cost']} credits)")
            total_cost += result.get("cost", 0)

        results.append(result)

        # Rate limiting: 1 second between requests
        time.sleep(1)

    # Save manifest
    manifest_path = OUTPUT_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(results, indent=2), encoding="utf-8")

    print(f"\n{'=' * 60}")
    print(f"Complete: {len(BATCH) - failures}/{len(BATCH)} succeeded")
    print(f"Failures: {failures}")
    print(f"Total cost: {total_cost} credits")
    print(f"Manifest: {manifest_path}")


if __name__ == "__main__":
    main()
