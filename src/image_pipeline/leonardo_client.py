"""
LeonardoClient — Leonardo AI API client for image generation.

Handles:
- Image generation via the Create Generation endpoint
- Polling for generation completion
- Image download and WebP conversion
- Upload of style reference images
- Rate limiting and error handling

API Key: configured via LEONARDO_API_KEY environment variable
Base URL: https://cloud.leonardo.ai/api/rest/v1
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import aiohttp
except ImportError:
    aiohttp = None

try:
    import requests
except ImportError:
    requests = None

try:
    from PIL import Image
except ImportError:
    Image = None

from .prompt_builder import LeonardoPrompt

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

BASE_URL = "https://cloud.leonardo.ai/api/rest/v1"
DEFAULT_API_KEY = os.getenv("LEONARDO_API_KEY", "")

# Polling configuration
MAX_POLL_ATTEMPTS = 60
POLL_INTERVAL_SECONDS = 3.0

# Rate limiting
MIN_REQUEST_INTERVAL = 1.0  # minimum seconds between requests


# ---------------------------------------------------------------------------
# Response types
# ---------------------------------------------------------------------------

@dataclass
class GeneratedImage:
    """A single generated image from Leonardo AI."""
    image_id: str = ""
    url: str = ""
    width: int = 0
    height: int = 0
    generation_id: str = ""
    seed: Optional[int] = None
    local_path: Optional[str] = None
    webp_path: Optional[str] = None
    nsfw_detected: bool = False


@dataclass
class GenerationResult:
    """Result of a full generation request."""
    generation_id: str = ""
    status: str = ""
    images: List[GeneratedImage] = field(default_factory=list)
    cost_credits: Optional[float] = None
    model_id: str = ""
    prompt: str = ""
    negative_prompt: str = ""
    error: Optional[str] = None
    duration_seconds: float = 0.0

    @property
    def success(self) -> bool:
        return self.status == "COMPLETE" and len(self.images) > 0 and self.error is None


# ---------------------------------------------------------------------------
# LeonardoClient
# ---------------------------------------------------------------------------

class LeonardoClient:
    """
    Client for Leonardo AI's REST API.

    Usage:
        client = LeonardoClient()
        result = client.generate(prompt)
        # or async:
        result = await client.generate_async(prompt)
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        output_dir: str = "generated_images",
        convert_to_webp: bool = True,
        webp_quality: int = 90,
    ):
        self.api_key = api_key or os.environ.get("LEONARDO_API_KEY", DEFAULT_API_KEY)
        if not self.api_key:
            logger.warning("No Leonardo API key configured — set LEONARDO_API_KEY environment variable")
        self.output_dir = Path(output_dir)
        self.convert_to_webp = convert_to_webp
        self.webp_quality = webp_quality
        self._last_request_time = 0.0

        self.output_dir.mkdir(parents=True, exist_ok=True)

    @property
    def _headers(self) -> Dict[str, str]:
        if not self.api_key:
            raise ValueError("LEONARDO_API_KEY is not configured")
        return {
            "accept": "application/json",
            "content-type": "application/json",
            "authorization": f"Bearer {self.api_key}",
        }

    # ══════════════════════════════════════════════════════════════
    # Synchronous API
    # ══════════════════════════════════════════════════════════════

    def generate(self, prompt: LeonardoPrompt) -> GenerationResult:
        """
        Generate images synchronously.
        Submits the request, polls for completion, downloads images.
        """
        if not self.api_key:
            return GenerationResult(error="LEONARDO_API_KEY is not configured")
        if not requests:
            return GenerationResult(error="requests library not installed")

        start_time = time.time()

        # Rate limit
        self._rate_limit_sync()

        # Submit generation
        payload = prompt.to_api_payload()
        logger.info("Submitting generation: model=%s, prompt_length=%d", prompt.model_name, len(prompt.prompt))

        try:
            response = requests.post(
                f"{BASE_URL}/generations",
                headers=self._headers,
                json=payload,
                timeout=30,
            )
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.RequestException as e:
            logger.error("Generation submission failed: %s", e)
            return GenerationResult(
                error=f"API request failed: {str(e)}",
                prompt=prompt.prompt,
                negative_prompt=prompt.negative_prompt,
            )

        generation_id = data.get("sdGenerationJob", {}).get("generationId", "")
        if not generation_id:
            return GenerationResult(error=f"No generation ID returned: {data}")

        cost = data.get("sdGenerationJob", {}).get("apiCreditCost")

        logger.info("Generation submitted: id=%s", generation_id)

        # Poll for completion
        images = self._poll_for_completion_sync(generation_id)

        # Download and convert
        downloaded = []
        for img_data in images:
            img = self._download_image_sync(img_data, generation_id)
            if img:
                downloaded.append(img)

        duration = time.time() - start_time

        return GenerationResult(
            generation_id=generation_id,
            status="COMPLETE" if downloaded else "FAILED",
            images=downloaded,
            cost_credits=cost,
            model_id=prompt.model_id,
            prompt=prompt.prompt,
            negative_prompt=prompt.negative_prompt,
            duration_seconds=duration,
        )

    def _poll_for_completion_sync(self, generation_id: str) -> List[Dict[str, Any]]:
        """Poll until generation completes."""
        for attempt in range(MAX_POLL_ATTEMPTS):
            time.sleep(min(POLL_INTERVAL_SECONDS * (1.2 ** attempt), 10))

            try:
                response = requests.get(
                    f"{BASE_URL}/generations/{generation_id}",
                    headers=self._headers,
                    timeout=15,
                )
                response.raise_for_status()
                data = response.json()
            except requests.exceptions.RequestException as e:
                logger.warning("Poll attempt %d failed: %s", attempt, e)
                continue

            gen = data.get("generations_by_pk", {})
            status = gen.get("status", "")

            if status == "COMPLETE":
                images = gen.get("generated_images", [])
                logger.info("Generation complete: %d images", len(images))
                if images:
                    return images
                else:
                    logger.warning("Generation completed but no images returned")
                    return []
            elif status == "FAILED":
                logger.error("Generation failed: %s", gen.get("failReason", "unknown"))
                return []
            else:
                logger.debug("Poll %d: status=%s", attempt, status)

        logger.error("Generation timed out after %d polls", MAX_POLL_ATTEMPTS)
        return []

    def _download_image_sync(self, img_data: Dict[str, Any], generation_id: str) -> Optional[GeneratedImage]:
        """Download a single image and optionally convert to WebP."""
        url = img_data.get("url", "")
        image_id = img_data.get("id", "")

        if not url:
            return None

        try:
            response = requests.get(url, timeout=30)
            response.raise_for_status()
            image_bytes = response.content
        except requests.exceptions.RequestException as e:
            logger.error("Failed to download image %s: %s", image_id, e)
            return None

        # Save original
        gen_dir = self.output_dir / generation_id
        gen_dir.mkdir(parents=True, exist_ok=True)

        original_path = gen_dir / f"{image_id}.png"
        original_path.write_bytes(image_bytes)

        # Convert to WebP
        webp_path = None
        if self.convert_to_webp and Image:
            try:
                img = Image.open(io.BytesIO(image_bytes))
                webp_path_obj = gen_dir / f"{image_id}.webp"
                img.save(webp_path_obj, "WEBP", quality=self.webp_quality)
                webp_path = str(webp_path_obj)
                logger.info("Saved WebP: %s", webp_path)
            except Exception as e:
                logger.warning("WebP conversion failed: %s", e)

        return GeneratedImage(
            image_id=image_id,
            url=url,
            width=img_data.get("width", 0) or img_data.get("imageWidth", 0),
            height=img_data.get("height", 0) or img_data.get("imageHeight", 0),
            generation_id=generation_id,
            seed=img_data.get("seed"),
            local_path=str(original_path),
            webp_path=webp_path,
            nsfw_detected=img_data.get("nsfw", False),
        )

    def _rate_limit_sync(self) -> None:
        """Enforce minimum interval between requests."""
        elapsed = time.time() - self._last_request_time
        if elapsed < MIN_REQUEST_INTERVAL:
            time.sleep(MIN_REQUEST_INTERVAL - elapsed)
        self._last_request_time = time.time()

    # ══════════════════════════════════════════════════════════════
    # Async API
    # ══════════════════════════════════════════════════════════════

    async def generate_async(self, prompt: LeonardoPrompt) -> GenerationResult:
        """Generate images asynchronously."""
        if not self.api_key:
            return GenerationResult(error="LEONARDO_API_KEY is not configured")
        if not aiohttp:
            return GenerationResult(error="aiohttp library not installed")

        start_time = time.time()
        payload = prompt.to_api_payload()

        async with aiohttp.ClientSession(headers=self._headers) as session:
            # Submit
            try:
                async with session.post(
                    f"{BASE_URL}/generations", json=payload, timeout=aiohttp.ClientTimeout(total=30)
                ) as resp:
                    if resp.status != 200:
                        text = await resp.text()
                        return GenerationResult(error=f"API error {resp.status}: {text}")
                    data = await resp.json()
            except Exception as e:
                return GenerationResult(error=f"Async request failed: {e}")

            generation_id = data.get("sdGenerationJob", {}).get("generationId", "")
            if not generation_id:
                return GenerationResult(error=f"No generation ID: {data}")

            cost = data.get("sdGenerationJob", {}).get("apiCreditCost")

            # Poll
            images = await self._poll_async(session, generation_id)

            # Download
            downloaded = []
            for img_data in images:
                img = await self._download_async(session, img_data, generation_id)
                if img:
                    downloaded.append(img)

        duration = time.time() - start_time
        return GenerationResult(
            generation_id=generation_id,
            status="COMPLETE" if downloaded else "FAILED",
            images=downloaded,
            cost_credits=cost,
            model_id=prompt.model_id,
            prompt=prompt.prompt,
            negative_prompt=prompt.negative_prompt,
            duration_seconds=duration,
        )

    async def _poll_async(self, session: aiohttp.ClientSession, generation_id: str) -> List[Dict]:
        """Async polling for generation completion."""
        for attempt in range(MAX_POLL_ATTEMPTS):
            await asyncio.sleep(POLL_INTERVAL_SECONDS)
            try:
                async with session.get(
                    f"{BASE_URL}/generations/{generation_id}",
                    timeout=aiohttp.ClientTimeout(total=15),
                ) as resp:
                    data = await resp.json()
                    gen = data.get("generations_by_pk", {})
                    status = gen.get("status", "")
                    if status == "COMPLETE":
                        return gen.get("generated_images", [])
                    elif status == "FAILED":
                        return []
            except Exception as e:
                logger.warning("Async poll %d failed: %s", attempt, e)
        return []

    async def _download_async(
        self, session: aiohttp.ClientSession, img_data: Dict, generation_id: str
    ) -> Optional[GeneratedImage]:
        """Async image download and WebP conversion."""
        url = img_data.get("url", "")
        image_id = img_data.get("id", "")
        if not url:
            return None

        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                image_bytes = await resp.read()
        except Exception as e:
            logger.error("Async download failed for %s: %s", image_id, e)
            return None

        gen_dir = self.output_dir / generation_id
        gen_dir.mkdir(parents=True, exist_ok=True)

        original_path = gen_dir / f"{image_id}.png"
        original_path.write_bytes(image_bytes)

        webp_path = None
        if self.convert_to_webp and Image:
            try:
                img = Image.open(io.BytesIO(image_bytes))
                webp_path_obj = gen_dir / f"{image_id}.webp"
                img.save(webp_path_obj, "WEBP", quality=self.webp_quality)
                webp_path = str(webp_path_obj)
            except Exception as e:
                logger.warning("WebP conversion failed: %s", e)

        return GeneratedImage(
            image_id=image_id,
            url=url,
            width=img_data.get("width", 0) or img_data.get("imageWidth", 0),
            height=img_data.get("height", 0) or img_data.get("imageHeight", 0),
            generation_id=generation_id,
            seed=img_data.get("seed"),
            local_path=str(original_path),
            webp_path=webp_path,
            nsfw_detected=img_data.get("nsfw", False),
        )

    # ══════════════════════════════════════════════════════════════
    # Style reference upload
    # ══════════════════════════════════════════════════════════════

    def upload_style_reference(self, image_path: str) -> Optional[str]:
        """
        Upload an image to Leonardo AI for use as a style reference.
        Returns the uploaded image ID.
        """
        if not requests:
            return None

        path = Path(image_path)
        if not path.exists():
            logger.error("Style reference image not found: %s", image_path)
            return None

        extension = path.suffix.lstrip(".").lower()
        if extension not in ("png", "jpg", "jpeg", "webp"):
            logger.error("Unsupported extension: %s", extension)
            return None

        # Step 1: Get presigned URL
        try:
            resp = requests.post(
                f"{BASE_URL}/init-image",
                headers=self._headers,
                json={"extension": extension},
                timeout=15,
            )
            resp.raise_for_status()
            init_data = resp.json()
        except Exception as e:
            logger.error("Init image failed: %s", e)
            return None

        upload_url = init_data.get("uploadInitImage", {}).get("url")
        image_id = init_data.get("uploadInitImage", {}).get("id")
        fields_str = init_data.get("uploadInitImage", {}).get("fields")

        if not upload_url or not image_id:
            logger.error("No upload URL or ID returned")
            return None

        # Step 2: Upload to presigned URL
        try:
            import json as json_module
            fields = json_module.loads(fields_str) if isinstance(fields_str, str) else (fields_str or {})

            with open(image_path, "rb") as f:
                files = {"file": (path.name, f)}
                upload_resp = requests.post(upload_url, data=fields, files=files, timeout=60)
                if upload_resp.status_code not in (200, 204):
                    logger.error("Upload failed: %s", upload_resp.status_code)
                    return None
        except Exception as e:
            logger.error("Upload failed: %s", e)
            return None

        logger.info("Uploaded style reference: id=%s", image_id)
        return image_id

    # ══════════════════════════════════════════════════════════════
    # Universal Upscaler — Step 3 of the enterprise pipeline
    # ══════════════════════════════════════════════════════════════

    def upscale(
        self,
        generated_image_id: str,
        style: str = "REALISTIC",
        upscale_multiplier: float = 2.0,
        creativity_strength: int = 3,
        detail_contrast: int = 5,
        similarity: int = 8,
    ) -> Optional[GeneratedImage]:
        """
        Upscale an image using Leonardo's Universal Upscaler (Ultra mode).

        Pushes images to ~20 megapixel max resolution.

        API NOTE (validated against docs 2026-04):
        - `ultraUpscaleStyle` accepts REALISTIC or ARTISTIC
        - `upscalerStyle` accepts GENERAL, CINEMATIC, etc. (different param!)
        - `similarity` and `detailContrast` only work with ultraUpscaleStyle
        - We use ultraUpscaleStyle exclusively for production quality.

        VALIDATED PARAMETER RULES (Master Production Pipeline):
        - creativity_strength: 2 or 3 ONLY. >5 hallucinate new details
          and RE-BREAK anatomy you fixed in the repair phase.
        - similarity: 7 or 8. Locks upscale strictly to original geometry.
        - style: REALISTIC for photographic, ARTISTIC for neon/cosmic.

        Args:
            generated_image_id: The ID of a previously generated image
            style: REALISTIC or ARTISTIC (maps to ultraUpscaleStyle)
            upscale_multiplier: 1.0 to 2.0 (2.0 = maximum)
            creativity_strength: 1-10 (2-3 validated safe range)
            detail_contrast: 1-10 (5 = sharp edges without over-sharpening)
            similarity: 1-10 (7-8 validated safe range)

        Returns:
            GeneratedImage with upscaled result, or None on failure
        """
        if not requests:
            return None

        self._rate_limit_sync()

        # API uses ultraUpscaleStyle (not upscalerStyle) for REALISTIC/ARTISTIC
        # similarity and detailContrast only valid with ultraUpscaleStyle
        payload = {
            "generatedImageId": generated_image_id,
            "ultraUpscaleStyle": style,
            "creativityStrength": creativity_strength,
            "upscaleMultiplier": upscale_multiplier,
            "similarity": similarity,
            "detailContrast": detail_contrast,
        }

        logger.info(
            "Upscaling image %s: style=%s, multiplier=%.1f, creativity=%d, similarity=%d",
            generated_image_id, style, upscale_multiplier, creativity_strength, similarity,
        )

        try:
            response = requests.post(
                f"{BASE_URL}/variations/universal-upscaler",
                headers=self._headers,
                json=payload,
                timeout=30,
            )
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.RequestException as e:
            logger.error("Upscaler submission failed: %s", e)
            if hasattr(e, 'response') and e.response is not None:
                logger.error("Response body: %s", e.response.text[:500])
            return None

        # The upscaler returns a variation job
        variation_id = (
            data.get("sdUpscaleJob", {}).get("id")
            or data.get("universalUpscaler", {}).get("id")
            or data.get("id", "")
        )
        if not variation_id:
            logger.error("No variation ID returned: %s", data)
            return None

        cost = data.get("sdUpscaleJob", {}).get("apiCreditCost") or data.get("apiCreditCost")
        logger.info("Upscale submitted: variation_id=%s, cost=%s", variation_id, cost)

        # Poll for the upscaled variation
        upscaled = self._poll_variation_sync(variation_id)
        if not upscaled:
            return None

        # Download the upscaled image
        return self._download_image_sync(upscaled, f"upscale_{generated_image_id}")

    def _poll_variation_sync(self, variation_id: str) -> Optional[Dict[str, Any]]:
        """Poll for a variation/upscale job completion."""
        for attempt in range(MAX_POLL_ATTEMPTS):
            time.sleep(min(POLL_INTERVAL_SECONDS * (1.2 ** attempt), 10))
            try:
                response = requests.get(
                    f"{BASE_URL}/variations/{variation_id}",
                    headers=self._headers,
                    timeout=15,
                )
                response.raise_for_status()
                data = response.json()
            except requests.exceptions.RequestException as e:
                logger.warning("Variation poll %d failed: %s", attempt, e)
                continue

            gen = data.get("generated_image_variation_generic", [])
            if gen and len(gen) > 0:
                item = gen[0]
                status = item.get("status", "")
                if status == "COMPLETE":
                    logger.info("Upscale complete: %s", variation_id)
                    return item
                elif status == "FAILED":
                    logger.error("Upscale failed: %s", item.get("failReason", "unknown"))
                    return None
                else:
                    logger.debug("Upscale poll %d: status=%s", attempt, status)

        logger.error("Upscale timed out after %d polls", MAX_POLL_ATTEMPTS)
        return None

    # ══════════════════════════════════════════════════════════════
    # Phase 2: Anatomy Repair — Canvas Inpaint + Phoenix Img2Img
    # ══════════════════════════════════════════════════════════════

    def repair_with_phoenix(
        self,
        base_image_id: str,
        repair_prompt: str = "",
        negative_prompt: str = (
            "mutation, bad proportions, worst quality, extra digit, "
            "fewer digits, (bad anatomy:1.2), (bad hands:1.2), bent prop"
        ),
        character_ref_image_id: Optional[str] = None,
        img2img_strength: float = 0.42,
        character_ref_strength: str = "High",
    ) -> Optional[GeneratedImage]:
        """
        Phase 2 Path B: Phoenix Img2Img for global polish + anatomy repair.

        VALIDATED WORKFLOW (Master Production Pipeline):
        - Image Guidance 1: Base image as Img2Img at strength 0.40-0.45
        - Image Guidance 2: Raw training photo as Character Reference (High)
        - Phoenix processes negative prompts (unlike Flux Dev)
        - This preserves identity while repairing hands/props

        Args:
            base_image_id: Leonardo image ID from Phase 1 generation
            repair_prompt: Prompt focusing on what to fix
            negative_prompt: Anatomy-focused negatives
            character_ref_image_id: Raw reference photo ID for identity lock
            img2img_strength: 0.40-0.45 validated range
            character_ref_strength: "High" for strict identity preservation
        """
        if not requests:
            return None

        self._rate_limit_sync()

        # Build controlnets for dual image guidance
        controlnets = []

        # Guidance 1: Base image as Img2Img
        # (handled via init_image_id + init_strength in payload)

        # Guidance 2: Character Reference for identity lock
        if character_ref_image_id:
            controlnets.append({
                "initImageId": character_ref_image_id,
                "initImageType": "UPLOADED",
                "preprocessorId": 397,  # Character Reference for Phoenix
                "strengthType": character_ref_strength,
            })

        # API NOTE (validated 2026-04):
        # - init_generation_image_id: for generated images (not init_image_id)
        # - init_strength: 0.1-0.9 range
        # - Phoenix uses negative_prompt (unlike Flux Dev)
        payload = {
            "prompt": repair_prompt,
            "negative_prompt": negative_prompt,
            "modelId": "de7d3faf-762f-48e0-b3b7-9d0ac3a3fcf3",  # Phoenix 1.0
            "width": 1472,
            "height": 832,
            "num_images": 2,  # Generate pair, pick best
            "alchemy": True,
            "public": False,
            "init_generation_image_id": base_image_id,
            "init_strength": img2img_strength,
        }

        if controlnets:
            payload["controlnets"] = controlnets

        logger.info(
            "Phase 2 Repair: Phoenix Img2Img (strength=%.2f, char_ref=%s)",
            img2img_strength,
            "YES" if character_ref_image_id else "NO",
        )

        try:
            response = requests.post(
                f"{BASE_URL}/generations",
                headers=self._headers,
                json=payload,
                timeout=30,
            )
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.RequestException as e:
            logger.error("Repair submission failed: %s", e)
            return None

        generation_id = data.get("sdGenerationJob", {}).get("generationId", "")
        if not generation_id:
            logger.error("No generation ID from repair: %s", data)
            return None

        logger.info("Repair generation submitted: %s", generation_id)

        # Poll and download
        images = self._poll_for_completion_sync(generation_id)
        downloaded = []
        for img_data in images:
            img = self._download_image_sync(img_data, f"repair_{generation_id}")
            if img:
                downloaded.append(img)

        if downloaded:
            logger.info("Repair complete: %d candidates", len(downloaded))
            return downloaded[0]  # Caller should quality-gate both
        else:
            logger.warning("Repair generation returned no images")
            return None

    def repair_candidates(
        self,
        base_image_id: str,
        repair_prompt: str = "",
        negative_prompt: str = (
            "mutation, bad proportions, worst quality, extra digit, "
            "fewer digits, (bad anatomy:1.2), (bad hands:1.2), bent prop"
        ),
        character_ref_image_id: Optional[str] = None,
        img2img_strength: float = 0.42,
    ) -> List[GeneratedImage]:
        """
        Like repair_with_phoenix but returns ALL candidates for quality gating.
        """
        if not requests:
            return []

        self._rate_limit_sync()

        controlnets = []
        if character_ref_image_id:
            controlnets.append({
                "initImageId": character_ref_image_id,
                "initImageType": "UPLOADED",
                "preprocessorId": 397,
                "strengthType": "High",
            })

        payload = {
            "prompt": repair_prompt,
            "negative_prompt": negative_prompt,
            "modelId": "de7d3faf-762f-48e0-b3b7-9d0ac3a3fcf3",
            "width": 1472,
            "height": 832,
            "num_images": 4,  # More candidates = better chance of quality pass
            "alchemy": True,
            "public": False,
            "init_generation_image_id": base_image_id,
            "init_strength": img2img_strength,
        }
        if controlnets:
            payload["controlnets"] = controlnets

        try:
            response = requests.post(
                f"{BASE_URL}/generations",
                headers=self._headers,
                json=payload,
                timeout=30,
            )
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.RequestException as e:
            logger.error("Repair candidates failed: %s", e)
            return []

        generation_id = data.get("sdGenerationJob", {}).get("generationId", "")
        if not generation_id:
            return []

        images = self._poll_for_completion_sync(generation_id)
        downloaded = []
        for img_data in images:
            img = self._download_image_sync(img_data, f"repair_{generation_id}")
            if img:
                downloaded.append(img)

        return downloaded

    # ══════════════════════════════════════════════════════════════
    # Phase 4: Motion 3.0 — Video Generation from Still
    # ══════════════════════════════════════════════════════════════

    def generate_video(
        self,
        image_id: str,
        motion_prompt: str = "",
        motion_strength: int = 3,
        model: str = "MOTION2",
        image_type: str = "GENERATED",
    ) -> Optional[Dict[str, Any]]:
        """
        Phase 4: Generate video from an upscaled production still.

        API NOTE (validated against docs 2026-04):
        - Uses POST /generations-image-to-video (current endpoint)
        - model: MOTION2, VEO3, MOTION2FAST, VEO3FAST, KLING2_1, KLING2_5
        - Required params: prompt, imageId, imageType (GENERATED or UPLOADED)
        - motionStrength is for the legacy SVD endpoint; the new endpoint
          doesn't use it directly — motion is controlled via prompt + model.

        VALIDATED RULES (Master Production Pipeline):
        - Do NOT describe the character in the motion prompt.
          Only describe physics: camera movement, particles, atmosphere.
        - Use the upscaled still (Phase 3 output), not the base image.

        Args:
            image_id: Leonardo image ID of the upscaled production still
            motion_prompt: Physics-only prompt (no character description)
                Example: "Slow cinematic dolly push-in. Floating atmospheric
                mist. Fluid 120fps motion. Particles drifting."
            motion_strength: Legacy param; kept for SVD fallback
            model: MOTION2 (default), VEO3, MOTION2FAST, etc.
            image_type: GENERATED or UPLOADED

        Returns:
            Dict with video generation details, or None on failure.
        """
        if not requests:
            return None

        self._rate_limit_sync()

        # Primary endpoint: image-to-video (supports Motion 2.0+, VEO3, Kling)
        payload = {
            "prompt": motion_prompt or "Cinematic slow motion. Atmospheric particles drifting.",
            "imageId": image_id,
            "imageType": image_type,
            "model": model,
            "isPublic": False,
        }

        logger.info(
            "Phase 4: Video generation (model=%s, prompt=%d chars)",
            model, len(motion_prompt),
        )

        try:
            response = requests.post(
                f"{BASE_URL}/generations-image-to-video",
                headers=self._headers,
                json=payload,
                timeout=30,
            )
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.RequestException as e:
            # Fallback to legacy SVD endpoint
            logger.warning(
                "Image-to-video endpoint failed (%s) — trying legacy SVD", e
            )
            return self._generate_video_svd_fallback(
                image_id, motion_prompt, motion_strength
            )

        # Parse response — the key varies by endpoint version
        motion_id = (
            data.get("imageToVideoGenerationJob", {}).get("generationId")
            or data.get("motionSvdGenerationJob", {}).get("generationId")
            or data.get("generationId", "")
        )
        if not motion_id:
            logger.error("No video generation ID: %s", data)
            return None

        cost = (
            data.get("imageToVideoGenerationJob", {}).get("apiCreditCost")
            or data.get("apiCreditCost")
        )
        logger.info("Video submitted: id=%s, cost=%s", motion_id, cost)

        # Poll for video completion
        video_url = self._poll_video_sync(motion_id)
        if not video_url:
            return None

        # Download video
        video_path = self._download_video_sync(video_url, motion_id)

        return {
            "motion_id": motion_id,
            "video_url": video_url,
            "local_path": video_path,
            "cost": cost,
            "model": model,
            "prompt": motion_prompt,
        }

    def _generate_video_svd_fallback(
        self,
        image_id: str,
        motion_prompt: str,
        motion_strength: int,
    ) -> Optional[Dict[str, Any]]:
        """Legacy SVD motion endpoint fallback."""
        if motion_strength > 5:
            logger.warning("Clamping SVD motion strength %d → 5", motion_strength)
            motion_strength = 5

        payload = {
            "imageId": image_id,
            "motionStrength": motion_strength,
            "isPublic": False,
        }
        if motion_prompt:
            payload["prompt"] = motion_prompt

        try:
            response = requests.post(
                f"{BASE_URL}/generations-motion-svd",
                headers=self._headers,
                json=payload,
                timeout=30,
            )
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.RequestException as e:
            logger.error("SVD fallback also failed: %s", e)
            return None

        motion_id = data.get("motionSvdGenerationJob", {}).get("generationId", "")
        if not motion_id:
            return None

        cost = data.get("motionSvdGenerationJob", {}).get("apiCreditCost")
        video_url = self._poll_video_sync(motion_id)
        if not video_url:
            return None

        video_path = self._download_video_sync(video_url, motion_id)
        return {
            "motion_id": motion_id,
            "video_url": video_url,
            "local_path": video_path,
            "cost": cost,
            "model": "SVD_LEGACY",
            "motion_strength": motion_strength,
            "prompt": motion_prompt,
        }

    def _poll_video_sync(self, generation_id: str) -> Optional[str]:
        """Poll for video generation completion. Returns video URL."""
        for attempt in range(MAX_POLL_ATTEMPTS * 2):  # Videos take longer
            time.sleep(min(POLL_INTERVAL_SECONDS * (1.1 ** attempt), 15))
            try:
                response = requests.get(
                    f"{BASE_URL}/generations/{generation_id}",
                    headers=self._headers,
                    timeout=15,
                )
                response.raise_for_status()
                data = response.json()
            except requests.exceptions.RequestException as e:
                logger.warning("Video poll %d failed: %s", attempt, e)
                continue

            gen = data.get("generations_by_pk", {})
            status = gen.get("status", "")

            if status == "COMPLETE":
                images = gen.get("generated_images", [])
                if images and images[0].get("motionMP4URL"):
                    url = images[0]["motionMP4URL"]
                    logger.info("Video complete: %s", url[:80])
                    return url
                elif images and images[0].get("url"):
                    # Some endpoints return video URL in 'url' field
                    return images[0]["url"]
                logger.warning("Video complete but no MP4 URL found")
                return None
            elif status == "FAILED":
                logger.error("Video generation failed: %s", gen.get("failReason"))
                return None
            else:
                if attempt % 5 == 0:
                    logger.debug("Video poll %d: status=%s", attempt, status)

        logger.error("Video generation timed out")
        return None

    def _download_video_sync(self, url: str, generation_id: str) -> Optional[str]:
        """Download video MP4 to local storage."""
        try:
            response = requests.get(url, timeout=120)
            response.raise_for_status()
        except requests.exceptions.RequestException as e:
            logger.error("Video download failed: %s", e)
            return None

        gen_dir = self.output_dir / f"video_{generation_id}"
        gen_dir.mkdir(parents=True, exist_ok=True)
        video_path = gen_dir / f"{generation_id}.mp4"
        video_path.write_bytes(response.content)

        logger.info("Video saved: %s (%dKB)", video_path, len(response.content) // 1024)
        return str(video_path)

    # ══════════════════════════════════════════════════════════════
    # Full Production Pipeline
    # ══════════════════════════════════════════════════════════════

    def generate_and_upscale(
        self,
        prompt: 'LeonardoPrompt',
        upscale_style: str = "REALISTIC",
        creativity_strength: int = 3,
        similarity: int = 8,
        quality_gate: Optional['ImageQualityGate'] = None,
    ) -> GenerationResult:
        """
        Full enterprise pipeline with quality gate:
        1. Generate base image (Phoenix Ultra or Alchemy)
        2. Poll and download
        3. Quality gate — assess base image before upscaling
        4. Upscale ONLY if quality gate passes

        Args:
            quality_gate: Optional ImageQualityGate instance.
                          If provided, base image is evaluated before upscaling.
                          If image fails the gate, upscale is skipped entirely.
                          If not provided, upscales unconditionally (legacy behavior).

        Returns GenerationResult with upscaled image appended (if quality passed).
        """
        # Step 1+2: Generate and download
        result = self.generate(prompt)
        if not result.success or not result.images:
            return result

        best_image = result.images[0]

        # Step 3: Quality gate (if provided)
        if quality_gate and best_image.local_path:
            image_path = best_image.webp_path or best_image.local_path
            verdict = quality_gate.evaluate(image_path)

            if not verdict.should_upscale:
                logger.warning(
                    "Quality gate REJECTED image %s (score=%.3f): %s — skipping upscale",
                    best_image.image_id,
                    verdict.composite_score,
                    verdict.rejection_reason,
                )
                return result

            logger.info(
                "Quality gate PASSED image %s (score=%.3f) — proceeding to upscale",
                best_image.image_id,
                verdict.composite_score,
            )

        # Step 4: Upscale
        logger.info("Upscaling best image %s to max resolution", best_image.image_id)

        upscaled = self.upscale(
            generated_image_id=best_image.image_id,
            style=upscale_style,
            upscale_multiplier=2.0,
            creativity_strength=creativity_strength,
            similarity=similarity,
        )

        if upscaled:
            upscaled.generation_id = result.generation_id
            result.images.append(upscaled)
            logger.info(
                "Upscaled to %dx%d: %s",
                upscaled.width, upscaled.height,
                upscaled.webp_path or upscaled.local_path,
            )
        else:
            logger.warning("Upscale failed — returning base images only")

        return result

    # ══════════════════════════════════════════════════════════════
    # Utility methods
    # ══════════════════════════════════════════════════════════════

    def list_models(self) -> List[Dict[str, Any]]:
        """List available platform models."""
        if not requests:
            return []
        try:
            resp = requests.get(
                f"{BASE_URL}/platformModels",
                headers=self._headers,
                timeout=15,
            )
            resp.raise_for_status()
            return resp.json().get("custom_models", [])
        except Exception as e:
            logger.error("List models failed: %s", e)
            return []

    def get_generation(self, generation_id: str) -> Optional[Dict[str, Any]]:
        """Get details of a specific generation."""
        if not requests:
            return None
        try:
            resp = requests.get(
                f"{BASE_URL}/generations/{generation_id}",
                headers=self._headers,
                timeout=15,
            )
            resp.raise_for_status()
            return resp.json().get("generations_by_pk")
        except Exception as e:
            logger.error("Get generation failed: %s", e)
            return None

    def get_user_info(self) -> Optional[Dict[str, Any]]:
        """Get current user info and credit balance."""
        if not requests:
            return None
        try:
            resp = requests.get(
                f"{BASE_URL}/me",
                headers=self._headers,
                timeout=15,
            )
            resp.raise_for_status()
            return resp.json().get("user_details", [{}])[0]
        except Exception as e:
            logger.error("Get user info failed: %s", e)
            return None
