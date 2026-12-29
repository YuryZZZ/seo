"""Generate the 3 missing blog images that didn't complete in the original batch."""

import json
import os
import sys
import time
import requests
from pathlib import Path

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

BATCH = [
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
    payload = prompt.to_api_payload()

    resp = requests.post(f"{BASE}/generations", headers=headers, json=payload, timeout=30)
    if resp.status_code != 200:
        return {"name": name, "error": f"API {resp.status_code}: {resp.text[:200]}"}

    data = resp.json()
    gen_id = data.get("sdGenerationJob", {}).get("generationId", "")
    cost = data.get("sdGenerationJob", {}).get("apiCreditCost", 0)

    if not gen_id:
        return {"name": name, "error": f"No generation ID: {data}"}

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
    print(f"Generating {len(BATCH)} missing blog images")
    print(f"Output: {OUTPUT_DIR}")
    print(f"{'=' * 60}")

    results = []
    for i, item in enumerate(BATCH):
        print(f"\n[{i+1}/{len(BATCH)}] {item['name']}")
        prompt = build_prompt_for_batch_item(item)
        print(f"  Prompt ({len(prompt.prompt.split())} words): {prompt.prompt[:100]}...")
        print(f"  Model: {prompt.model_name}, Preset: {prompt.preset_style}")

        result = generate_and_download(prompt, item["name"])

        if "error" in result:
            print(f"  ERROR: {result['error']}")
        else:
            print(f"  OK: {result['filename']} ({result['size_kb']} KB, {result['cost']} credits)")

        results.append(result)
        time.sleep(1)

    # Save blog manifest
    manifest_path = OUTPUT_DIR / "blog_manifest.json"
    manifest_path.write_text(json.dumps(results, indent=2), encoding="utf-8")

    successes = [r for r in results if "error" not in r]
    print(f"\n{'=' * 60}")
    print(f"Complete: {len(successes)}/{len(BATCH)} succeeded")
    print(f"Results saved: {manifest_path}")


if __name__ == "__main__":
    main()
