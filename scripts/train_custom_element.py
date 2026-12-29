"""
Train a custom Leonardo AI element (LoRA) and generate images with it.

Full end-to-end CLI or step-by-step via individual commands.

Usage:
  # Full training (dataset + upload + train + poll)
  python train_custom_element.py train \
    --name "yury-face" \
    --photos-dir "training_photos/yury" \
    --focus Face \
    --trigger "a photo of sks person" \
    --epochs 100

  # Step-by-step (if full run is too much in one go):
  python train_custom_element.py create-dataset --name "yury-face"
  python train_custom_element.py upload --dataset-id "UUID" --photos-dir "training_photos/yury"
  python train_custom_element.py start-training --dataset-id "UUID" --name "yury-face" --focus Face --trigger "a photo of sks person"
  python train_custom_element.py poll --element-id "UUID"
  python train_custom_element.py generate --lora-id "akUUID" --prompt "..."

  # List all trained elements
  python train_custom_element.py list

  # Check account balance
  python train_custom_element.py balance
"""

import argparse
import json
import os
import sys
import time
import requests
from pathlib import Path

API_KEY = "b5cb28cf-3388-406a-bfc0-f5c902ecf6e1"
BASE = "https://cloud.leonardo.ai/api/rest/v1"
USER_ID = "a3a6a514-2925-4d21-a39b-13f208aa4f12"
HEADERS = {
    "accept": "application/json",
    "content-type": "application/json",
    "authorization": f"Bearer {API_KEY}",
}

# State file for step-by-step workflow
STATE_FILE = Path(__file__).resolve().parent / "element_training_state.json"


def save_state(key: str, value):
    """Save a value to the persistent state file for step-by-step workflow."""
    state = {}
    if STATE_FILE.exists():
        state = json.loads(STATE_FILE.read_text())
    state[key] = value
    STATE_FILE.write_text(json.dumps(state, indent=2))
    print(f"  [state] Saved {key} = {value}")


def load_state(key: str, default=None):
    """Load a value from the persistent state file."""
    if not STATE_FILE.exists():
        return default
    state = json.loads(STATE_FILE.read_text())
    return state.get(key, default)


def print_state():
    """Print current state file."""
    if not STATE_FILE.exists():
        print("No state file yet. Start with 'create-dataset'.")
        return
    state = json.loads(STATE_FILE.read_text())
    print("Current training state:")
    for k, v in state.items():
        print(f"  {k}: {v}")


# ═══════════════════════════════════════════════
# STEP 1: Dataset Management
# ═══════════════════════════════════════════════

def create_dataset(name: str, description: str = "") -> str:
    resp = requests.post(
        f"{BASE}/datasets",
        headers=HEADERS,
        json={"name": name, "description": description or f"Training data for {name}"},
        timeout=30,
    )
    resp.raise_for_status()
    dataset_id = resp.json()["insert_datasets_one"]["id"]
    print(f"[STEP 1] Created dataset: {dataset_id}")
    save_state("dataset_id", dataset_id)
    save_state("element_name", name)
    return dataset_id


def delete_dataset(dataset_id: str):
    resp = requests.delete(f"{BASE}/datasets/{dataset_id}", headers=HEADERS, timeout=30)
    resp.raise_for_status()
    print(f"Deleted dataset: {dataset_id}")


# ═══════════════════════════════════════════════
# STEP 2: Image Upload
# ═══════════════════════════════════════════════

def upload_image(dataset_id: str, image_path: str) -> str:
    ext = Path(image_path).suffix.lstrip(".").lower()
    if ext == "jpeg":
        ext = "jpg"
    if ext not in ("jpg", "png", "webp"):
        ext = "jpg"

    # Part A: Get presigned URL (expires in 2 minutes!)
    resp = requests.post(
        f"{BASE}/datasets/{dataset_id}/upload",
        headers=HEADERS,
        json={"extension": ext},
        timeout=30,
    )
    resp.raise_for_status()
    upload_data = resp.json()["uploadDatasetImage"]

    image_id = upload_data["id"]
    fields = json.loads(upload_data["fields"])
    upload_url = upload_data["url"]

    # Part B: Upload to S3 immediately
    mime = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
    form_data = {k: (None, v) for k, v in fields.items()}
    form_data["file"] = (
        Path(image_path).name,
        open(image_path, "rb"),
        mime.get(ext, "image/jpeg"),
    )

    s3_resp = requests.post(upload_url, files=form_data, timeout=120)
    if s3_resp.status_code not in (200, 204):
        raise Exception(f"S3 upload failed ({s3_resp.status_code}): {s3_resp.text[:200]}")

    return image_id


