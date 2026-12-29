"""Image storage service with WebP conversion, responsive sizing, and SEO filenames."""

import io
import logging
import re
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class ResponsiveSize(BaseModel):
    """Responsive image size configuration."""

    name: str
    max_width: int
    max_height: int
    quality: int = 85


PRESET_SIZES: list[ResponsiveSize] = [
    ResponsiveSize(name="thumb", max_width=300, max_height=200, quality=80),
    ResponsiveSize(name="medium", max_width=768, max_height=512, quality=85),
    ResponsiveSize(name="large", max_width=1472, max_height=832, quality=90),
    ResponsiveSize(name="original", max_width=0, max_height=0, quality=95),
]


def _slugify(text: str) -> str:
    """Convert text to URL-safe slug."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_]+", "-", text)
    text = re.sub(r"-+", "-", text)
    return text.strip("-")


class ImageStorageService:
    """Service for storing and processing SEO-optimized images."""

    def __init__(self, base_dir: str = "tania_production/assets/images"):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def generate_seo_filename(self, topic: str, size_name: str, extension: str = "webp") -> str:
        """Generate an SEO-friendly filename from a topic.

        Args:
            topic: Content topic to slugify.
            size_name: Size variant name (thumb, medium, large, original).
            extension: File extension.

        Returns:
            Filename like "how-to-optimize-seo-large.webp".
        """
        slug = _slugify(topic)
        return f"{slug}-{size_name}.{extension}"

    async def save_image(
        self, image_bytes: bytes, topic: str, content_type: str = "image/png"
    ) -> dict:
        """Save image bytes, converting to WebP.

        Args:
            image_bytes: Raw image data.
            topic: Topic for filename generation.
            content_type: MIME type of the source image.

        Returns:
            Dict with path, size_bytes, width, height, format.
        """
        try:
            from PIL import Image
        except ImportError:
            logger.warning("Pillow not installed, saving raw bytes")
            filename = self.generate_seo_filename(topic, "original", "png")
            path = self.base_dir / filename
            path.write_bytes(image_bytes)
            return {"path": str(path), "size_bytes": len(image_bytes)}

        img = Image.open(io.BytesIO(image_bytes))
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
        else:
            img = img.convert("RGB")

        filename = self.generate_seo_filename(topic, "original", "webp")
        path = self.base_dir / filename

        buffer = io.BytesIO()
        img.save(buffer, format="WEBP", quality=95)
        path.write_bytes(buffer.getvalue())

        return {
            "path": str(path),
            "size_bytes": buffer.tell(),
            "width": img.width,
            "height": img.height,
            "format": "webp",
        }

    async def create_responsive_versions(self, source_path: Path, topic: str) -> list[dict]:
        """Create responsive image versions from a source file.

        Args:
            source_path: Path to the source image.
            topic: Topic for filename generation.

        Returns:
            List of dicts with path, width, height, size_bytes for each version.
        """
        try:
            from PIL import Image
        except ImportError:
            logger.error("Pillow required for responsive versions")
            return []

        img = Image.open(source_path)
        results = []

        for size in PRESET_SIZES:
            if size.max_width == 0 and size.max_height == 0:
                continue  # Skip original

            if img.width <= size.max_width and img.height <= size.max_height:
                continue  # Source already smaller

            # Calculate new dimensions maintaining aspect ratio
            ratio = min(size.max_width / img.width, size.max_height / img.height)
            new_w = int(img.width * ratio)
            new_h = int(img.height * ratio)

            resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
            filename = self.generate_seo_filename(topic, size.name, "webp")
            save_path = self.base_dir / filename

            buffer = io.BytesIO()
            resized.save(buffer, format="WEBP", quality=size.quality)
            save_path.write_bytes(buffer.getvalue())

            results.append(
                {
                    "path": str(save_path),
                    "width": new_w,
                    "height": new_h,
                    "size_bytes": buffer.tell(),
                }
            )
            logger.info(f"Created {size.name} version: {save_path} ({new_w}x{new_h})")

        return results

    def get_image_path(self, topic: str, size_name: str = "large") -> Path:
        """Get expected image path for a topic and size.

        Args:
            topic: Content topic.
            size_name: Size variant name.

        Returns:
            Path to the image file.
        """
        filename = self.generate_seo_filename(topic, size_name)
        return self.base_dir / filename

    async def cleanup_unused(self, used_topics: list[str], days_old: int = 30) -> int:
        """Remove images not in the used_topics list.

        Args:
            used_topics: List of active topic slugs to keep.
            days_old: Minimum age in days for deletion.

        Returns:
            Number of files removed.
        """
        import time

        used_slugs = {_slugify(t) for t in used_topics}
        cutoff = time.time() - (days_old * 86400)
        removed = 0

        for path in self.base_dir.glob("*.webp"):
            if path.stat().st_mtime < cutoff:
                slug_parts = path.stem.rsplit("-", 1)
                if len(slug_parts) >= 2 and slug_parts[0] not in used_slugs:
                    path.unlink()
                    removed += 1
                    logger.info(f"Cleaned up: {path}")

        return removed
