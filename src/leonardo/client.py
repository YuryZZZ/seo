"""Leonardo AI API Client for SEO/GEO Framework."""

import asyncio
import logging
import time
from typing import Optional

import httpx

from .models import (
    GenerationRequestV1,
    GenerationRequestV2,
    GenerationResponse,
    GeneratedImage,
    APIVersion,
    GenerationStatus,
)
from .configs import SEOImageConfigs
from .exceptions import (
    LeonardoAPIError,
    LeonardoRateLimitError,
    LeonardoTimeoutError,
    LeonardoGenerationError,
)

logger = logging.getLogger(__name__)

BASE_URL_V1 = "https://cloud.leonardo.ai/api/rest/v1"
BASE_URL_V2 = "https://cloud.leonardo.ai/api/rest/v2"


class TokenBucketRateLimiter:
    """Token bucket rate limiter for API throttling."""

    def __init__(self, rate: int = 10, period: int = 60):
        self.rate = rate
        self.period = period
        self._tokens = float(rate)
        self._last_refill = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_refill
            self._tokens = min(self.rate, self._tokens + elapsed * (self.rate / self.period))
            self._last_refill = now
            if self._tokens < 1.0:
                wait_time = (1.0 - self._tokens) * (self.period / self.rate)
                await asyncio.sleep(wait_time)
                self._tokens = 0.0
            else:
                self._tokens -= 1.0


