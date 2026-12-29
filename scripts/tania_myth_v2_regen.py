"""
Regenerate 2 weak frames (01 Goddess Emerges, 04 World Reacts)
that failed Visual Trinity audit.

01: Was too tight close-up, missing girls + bubbles + gun
04: Missing bubbles and gun

Both MUST have: Tania center + Bubbles visible + Girls visible + Gun visible
"""
import json, time, requests
from pathlib import Path

API_KEY = "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1"
BASE = "https://cloud.leonardo.ai/api/rest/v1"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "tania_myth_v2"
CLIPS_DIR = OUTPUT_DIR / "video_clips"

headers = {"accept": "application/json", "content-type": "application/json",
           "authorization": f"Bearer {API_KEY}"}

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

REGEN = [
    # 01 — GODDESS EMERGES: pull back to medium shot, show Trinity
    {
        "name": "myth2-01-goddess-emerges",
        "prompt": (
            "ultra cinematic medium shot, blonde cowboy queen with galaxy "
            "double exposure on her skin, nebula glowing purple and gold "
            "across her face and body, black cowboy hat with gold chain, "
            "glossy red lips, blue eyes, gold chain necklace, "
            "wearing luxurious fitted black dress with silver fringe, "
            "HUGE perfectly straight chrome revolver held at her hip "
            "with correct hand anatomy, the gun glinting with light, "
            "dozens of large iridescent soap bubbles floating all around "
            "her catching prismatic rainbow light from the disco ball, "
            "three beautiful women in sparkly rhinestone cowboy outfits "
            "and holographic cowboy hats visible behind her dancing "
            "in warm golden party bokeh, "
            "dark cosmic background fading into nightclub, "
            "neon magenta rim light on her hat brim, "
            "mysterious hypnotic slow reveal energy, "
            "ARRI Alexa 65 85mm, shallow depth of field, "
            "high fashion editorial, ultra realistic"
        ),
        "video_prompt": (
            "cosmic double exposure woman slowly emerging from darkness, "
            "nebula swirling on skin, soap bubbles drifting through "
            "foreground, glitter particles falling, party girls dancing "
            "in background, chrome revolver glinting, hypnotic reveal"
        ),
    },

    # 04 — WORLD REACTS: wider, bubbles everywhere, gun visible
    {
        "name": "myth2-04-world-reacts",
        "prompt": (
            "ultra cinematic wide party photograph, blonde cowboy queen "
            "with sharp jawline, glossy red lips, blue eyes, black "
            "cowboy hat with gold chain, gold chain necklace, "
            "wearing luxurious fitted black dress with massive "
            "silver concho belt, the HUGE chrome revolver held loosely "
            "in her right hand at her side with correct hand anatomy, "
            "she stands center-frame surrounded by the insane party, "
            "hundreds of iridescent soap bubbles floating everywhere "
            "like magical snow filling the entire scene, each bubble "
            "catching disco light creating rainbow prismatic reflections, "
            "seven gorgeous women in sparkly rhinestone disco rodeo "
            "outfits with holographic cowboy hats dancing laughing "
            "reaching up to touch the floating bubbles, "
            "champagne spraying, disco ball overhead scattering light, "
            "gold confetti and glitter in the air, laser beams magenta "
            "and cyan, marbella beach club luxury energy, "
            "ARRI Alexa 65 28mm wide angle, warm golden lighting, "
            "pure euphoric beautiful party energy"
        ),
        "video_prompt": (
            "insane nightclub party, beautiful girls in glitter cowboy "
            "outfits dancing laughing, hundreds of soap bubbles floating "
            "everywhere, confetti and glitter falling, champagne spray, "
            "disco ball spinning, laser lights, euphoric dance energy"
        ),
    },
]