def upload_all_images(dataset_id: str, photos_dir: str) -> list:
    photos_dir = Path(photos_dir)
    if not photos_dir.exists():
        raise FileNotFoundError(f"Directory not found: {photos_dir}")

    image_files = sorted([
        f for f in photos_dir.iterdir()
        if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
    ])

    if not image_files:
        raise ValueError(f"No images found in {photos_dir}")

    print(f"[STEP 2] Uploading {len(image_files)} images from {photos_dir}")
    image_ids = []

    for i, img_path in enumerate(image_files):
        img_id = upload_image(dataset_id, str(img_path))
        image_ids.append(img_id)
        print(f"  [{i+1}/{len(image_files)}] {img_path.name} -> {img_id}")
        time.sleep(0.5)

    save_state("images_uploaded", len(image_ids))
    print(f"  Done: {len(image_ids)} images uploaded")
    return image_ids


# ═══════════════════════════════════════════════
# STEP 3: Train Element
# ═══════════════════════════════════════════════

def train_element(
    name: str,
    dataset_id: str,
    instance_prompt: str,
    lora_focus: str = "General",
    sd_version: str = "SDXL_1_0",
    epochs: int = 100,
    learning_rate: float = 0.000001,
    train_text_encoder: bool = True,
    description: str = "",
) -> str:
    valid_focus = ("General", "Style", "Face", "Character", "Object")
    if lora_focus not in valid_focus:
        raise ValueError(f"lora_focus must be one of {valid_focus}, got: {lora_focus}")

    valid_sd = ("SDXL_1_0", "FLUX_DEV", "SD_1_0")
    if sd_version not in valid_sd:
        raise ValueError(f"sd_version must be one of {valid_sd}, got: {sd_version}")

    payload = {
        "name": name,
        "description": description or f"Custom {lora_focus} element: {name}",
        "datasetId": dataset_id,
        "instance_prompt": instance_prompt,
        "sd_version": sd_version,
        "lora_focus": lora_focus,
        "train_text_encoder": train_text_encoder,
        "resolution": 1024,
        "num_train_epochs": epochs,
        "learning_rate": learning_rate,
    }

    print(f"[STEP 3] Starting training:")
    print(f"  Name: {name}")
    print(f"  Focus: {lora_focus}")
    print(f"  Trigger: {instance_prompt}")
    print(f"  Epochs: {epochs}")
    print(f"  Learning rate: {learning_rate}")
    print(f"  SD Version: {sd_version}")
    print(f"  Text encoder: {train_text_encoder}")

    resp = requests.post(f"{BASE}/elements", headers=HEADERS, json=payload, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    element_id = data["sdTrainingJob"]["customModelId"]
    cost = data["sdTrainingJob"].get("apiCreditCost", "unknown")

    print(f"  Element ID: {element_id}")
    print(f"  Cost: {cost} credits")

    save_state("element_id", element_id)
    save_state("lora_focus", lora_focus)
    save_state("instance_prompt", instance_prompt)
    save_state("training_cost", cost)

    return element_id


# ═══════════════════════════════════════════════
# STEP 4: Poll Training Status
# ═══════════════════════════════════════════════

def poll_training(element_id: str, max_wait_minutes: int = 120) -> dict:
    max_attempts = max_wait_minutes * 2
    print(f"[STEP 4] Polling training status (max {max_wait_minutes} min)...")

    for attempt in range(max_attempts):
        try:
            resp = requests.get(
                f"{BASE}/elements/{element_id}",
                headers=HEADERS,
                timeout=30,
            )
            data = resp.json()
            element = data.get("user_loras_by_pk", {})
            status = element.get("status", "UNKNOWN")

            elapsed = (attempt + 1) * 30
            mins = elapsed // 60
            secs = elapsed % 60
            print(f"  [{mins}m{secs:02d}s] Status: {status}")

            if status == "COMPLETE":
                ak_uuid = element.get("akUUID", "")
                print(f"\n  *** TRAINING COMPLETE ***")
                print(f"  akUUID (userLoraId): {ak_uuid}")
                print(f"  Weight range: {element.get('weightMin')} to {element.get('weightMax')}")

                save_state("akUUID", ak_uuid)
                save_state("training_status", "COMPLETE")

                # Also save full result to separate file
                result_file = Path(__file__).resolve().parent / f"element_{element_id}_result.json"
                result_file.write_text(json.dumps(element, indent=2))
                print(f"  Full result saved: {result_file}")

                return element

            elif status == "FAILED":
                save_state("training_status", "FAILED")
                raise Exception(f"Training FAILED: {json.dumps(element, indent=2)}")

        except requests.exceptions.RequestException as e:
            print(f"  Poll error: {e} — retrying...")

        time.sleep(30)

    raise TimeoutError(f"Training did not complete in {max_wait_minutes} minutes")


def check_status(element_id: str) -> str:
    """Quick single status check (no polling loop)."""
    resp = requests.get(f"{BASE}/elements/{element_id}", headers=HEADERS, timeout=30)
    data = resp.json()
    element = data.get("user_loras_by_pk", {})
    status = element.get("status", "UNKNOWN")
    print(f"Element {element_id}: {status}")
    if status == "COMPLETE":
        ak_uuid = element.get("akUUID", "")
        print(f"  akUUID: {ak_uuid}")
        save_state("akUUID", ak_uuid)
        save_state("training_status", "COMPLETE")
    return status


# ═══════════════════════════════════════════════
# STEP 5: Generate with Trained Element
# ═══════════════════════════════════════════════

def generate_with_element(
    prompt: str,
    user_lora_id: str,
    weight: float = 1.0,
    additional_elements: list = None,
    model_id: str = "aa77f04e-3eec-4034-9c07-d0f619684628",  # Kino XL
    preset_style: str = "CINEMATIC",
    width: int = 1472,
    height: int = 832,
) -> dict:
    # Detect if using Flux Dev (integer ID) or SDXL (UUID string)
    try:
        lora_id_val = int(user_lora_id)
        is_flux = True
    except (ValueError, TypeError):
        lora_id_val = user_lora_id
        is_flux = False

    elements = [{"userLoraId": lora_id_val, "weight": weight}]
    if additional_elements:
        for el in additional_elements:
            try:
                el["userLoraId"] = int(el["userLoraId"])
            except (ValueError, TypeError):
                pass
        elements.extend(additional_elements)

    if is_flux:
        # Flux Dev: no alchemy, no photoReal, no presetStyle
        payload = {
            "prompt": prompt,
            "negative_prompt": (
                "text, words, letters, typography, watermark, blurry, distorted, "
                "deformed, ugly, cartoon, oversaturated, obvious AI artifacts"
            ),
            "modelId": "b2614463-296c-462a-9586-aafdb8f00e36",  # Flux Dev
            "width": width,
            "height": height,
            "num_images": 1,
            "public": False,
            "userElements": elements,
        }
    else:
        # SDXL: full PhotoReal V2 pipeline
        payload = {
            "prompt": prompt,
            "negative_prompt": (
                "text, words, letters, typography, watermark, blurry, distorted, "
                "deformed, ugly, cartoon, oversaturated, obvious AI artifacts"
            ),
            "modelId": model_id,
            "width": width,
            "height": height,
            "num_images": 1,
            "guidance_scale": 7.0,
            "scheduler": "EULER_DISCRETE",
            "alchemy": True,
            "public": False,
            "presetStyle": preset_style,
            "photoReal": True,
            "photoRealVersion": "v2",
            "userElements": elements,
        }

    print(f"[STEP 5] Generating image...")
    print(f"  Prompt: {prompt[:100]}...")
    print(f"  Elements: {len(elements)}")
    for el in elements:
        print(f"    - {el['userLoraId'][:20]}... weight={el['weight']}")

    resp = requests.post(f"{BASE}/generations", headers=HEADERS, json=payload, timeout=30)
    resp.raise_for_status()
    gen_data = resp.json()
    gen_id = gen_data["sdGenerationJob"]["generationId"]
    cost = gen_data["sdGenerationJob"].get("apiCreditCost", "?")
    print(f"  Generation ID: {gen_id} ({cost} credits)")

    for attempt in range(60):
        time.sleep(3)
        try:
            poll = requests.get(f"{BASE}/generations/{gen_id}", headers=HEADERS, timeout=30)
            pdata = poll.json()
            status = pdata.get("generations_by_pk", {}).get("status")
            if status == "COMPLETE":
                print(f"  Generation COMPLETE")
                return pdata["generations_by_pk"]
            elif status == "FAILED":
                raise Exception("Generation failed")
        except requests.exceptions.RequestException as e:
            print(f"  Poll error: {e}")
            time.sleep(5)

    raise TimeoutError("Generation timed out")


def download_image(generation_data: dict, output_path: str) -> str:
    images = generation_data.get("generated_images", [])
    if not images:
        raise ValueError("No images in generation data")

    img_url = images[0]["url"]
    img_data = requests.get(img_url, timeout=60).content

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_bytes(img_data)
    print(f"  Saved: {output_path} ({len(img_data) // 1024} KB)")
    return output_path


# ═══════════════════════════════════════════════
# LIST / BALANCE
# ═══════════════════════════════════════════════

def list_elements():
    resp = requests.get(f"{BASE}/elements/user/{USER_ID}", headers=HEADERS, timeout=30)
    resp.raise_for_status()
    elements = resp.json().get("user_loras", [])

    if not elements:
        print("No trained elements found.")
        return []

    print(f"Found {len(elements)} trained element(s):\n")
    for el in elements:
        print(f"  {el['name']}")
        print(f"    ID:       {el['id']}")
        print(f"    akUUID:   {el.get('akUUID', 'N/A')}")
        print(f"    Status:   {el.get('status', 'N/A')}")
        print(f"    Base:     {el.get('baseModel', 'N/A')}")
        print(f"    Trigger:  {el.get('instancePrompt', 'N/A')}")
        print()
    return elements


def check_balance():
    resp = requests.get(f"{BASE}/me", headers=HEADERS, timeout=10)
    resp.raise_for_status()
    user = resp.json()["user_details"][0]
    api_tokens = user.get("apiSubscriptionTokens", 0)
    sub_tokens = user.get("subscriptionTokens", 0)
    renewal = user.get("apiPlanTokenRenewalDate", "N/A")
    print(f"Account: {user['user']['username']}")
    print(f"  API tokens: {api_tokens}")
    print(f"  Subscription tokens: {sub_tokens}")
    print(f"  Renewal: {renewal}")
    return api_tokens


# ═══════════════════════════════════════════════
# CLI COMMANDS
# ═══════════════════════════════════════════════

def cmd_train(args):
    """Full training flow: create dataset -> upload -> train -> poll."""
    print("=" * 60)
    print("FULL TRAINING FLOW")
    print("=" * 60)

    dataset_id = create_dataset(args.name)

    try:
        upload_all_images(dataset_id, args.photos_dir)
    except Exception as e:
        print(f"\nUpload failed: {e}")
        print(f"Dataset ID saved to state. Resume with:")
        print(f'  python {sys.argv[0]} upload --dataset-id "{dataset_id}" --photos-dir "{args.photos_dir}"')
        sys.exit(1)

    element_id = train_element(
        name=args.name,
        dataset_id=dataset_id,
        instance_prompt=args.trigger,
        lora_focus=args.focus,
        epochs=args.epochs,
        learning_rate=args.lr,
        sd_version=args.sd_version,
    )

    element_data = poll_training(element_id, max_wait_minutes=args.max_wait)
    ak_uuid = element_data["akUUID"]

    print(f"\n{'=' * 60}")
    print(f"TRAINING COMPLETE")
    print(f"{'=' * 60}")
    print(f"Element:    {args.name}")
    print(f"userLoraId: {ak_uuid}")
    print(f"Trigger:    {args.trigger}")
    print(f"Focus:      {args.focus}")
    print(f"\nGenerate with:")
    print(f'  python {sys.argv[0]} generate --lora-id "{ak_uuid}" \\')
    print(f'    --prompt "your prompt including {args.trigger}" \\')
    print(f'    --output "output/custom.jpg"')


def cmd_create_dataset(args):
    """Step 1: Create a dataset only."""
    name = args.name or load_state("element_name", "redbuilders-element")
    dataset_id = create_dataset(name)
    print(f"\nNext step:")
    print(f'  python {sys.argv[0]} upload --dataset-id "{dataset_id}" --photos-dir "path/to/photos"')


def cmd_upload(args):
    """Step 2: Upload images to an existing dataset."""
    dataset_id = args.dataset_id or load_state("dataset_id")
    if not dataset_id:
        print("ERROR: No dataset ID. Run 'create-dataset' first or pass --dataset-id")
        sys.exit(1)
    upload_all_images(dataset_id, args.photos_dir)
    print(f"\nNext step:")
    print(f'  python {sys.argv[0]} start-training --dataset-id "{dataset_id}" \\')
    print(f'    --name "element-name" --focus Face --trigger "a photo of sks person"')


def cmd_start_training(args):
    """Step 3: Start training on an uploaded dataset."""
    dataset_id = args.dataset_id or load_state("dataset_id")
    if not dataset_id:
        print("ERROR: No dataset ID. Run 'create-dataset' and 'upload' first or pass --dataset-id")
        sys.exit(1)

    element_id = train_element(
        name=args.name,
        dataset_id=dataset_id,
        instance_prompt=args.trigger,
        lora_focus=args.focus,
        epochs=args.epochs,
        learning_rate=args.lr,
        sd_version=args.sd_version,
    )
    print(f"\nTraining started. Next step (wait or poll):")
    print(f'  python {sys.argv[0]} poll --element-id "{element_id}"')
    print(f"\nOr quick status check:")
    print(f'  python {sys.argv[0]} status --element-id "{element_id}"')


def cmd_poll(args):
    """Step 4: Poll until training completes."""
    element_id = args.element_id or load_state("element_id")
    if not element_id:
        print("ERROR: No element ID. Run 'start-training' first or pass --element-id")
        sys.exit(1)

    element_data = poll_training(element_id, max_wait_minutes=args.max_wait)
    ak_uuid = element_data["akUUID"]
    trigger = load_state("instance_prompt", "your trigger word")

    print(f"\nReady to generate:")
    print(f'  python {sys.argv[0]} generate --lora-id "{ak_uuid}" \\')
    print(f'    --prompt "your prompt including {trigger}" \\')
    print(f'    --output "output/custom.jpg"')


def cmd_status(args):
    """Quick status check (no waiting)."""
    element_id = args.element_id or load_state("element_id")
    if not element_id:
        print("ERROR: No element ID.")
        sys.exit(1)
    check_status(element_id)


def cmd_generate(args):
    """Step 5: Generate an image using a trained element."""
    additional = []
    if args.extra_lora:
        for pair in args.extra_lora:
            parts = pair.split(":")
            if len(parts) != 2:
                print(f"ERROR: --extra-lora format is akUUID:weight, got: {pair}")
                sys.exit(1)
            additional.append({"userLoraId": parts[0], "weight": float(parts[1])})

    lora_id = args.lora_id or load_state("akUUID")
    if not lora_id:
        print("ERROR: No lora ID. Train first or pass --lora-id")
        sys.exit(1)

    result = generate_with_element(
        prompt=args.prompt,
        user_lora_id=lora_id,
        weight=args.weight,
        additional_elements=additional or None,
        preset_style=args.preset,
    )

    output = args.output or f"output/custom_{int(time.time())}.jpg"
    download_image(result, output)
    print("\nDone!")


def cmd_list(args):
    list_elements()


def cmd_balance(args):
    check_balance()


def cmd_state(args):
    print_state()


def main():
    parser = argparse.ArgumentParser(
        description="Leonardo AI Custom Element Training — Full or Step-by-Step",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
FULL WORKFLOW (single command):
  python train_custom_element.py train --name "yury-face" --photos-dir photos/ --focus Face --trigger "a photo of sks person"

STEP-BY-STEP WORKFLOW (one command at a time):
  1. python train_custom_element.py create-dataset --name "yury-face"
  2. python train_custom_element.py upload --photos-dir photos/
  3. python train_custom_element.py start-training --name "yury-face" --focus Face --trigger "a photo of sks person"
  4. python train_custom_element.py poll           (or: status for quick check)
  5. python train_custom_element.py generate --prompt "Professional photo of sks person..."

UTILITY:
  python train_custom_element.py list              List all trained elements
  python train_custom_element.py balance           Check API token balance
  python train_custom_element.py state             Show saved step-by-step state

FOCUS OPTIONS:  General | Style | Face | Object
SD VERSION:     SDXL_1_0 (default) | SD_1_0
        """,
    )
    sub = parser.add_subparsers(dest="command")

    # ── Full train ──
    p = sub.add_parser("train", help="Full training flow (all 5 steps)")
    p.add_argument("--name", required=True, help="Element name")
    p.add_argument("--photos-dir", required=True, help="Directory with training images")
    p.add_argument("--focus", default="General", choices=["General", "Style", "Face", "Character", "Object"])
    p.add_argument("--trigger", required=True, help='Trigger words (e.g. "a photo of sks person")')
    p.add_argument("--epochs", type=int, default=100)
    p.add_argument("--lr", type=float, default=0.000001, help="Learning rate (1e-6 for SDXL, 1e-5 for Flux)")
    p.add_argument("--sd-version", default="SDXL_1_0", choices=["SDXL_1_0", "FLUX_DEV", "SD_1_0"])
    p.add_argument("--max-wait", type=int, default=120, help="Max wait minutes for training")
    p.set_defaults(func=cmd_train)

    # ── Step 1: Create dataset ──
    p = sub.add_parser("create-dataset", help="Step 1: Create a dataset")
    p.add_argument("--name", help="Dataset/element name")
    p.set_defaults(func=cmd_create_dataset)

    # ── Step 2: Upload ──
    p = sub.add_parser("upload", help="Step 2: Upload images to dataset")
    p.add_argument("--dataset-id", help="Dataset ID (auto-loaded from state if omitted)")
    p.add_argument("--photos-dir", required=True, help="Directory with training images")
    p.set_defaults(func=cmd_upload)

    # ── Step 3: Start training ──
    p = sub.add_parser("start-training", help="Step 3: Start training")
    p.add_argument("--dataset-id", help="Dataset ID (auto-loaded from state)")
    p.add_argument("--name", required=True, help="Element name")
    p.add_argument("--focus", default="General", choices=["General", "Style", "Face", "Character", "Object"])
    p.add_argument("--trigger", required=True, help='Trigger words')
    p.add_argument("--epochs", type=int, default=100)
    p.add_argument("--lr", type=float, default=0.000001)
    p.add_argument("--sd-version", default="SDXL_1_0", choices=["SDXL_1_0", "FLUX_DEV", "SD_1_0"])
    p.set_defaults(func=cmd_start_training)

    # ── Step 4: Poll ──
    p = sub.add_parser("poll", help="Step 4: Wait for training to complete")
    p.add_argument("--element-id", help="Element ID (auto-loaded from state)")
    p.add_argument("--max-wait", type=int, default=120)
    p.set_defaults(func=cmd_poll)

    # ── Quick status ──
    p = sub.add_parser("status", help="Quick status check (no waiting)")
    p.add_argument("--element-id", help="Element ID (auto-loaded from state)")
    p.set_defaults(func=cmd_status)

    # ── Step 5: Generate ──
    p = sub.add_parser("generate", help="Step 5: Generate with trained element")
    p.add_argument("--lora-id", help="akUUID (auto-loaded from state)")
    p.add_argument("--prompt", required=True, help="Generation prompt (include trigger word!)")
    p.add_argument("--weight", type=float, default=1.0)
    p.add_argument("--extra-lora", nargs="*", help="Extra elements as akUUID:weight")
    p.add_argument("--preset", default="CINEMATIC")
    p.add_argument("--output", help="Output file path")
    p.set_defaults(func=cmd_generate)

    # ── Utility ──
    sub.add_parser("list", help="List all trained elements").set_defaults(func=cmd_list)
    sub.add_parser("balance", help="Check API token balance").set_defaults(func=cmd_balance)
    sub.add_parser("state", help="Show saved step-by-step state").set_defaults(func=cmd_state)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)

    args.func(args)


if __name__ == "__main__":
    main()
