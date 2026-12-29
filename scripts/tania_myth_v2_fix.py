"""Fix 3 prompts that exceeded 1500 char limit — trimmed but same energy."""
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

FIXES = [
    {
        "name": "myth2-02-power-assertion",
        "prompt": (
            "ultra cinematic full body photograph, blonde cowboy queen, "
            "sharp jawline, glossy red lips, blue eyes, black cowboy hat "
            "with gold chain, wearing extravagant fitted black rhinestone "
            "dress with silver western fringe and massive concho belt, "
            "body glitter on collarbones, her right arm rising slowly "
            "lifting a HUGE perfectly straight chrome revolver upward, "
            "correct five-finger grip, no distortion, strong feminine stance, "
            "dozens of iridescent soap bubbles floating around her catching "
            "disco ball light in prismatic rainbows, "
            "behind her five gorgeous girls in sparkly rhinestone cowboy "
            "outfits with holographic cowboy hats watching with awe, "
            "massive disco ball overhead, gold confetti and glitter raining, "
            "magenta cyan lasers, champagne sparklers, neon western signs, "
            "ARRI Alexa 65 50mm, cinematic warm lighting, neon rim light, "
            "the most powerful woman in any room she enters"
        ),
        "video_prompt": (
            "woman slowly raising huge chrome revolver upward, rhinestone "
            "dress catching shifting light, soap bubbles floating, glitter "
            "falling, girls watching in awe behind, disco ball rotating"
        ),
    },
    {
        "name": "myth2-03-money-shot",
        "prompt": (
            "ultra cinematic action photograph, blonde cowboy queen, "
            "sharp jawline, glossy red lips, black cowboy hat with gold chain, "
            "rhinestone-covered black dress with silver fringe and concho belt, "
            "HUGE perfectly straight chrome revolver pointed upward firing a "
            "spectacular explosion of hundreds of glowing iridescent soap "
            "bubbles instead of bullets, each bubble reflecting galaxies and "
            "disco lights with prismatic rainbows, bubbles expanding outward "
            "in massive burst filling upper frame, golden particles and "
            "sparkle dust mixing with bubbles, gold confetti exploding, "
            "her expression fierce and commanding, correct hand anatomy, "
            "five gorgeous girls in sparkly rhinestone cowboy outfits behind "
            "her reacting with outstretched arms screaming excitement, "
            "massive disco ball, lasers, glitter rain, champagne spray, "
            "ARRI Alexa 65 35mm, dramatic slow motion lighting, "
            "the most spectacular moment in nightclub history"
        ),
        "video_prompt": (
            "chrome revolver firing explosion of glowing soap bubbles "
            "in slow motion, hundreds of bubbles expanding, golden "
            "particles and glitter erupting, confetti burst, girls "
            "reacting with excitement, disco lights flashing"
        ),
    },
    {
        "name": "myth2-05-queen-claims-space",
        "prompt": (
            "cinematic orbit portrait, blonde cowboy queen, sharp jawline, "
            "glossy red lips, blue eyes, black cowboy hat with gold chain, "
            "rhinestone-covered black dress with silver fringe and concho belt, "
            "body glitter on shoulders, standing powerful and still while the "
            "insane party moves around her, confident direct gaze at camera, "
            "slight knowing smirk, HUGE perfectly straight chrome revolver "
            "held at her side pointed down, correct hand anatomy, "
            "large iridescent soap bubbles floating slowly around her like "
            "orbiting planets reflecting the disco chaos, "
            "four gorgeous girls in sparkly rhinestone cowboy outfits dancing "
            "in warm golden bokeh behind, glitter and confetti in the air, "
            "massive disco ball, magenta rim light left, golden key light right, "
            "cosmic nebula glow, ARRI Alexa 65 85mm, shallow depth of field, "
            "the final frame that burns into your memory forever"
        ),
        "video_prompt": (
            "slow cinematic orbit around powerful woman standing still, "
            "soap bubbles floating like planets, glitter and confetti falling "
            "in slow motion, disco lights shifting, party girls dancing "
            "in warm bokeh behind, subtle confident eye movement"
        ),
    },
]

def gen(prompt_data):
    payload = {
        "prompt": prompt_data["prompt"],
        "negative_prompt": ULTRA_NEGATIVE,
        "modelId": "b2614463-296c-462a-9586-aafdb8f00e36",
        "width": 832, "height": 1472, "num_images": 1, "public": False,
        "userElements": [{"userLoraId": 194685, "weight": 0.85}],
    }
    name = prompt_data["name"]
    print(f"  Prompt: {len(prompt_data['prompt'])} chars")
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
                    return {"name": name, "gen_id": gen_id, "image_id": imgs[0]["id"],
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
    print("Fixing 3 frames...\n")
    for f in FIXES:
        print(f"\n  {f['name']}")
        r = gen(f)
        if "error" in r:
            print(f"  ✗ {r['error']}")
            continue
        print(f"  ✓ {r['size_kb']}KB | {r['cost']}cr | {r['image_id'][:12]}")

        print(f"  Upscaling...")
        u = upscale(r["image_id"], f["name"])
        if "error" in u:
            print(f"  ✗ upscale: {u['error']}")
        else:
            print(f"  ✓ {u['size_kb']}KB upscaled")

        print(f"  Video...")
        v = video(f["name"], r["image_id"], f["video_prompt"])
        if "error" in v:
            print(f"  ✗ video: {v['error']}")
        else:
            print(f"  ✓ {v['size_kb']}KB video")

        time.sleep(2)

    print("\nDone.")