def gen(p):
    payload = {
        "prompt": p["prompt"], "negative_prompt": ULTRA_NEGATIVE,
        "modelId": "b2614463-296c-462a-9586-aafdb8f00e36",
        "width": 832, "height": 1472, "num_images": 1, "public": False,
        "userElements": [{"userLoraId": 194685, "weight": 0.85}],
    }
    name = p["name"]
    resp = requests.post(f"{BASE}/generations", headers=headers, json=payload, timeout=30)
    if resp.status_code != 200:
        return {"name": name, "error": f"API {resp.status_code}: {resp.text[:200]}"}
    gen_id = resp.json().get("sdGenerationJob", {}).get("generationId", "")
    cost = resp.json().get("sdGenerationJob", {}).get("apiCreditCost", 0)
    if not gen_id:
        return {"name": name, "error": "No gen ID"}
    for _ in range(90):
        time.sleep(3)
        try:
            poll = requests.get(f"{BASE}/generations/{gen_id}", headers=headers, timeout=30)
            st = poll.json().get("generations_by_pk", {}).get("status", "?")
            if st == "COMPLETE":
                imgs = poll.json()["generations_by_pk"].get("generated_images", [])
                if imgs:
                    data = requests.get(imgs[0]["url"], timeout=60).content
                    (OUTPUT_DIR / f"{name}.jpg").write_bytes(data)
                    return {"name": name, "image_id": imgs[0]["id"],
                            "cost": cost, "size_kb": len(data) // 1024}
            elif st == "FAILED":
                return {"name": name, "error": "FAILED"}
        except:
            time.sleep(5)
    return {"name": name, "error": "Timeout"}


def upscale(image_id, name):
    resp = requests.post(f"{BASE}/variations/universal-upscaler", headers=headers,
                         json={"generatedImageId": image_id, "creativityStrength": 3,
                               "upscaleMultiplier": 2}, timeout=30)
    if resp.status_code != 200:
        return {"error": f"API {resp.status_code}"}
    job_id = resp.json().get("universalUpscaler", {}).get("id", "")
    cost = resp.json().get("universalUpscaler", {}).get("apiCreditCost", 0)
    if not job_id:
        return {"error": "No job"}
    for _ in range(90):
        time.sleep(4)
        try:
            poll = requests.get(f"{BASE}/variations/{job_id}", headers=headers, timeout=30)
            if poll.ok:
                for v in poll.json().get("generated_image_variation_generic", []):
                    if v.get("status") == "COMPLETE" and v.get("url"):
                        data = requests.get(v["url"], timeout=120).content
                        (OUTPUT_DIR / f"{name}_up.jpg").write_bytes(data)
                        return {"cost": cost, "size_kb": len(data) // 1024}
                    elif v.get("status") == "FAILED":
                        return {"error": "FAILED"}
        except:
            time.sleep(5)
    return {"error": "Timeout"}


def video(name, image_id, motion_prompt):
    resp = requests.post(f"{BASE}/generations-image-to-video", headers=headers,
                         json={"imageId": image_id, "imageType": "GENERATED",
                               "prompt": motion_prompt}, timeout=30)
    if resp.status_code != 200:
        return {"error": f"API {resp.status_code}"}
    job = resp.json().get("motionVideoGenerationJob", resp.json().get("motionSvdGenerationJob", {}))
    gen_id = job.get("generationId", "")
    cost = job.get("apiCreditCost", 0)
    if not gen_id:
        return {"error": "No gen ID"}
    print(f"    Video: {gen_id} | {cost}cr")
    for attempt in range(120):
        time.sleep(5)
        try:
            poll = requests.get(f"{BASE}/generations/{gen_id}", headers=headers, timeout=30)
            st = poll.json().get("generations_by_pk", {}).get("status", "?")
            if st == "COMPLETE":
                imgs = poll.json()["generations_by_pk"].get("generated_images", [])
                if imgs and imgs[0].get("motionMP4URL"):
                    data = requests.get(imgs[0]["motionMP4URL"], timeout=120).content
                    (CLIPS_DIR / f"{name}.mp4").write_bytes(data)
                    return {"cost": cost, "size_kb": len(data) // 1024}
            elif st == "FAILED":
                return {"error": "FAILED"}
            if attempt % 6 == 0:
                print(f"    ... {st} ({attempt*5}s)")
        except:
            time.sleep(10)
    return {"error": "Timeout"}


if __name__ == "__main__":
    print("Regenerating 2 weak frames with enforced Visual Trinity...\n")
    for f in REGEN:
        print(f"\n  {f['name']}")
        r = gen(f)
        if "error" in r:
            print(f"  ✗ gen: {r['error']}")
            continue
        print(f"  ✓ gen: {r['size_kb']}KB | {r['cost']}cr")

        print(f"  Upscaling...")
        u = upscale(r["image_id"], f["name"])
        if "error" in u:
            print(f"  ✗ upscale: {u['error']}")
        else:
            print(f"  ✓ upscale: {u['size_kb']}KB")

        print(f"  Video...")
        v = video(f["name"], r["image_id"], f["video_prompt"])
        if "error" in v:
            print(f"  ✗ video: {v['error']}")
        else:
            print(f"  ✓ video: {v['size_kb']}KB")
        time.sleep(2)

    print("\nDone.")