class LeonardoClient:
    """Async client for the Leonardo AI image generation API."""

    def __init__(
        self,
        api_key: str,
        max_retries: int = 5,
        base_delay: float = 10.0,
        max_delay: float = 300.0,
        poll_interval: float = 5.0,
        poll_timeout: int = 300,
    ):
        self.api_key = api_key
        self._client: Optional[httpx.AsyncClient] = None
        self._rate_limiter = TokenBucketRateLimiter(rate=10, period=60)
        self._max_retries = max_retries
        self._base_delay = base_delay
        self._max_delay = max_delay
        self._poll_interval = poll_interval
        self._poll_timeout = poll_timeout

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=30.0,
                headers={"Authorization": f"Bearer {self.api_key}"},
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    async def _retry_with_backoff(self, fn, *args, **kwargs):
        """Execute async function with exponential backoff retry."""
        last_exception = None
        for attempt in range(self._max_retries):
            try:
                return await fn(*args, **kwargs)
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 429:
                    retry_after = float(e.response.headers.get("Retry-After", self._base_delay))
                    logger.warning(f"Rate limited, waiting {retry_after}s")
                    await asyncio.sleep(retry_after)
                    last_exception = LeonardoRateLimitError(f"Rate limited: {e}", status_code=429)
                elif e.response.status_code >= 500:
                    delay = min(self._base_delay * (2**attempt), self._max_delay)
                    logger.warning(
                        f"Server error {e.response.status_code}, retry {attempt + 1}/{self._max_retries} in {delay}s"
                    )
                    await asyncio.sleep(delay)
                    last_exception = LeonardoAPIError(
                        f"Server error: {e}", status_code=e.response.status_code
                    )
                else:
                    raise LeonardoAPIError(
                        f"HTTP {e.response.status_code}: {e.response.text}",
                        status_code=e.response.status_code,
                    )
            except httpx.TimeoutException as e:
                delay = min(self._base_delay * (2**attempt), self._max_delay)
                logger.warning(f"Timeout, retry {attempt + 1}/{self._max_retries} in {delay}s")
                await asyncio.sleep(delay)
                last_exception = LeonardoTimeoutError(f"Request timeout: {e}")
            except httpx.RequestError as e:
                delay = min(self._base_delay * (2**attempt), self._max_delay)
                logger.warning(
                    f"Network error, retry {attempt + 1}/{self._max_retries} in {delay}s"
                )
                await asyncio.sleep(delay)
                last_exception = LeonardoAPIError(f"Network error: {e}")
        raise last_exception or LeonardoAPIError("Max retries exceeded")

    async def generate(
        self,
        prompt: str,
        model_id: Optional[str] = None,
        model: Optional[str] = None,
        api_version: APIVersion = APIVersion.V1,
        width: int = 1472,
        height: int = 832,
        contrast: float = 3.5,
        style_uuid: Optional[str] = None,
        num_images: int = 1,
        seed: Optional[int] = None,
        enhance_prompt: bool = False,
        enhance_prompt_instruction: Optional[str] = None,
        alchemy: bool = False,
        ultra: bool = False,
        **kwargs,
    ) -> GenerationResponse:
        """Generate images using Leonardo AI API."""
        await self._rate_limiter.acquire()

        if api_version == APIVersion.V1:
            body = {
                "modelId": model_id,
                "prompt": prompt,
                "contrast": contrast,
                "num_images": num_images,
                "width": width,
                "height": height,
                "styleUUID": style_uuid,
                "seed": seed,
                "enhancePrompt": enhance_prompt,
                "enhancePromptInstruction": enhance_prompt_instruction,
                "alchemy": alchemy,
                "ultra": ultra,
            }
            url = f"{BASE_URL_V1}/generations"
        elif api_version == APIVersion.V2:
            body = {
                "model": model,
                "public": False,
                "parameters": {
                    "prompt": prompt,
                    "quantity": num_images,
                    "width": width,
                    "height": height,
                    "seed": seed,
                    "prompt_enhance": "ON" if enhance_prompt else "OFF",
                    "style_ids": [style_uuid] if style_uuid else [],
                    "mode": kwargs.get("mode", "QUALITY"),
                    "guidances": kwargs.get("guidances"),
                },
            }
            url = f"{BASE_URL_V2}/generations"
        else:
            raise ValueError(f"Unsupported API version: {api_version}")

        # Remove None values
        if api_version == APIVersion.V1:
            body = {k: v for k, v in body.items() if v is not None}

        async def _do_post():
            client = await self._get_client()
            response = await client.post(url, json=body, headers=self._headers())
            response.raise_for_status()
            data = response.json()
            generation_id = data.get("sdGenerationJob", {}).get("generationId") or data.get(
                "generationId"
            )
            if not generation_id:
                raise LeonardoGenerationError(f"No generation ID in response: {data}")
            return generation_id

        generation_id = await self._retry_with_backoff(_do_post)
        return await self.wait_for_completion(generation_id)

    async def get_generation(self, generation_id: str) -> GenerationResponse:
        """Get generation status by ID."""
        url = f"{BASE_URL_V1}/generations/{generation_id}"

        async def _do_get():
            client = await self._get_client()
            response = await client.get(url, headers=self._headers())
            response.raise_for_status()
            return response.json()

        data = await self._retry_with_backoff(_do_get)
        gen_data = data.get("generations_by_pk", {})
        if not gen_data:
            raise LeonardoGenerationError("No generation data in response")

        images = gen_data.get("generated_images", [])
        return GenerationResponse(
            generation_id=generation_id,
            status=GenerationStatus(gen_data.get("status", "PENDING")),
            created_at=gen_data.get("created_at"),
            completed_at=gen_data.get("completed_at"),
            generated_images=[
                GeneratedImage(
                    url=img.get("url", ""),
                    id=img.get("id", ""),
                    num_tokens=img.get("num_tokens"),
                )
                for img in images
            ],
            error_message=gen_data.get("error_message"),
            credits_used=gen_data.get("credits_used"),
        )

    async def wait_for_completion(
        self, generation_id: str, timeout: Optional[int] = None
    ) -> GenerationResponse:
        """Poll until generation completes or times out."""
        timeout = timeout or self._poll_timeout
        start_time = time.monotonic()

        while time.monotonic() - start_time < timeout:
            await asyncio.sleep(self._poll_interval)
            result = await self.get_generation(generation_id)

            if result.status == GenerationStatus.COMPLETE:
                return result
            elif result.status == GenerationStatus.FAILED:
                raise LeonardoGenerationError(f"Generation failed: {result.error_message}")
            # Still PENDING or PROCESSING, continue polling

        raise LeonardoTimeoutError(f"Generation {generation_id} timed out after {timeout}s")

    async def download_image(self, url: str, save_path: str) -> str:
        """Download generated image to local file."""
        client = await self._get_client()
        response = await client.get(url)
        if response.status_code == 200:
            with open(save_path, "wb") as f:
                f.write(response.content)
            logger.info(f"Downloaded image to {save_path}")
            return save_path
        raise LeonardoAPIError(
            f"Failed to download image: HTTP {response.status_code}",
            status_code=response.status_code,
        )
