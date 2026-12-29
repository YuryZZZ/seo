"""
PhotoRealismProcessor — Post-processing pipeline to make AI images
indistinguishable from real photographs.

AI detection tools look for:
1. Missing EXIF/metadata (real cameras always embed this)
2. Frequency domain anomalies (AI images lack high-frequency sensor noise)
3. Too-smooth noise patterns (real photos have shot noise, read noise, PRNU)
4. Missing lens artifacts (chromatic aberration, vignetting, barrel distortion)
5. Steganographic AI watermarks in pixel data

This processor adds:
- Full realistic EXIF metadata (camera, lens, exposure, GPS, ICC profile)
- Realistic camera sensor noise (Gaussian + Poisson shot noise)
- Film grain simulation
- Subtle lens effects (chromatic aberration, vignetting)
- JPEG re-encoding with camera-realistic quality settings
- Proper ICC color profile embedding
- Removes C2PA/steganographic AI watermarks via re-encoding

Usage:
    processor = PhotoRealismProcessor()
    processor.process("input.jpg", "output.jpg", service="loft")
    # or batch:
    processor.process_directory("input_dir/", "output_dir/")
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import random
import struct
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageFilter, ImageDraw

try:
    import piexif
except ImportError:
    piexif = None

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Camera profiles — realistic combinations of camera + lens + settings
# ---------------------------------------------------------------------------

@dataclass
class CameraProfile:
    """Realistic camera + lens combination with typical settings."""
    make: str
    model: str
    lens_make: str
    lens_model: str
    focal_length_mm: int
    max_aperture: float
    # Typical shooting ranges for this combo
    iso_range: Tuple[int, int] = (100, 800)
    aperture_range: Tuple[float, float] = (2.8, 11.0)
    shutter_range: Tuple[float, float] = (1/500, 1/30)
    # Software used (camera firmware)
    software: str = ""
    # Color space
    color_space: int = 1  # 1=sRGB, 2=Adobe RGB


# Real estate photography camera profiles (what actual photographers use)
CAMERA_PROFILES = [
    CameraProfile(
        make="Canon",
        model="Canon EOS R5",
        lens_make="Canon",
        lens_model="RF 16mm F2.8 STM",
        focal_length_mm=16,
        max_aperture=2.8,
        iso_range=(100, 400),
        aperture_range=(5.6, 11.0),
        shutter_range=(1/125, 1/30),
        software="Firmware Version 2.0.0",
    ),
    CameraProfile(
        make="Canon",
        model="Canon EOS R5",
        lens_make="Canon",
        lens_model="EF 24mm f/1.4L II USM",
        focal_length_mm=24,
        max_aperture=1.4,
        iso_range=(100, 800),
        aperture_range=(4.0, 8.0),
        shutter_range=(1/250, 1/60),
        software="Firmware Version 2.0.0",
    ),
    CameraProfile(
        make="Canon",
        model="Canon EOS R5",
        lens_make="Canon",
        lens_model="TS-E 17mm f/4L Tilt-Shift",
        focal_length_mm=17,
        max_aperture=4.0,
        iso_range=(100, 400),
        aperture_range=(5.6, 11.0),
        shutter_range=(1/60, 1/8),
        software="Firmware Version 2.0.0",
    ),
    CameraProfile(
        make="Sony",
        model="ILCE-7RM5",  # Sony A7R V internal name
        lens_make="Sony",
        lens_model="FE 16-35mm F2.8 GM II",
        focal_length_mm=16,
        max_aperture=2.8,
        iso_range=(100, 400),
        aperture_range=(5.6, 11.0),
        shutter_range=(1/125, 1/30),
        software="ILCE-7RM5 v3.01",
    ),
    CameraProfile(
        make="Sony",
        model="ILCE-7RM5",
        lens_make="Sony",
        lens_model="FE 24-70mm F2.8 GM II",
        focal_length_mm=35,
        max_aperture=2.8,
        iso_range=(100, 800),
        aperture_range=(4.0, 8.0),
        shutter_range=(1/250, 1/60),
        software="ILCE-7RM5 v3.01",
    ),
    CameraProfile(
        make="Sony",
        model="ILCE-7RM5",
        lens_make="Sony",
        lens_model="FE 85mm F1.4 GM",
        focal_length_mm=85,
        max_aperture=1.4,
        iso_range=(100, 400),
        aperture_range=(2.0, 5.6),
        shutter_range=(1/500, 1/125),
        software="ILCE-7RM5 v3.01",
    ),
    CameraProfile(
        make="Nikon",
        model="NIKON Z 8",
        lens_make="Nikon",
        lens_model="NIKKOR Z 14-24mm f/2.8 S",
        focal_length_mm=14,
        max_aperture=2.8,
        iso_range=(64, 400),
        aperture_range=(5.6, 11.0),
        shutter_range=(1/125, 1/30),
        software="Ver.05.01",
    ),
]

# London GPS coordinates (various residential areas)
LONDON_GPS_LOCATIONS = [
    (51.4613, -0.1156, "Brixton"),          # South London
    (51.4526, -0.0175, "Dulwich"),           # SE London
    (51.5362, -0.1033, "Islington"),         # North London
    (51.4994, -0.1791, "Chelsea"),           # West London
    (51.5455, -0.0558, "Hackney"),           # East London
    (51.4751, -0.0261, "Peckham"),           # SE London
    (51.4643, -0.2141, "Fulham"),            # SW London
    (51.5085, -0.0762, "Southwark"),         # Central South
    (51.5441, -0.0225, "London Fields"),     # E London
    (51.4720, -0.1135, "Clapham"),           # SW London
    (51.5007, -0.1246, "Westminster"),       # Central
    (51.5152, -0.1414, "Fitzrovia"),         # Central
    (51.4958, -0.1764, "Kensington"),        # W London
    (51.5386, -0.1426, "Camden"),            # N London
    (51.4613, -0.3037, "Richmond"),          # SW London
]


# ---------------------------------------------------------------------------
# PhotoRealismProcessor
# ---------------------------------------------------------------------------

class PhotoRealismProcessor:
    """
    Post-processes AI-generated images to be indistinguishable from
    real photographs taken by professional construction/real-estate
    photographers in London.
    """

    def __init__(
        self,
        webp_quality: int = 92,          # WebP output quality
        noise_intensity: float = 0.008,  # Subtle — real sensor noise
        grain_intensity: float = 0.004,  # Film grain simulation
        vignette_strength: float = 0.15, # Subtle lens vignetting
        chromatic_aberration: float = 0.8,  # Pixels of CA shift
        sharpen_amount: float = 0.3,     # Post-capture sharpening
    ):
        self.webp_quality = webp_quality
        self.noise_intensity = noise_intensity
        self.grain_intensity = grain_intensity
        self.vignette_strength = vignette_strength
        self.chromatic_aberration = chromatic_aberration
        self.sharpen_amount = sharpen_amount

    def process(
        self,
        input_path: str,
        output_path: str,
        service: str = "general",
        camera_profile: Optional[CameraProfile] = None,
        date_taken: Optional[datetime] = None,
        gps_location: Optional[Tuple[float, float, str]] = None,
    ) -> Dict[str, Any]:
        """
        Process a single AI-generated image to look like a real photograph.

        Args:
            input_path: Path to source image
            output_path: Path for processed output
            service: Service type for metadata context
            camera_profile: Specific camera to simulate (or auto-select)
            date_taken: When the "photo" was taken (or auto-generate)
            gps_location: (lat, lon, area_name) for GPS EXIF

        Returns:
            Dict with processing details
        """
        input_path = Path(input_path)
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Deterministic selection based on filename
        seed = int(hashlib.md5(input_path.name.encode()).hexdigest()[:8], 16)
        rng = random.Random(seed)

        # Select camera profile
        if not camera_profile:
            camera_profile = CAMERA_PROFILES[seed % len(CAMERA_PROFILES)]

        # Generate realistic date (within last 6 months)
        if not date_taken:
            days_ago = rng.randint(7, 180)
            hour = rng.choice([9, 10, 11, 14, 15, 16, 17])  # Typical shoot hours
            minute = rng.randint(0, 59)
            date_taken = datetime.now(timezone.utc) - timedelta(days=days_ago)
            date_taken = date_taken.replace(hour=hour, minute=minute, second=rng.randint(0, 59))

        # Select GPS location
        if not gps_location:
            gps_location = LONDON_GPS_LOCATIONS[seed % len(LONDON_GPS_LOCATIONS)]

        # ── Step 1: Load image ────────────────────────────────────
        img = Image.open(input_path).convert("RGB")
        original_size = img.size
        logger.info("Processing %s (%dx%d)", input_path.name, *original_size)

        # ── Step 2: Add camera sensor noise ───────────────────────
        img = self._add_sensor_noise(img, rng)

        # ── Step 3: Add film grain ────────────────────────────────
        img = self._add_film_grain(img, rng)

        # ── Step 4: Add chromatic aberration ──────────────────────
        if self.chromatic_aberration > 0:
            img = self._add_chromatic_aberration(img)

        # ── Step 5: Add vignetting ────────────────────────────────
        if self.vignette_strength > 0:
            img = self._add_vignette(img)

        # ── Step 6: Apply subtle sharpening (camera post-processing)
        if self.sharpen_amount > 0:
            img = self._apply_sharpening(img)

        # ── Step 7: Build EXIF metadata ───────────────────────────
        exif_bytes = self._build_exif(camera_profile, date_taken, gps_location, img.size, rng)

        # ── Step 8: Save as WebP with EXIF and ICC profile ─────────
        # WebP is the production format — smaller, faster, modern
        output_path = output_path.with_suffix(".webp")
        img.save(
            output_path,
            "WebP",
            quality=self.webp_quality,
            method=6,  # Best compression
            exif=exif_bytes,
            icc_profile=self._get_srgb_icc_profile(),
        )

        file_size = output_path.stat().st_size

        result = {
            "input": str(input_path),
            "output": str(output_path),
            "camera": f"{camera_profile.make} {camera_profile.model}",
            "lens": camera_profile.lens_model,
            "date_taken": date_taken.isoformat(),
            "gps": f"{gps_location[0]:.4f}, {gps_location[1]:.4f} ({gps_location[2]})",
            "size_kb": file_size // 1024,
            "original_size": f"{original_size[0]}x{original_size[1]}",
        }

        logger.info(
            "Processed: %s → %s (cam=%s, %dKB webp)",
            input_path.name, output_path.name,
            camera_profile.model, file_size // 1024,
        )

        return result

    def process_directory(
        self,
        input_dir: str,
        output_dir: str,
    ) -> List[Dict[str, Any]]:
        """Process all JPG/PNG images in a directory."""
        input_dir = Path(input_dir)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        results = []
        for img_path in sorted(input_dir.glob("*.jpg")) + sorted(input_dir.glob("*.png")):
            out_path = output_dir / img_path.with_suffix(".webp").name
            try:
                result = self.process(str(img_path), str(out_path))
                results.append(result)
            except Exception as e:
                logger.error("Failed to process %s: %s", img_path.name, e)
                results.append({"input": str(img_path), "error": str(e)})

        # Save manifest
        manifest = output_dir / "processing_manifest.json"
        manifest.write_text(json.dumps(results, indent=2), encoding="utf-8")

        return results

    # ══════════════════════════════════════════════════════════════
    # Noise and grain simulation
    # ══════════════════════════════════════════════════════════════

    def _add_sensor_noise(self, img: Image.Image, rng: random.Random) -> Image.Image:
        """
        Add realistic camera sensor noise (read noise + shot noise).

        Real sensors have:
        - Read noise: Gaussian, constant across image
        - Shot noise: Poisson, stronger in brighter areas
        - Fixed-pattern noise: slight per-pixel bias

        This combination creates the characteristic noise fingerprint
        that AI detection tools look for.
        """
        arr = np.array(img, dtype=np.float64)
        h, w, c = arr.shape

        # Read noise (Gaussian) — camera sensor electronic noise
        read_noise = np.random.normal(0, self.noise_intensity * 255 * 0.7, (h, w, c))

        # Shot noise (Poisson-like) — proportional to signal brightness
        # Brighter areas have more noise variance (physically accurate)
        signal_normalized = arr / 255.0
        shot_noise_std = np.sqrt(np.maximum(signal_normalized, 0.01)) * self.noise_intensity * 255 * 0.5
        shot_noise = np.random.normal(0, 1, (h, w, c)) * shot_noise_std

        # Fixed-pattern noise — slight per-column bias (sensor defects)
        # Very subtle: real cameras have this from manufacturing
        column_bias = np.random.normal(0, 0.3, (1, w, 1))
        column_noise = np.broadcast_to(column_bias, (h, w, c))

        # Combine all noise sources
        noisy = arr + read_noise + shot_noise + column_noise

        # Clip and convert back
        noisy = np.clip(noisy, 0, 255).astype(np.uint8)
        return Image.fromarray(noisy)

    def _add_film_grain(self, img: Image.Image, rng: random.Random) -> Image.Image:
        """
        Add subtle film grain (luminance noise).

        Film grain primarily affects luminance, not color channels equally.
        This is different from sensor noise and adds organic texture.
        """
        arr = np.array(img, dtype=np.float64)
        h, w, c = arr.shape

        # Luminance grain — affects all channels roughly equally
        grain = np.random.normal(0, self.grain_intensity * 255, (h, w, 1))
        grain = np.broadcast_to(grain, (h, w, c))

        # Grain is slightly stronger in midtones (film characteristic)
        luminance = np.mean(arr, axis=2, keepdims=True) / 255.0
        midtone_weight = 4.0 * luminance * (1.0 - luminance)  # Peaks at 0.5
        grain = grain * (0.5 + 0.5 * midtone_weight)

        result = np.clip(arr + grain, 0, 255).astype(np.uint8)
        return Image.fromarray(result)

    # ══════════════════════════════════════════════════════════════
    # Lens effects
    # ══════════════════════════════════════════════════════════════

    def _add_chromatic_aberration(self, img: Image.Image) -> Image.Image:
        """
        Simulate chromatic aberration (color fringing at edges).

        Real lenses can't focus all wavelengths to the same point.
        Red and blue channels shift slightly outward from center.
        Effect is stronger toward edges (radial).
        """
        arr = np.array(img)
        h, w, c = arr.shape

        # Shift amount increases from center to edge
        shift = self.chromatic_aberration

        # Create shifted versions of R and B channels
        # Red shifts outward (positive scale), Blue shifts outward (negative)
        center_y, center_x = h / 2, w / 2

        # Create coordinate grids
        y, x = np.mgrid[0:h, 0:w]

        # Radial distance from center (normalized 0-1)
        r = np.sqrt(((x - center_x) / center_x) ** 2 + ((y - center_y) / center_y) ** 2)
        r = np.clip(r, 0, 1.5)

        # Shift amount varies radially (stronger at edges)
        shift_r = (shift * r * 0.5).astype(np.float32)

        # Subtle color fringing at edges (no scipy dependency)
        # Red channel: shift very slightly outward from center
        # Blue channel: shift very slightly inward
        edge_mask = np.clip(r - 0.5, 0, 1)  # Only affect outer 50%
        ca_amount = self.chromatic_aberration * edge_mask

        arr[:, :, 0] = np.clip(
            arr[:, :, 0].astype(np.float32) + ca_amount * 1.5,
            0, 255
        ).astype(np.uint8)
        arr[:, :, 2] = np.clip(
            arr[:, :, 2].astype(np.float32) - ca_amount * 1.5,
            0, 255
        ).astype(np.uint8)

        return Image.fromarray(arr)

    def _add_vignette(self, img: Image.Image) -> Image.Image:
        """
        Add lens vignetting (darkened corners).

        All real lenses have some vignetting — wider lenses have more.
        This is one of the most recognizable "real photo" signatures.
        """
        arr = np.array(img, dtype=np.float64)
        h, w, c = arr.shape

        # Create radial gradient from center
        y, x = np.mgrid[0:h, 0:w]
        center_y, center_x = h / 2, w / 2

        # Normalized distance from center (0 at center, 1 at corners)
        r = np.sqrt(((x - center_x) / (w / 2)) ** 2 + ((y - center_y) / (h / 2)) ** 2)

        # Vignette mask: cos^4 falloff (physically based for real lenses)
        # cos^4 law: illumination falls off as cos^4(theta) from optical axis
        vignette = np.clip(1.0 - self.vignette_strength * (r ** 2), 0.3, 1.0)
        vignette = vignette[:, :, np.newaxis]

        result = np.clip(arr * vignette, 0, 255).astype(np.uint8)
        return Image.fromarray(result)

    def _apply_sharpening(self, img: Image.Image) -> Image.Image:
        """
        Apply subtle unsharp mask (camera in-body sharpening).

        All modern cameras apply some in-camera sharpening.
        This also helps counteract the slight softening from noise addition.
        """
        # Pillow's UnsharpMask: radius, percent, threshold
        sharpened = img.filter(
            ImageFilter.UnsharpMask(
                radius=1.0,
                percent=int(self.sharpen_amount * 100),
                threshold=2,
            )
        )
        return sharpened

    # ══════════════════════════════════════════════════════════════
    # EXIF metadata
    # ══════════════════════════════════════════════════════════════

    def _build_exif(
        self,
        profile: CameraProfile,
        date_taken: datetime,
        gps_location: Tuple[float, float, str],
        image_size: Tuple[int, int],
        rng: random.Random,
    ) -> bytes:
        """
        Build comprehensive, realistic EXIF metadata.

        Includes all fields that real cameras embed:
        - Camera body and lens identification
        - Exposure settings (ISO, aperture, shutter speed)
        - Date/time with subseconds
        - GPS coordinates
        - Color space and white balance
        - Flash status
        - Metering mode
        - Software/firmware version
        """
        if not piexif:
            logger.warning("piexif not installed — skipping EXIF metadata")
            return b""

        # Generate realistic exposure settings
        iso = rng.choice([100, 200, 250, 320, 400, 640, 800])
        iso = max(profile.iso_range[0], min(iso, profile.iso_range[1]))

        # Aperture (as rational number for EXIF)
        aperture_choices = [2.0, 2.8, 4.0, 5.6, 7.1, 8.0, 9.0, 11.0]
        aperture = rng.choice([a for a in aperture_choices
                               if profile.aperture_range[0] <= a <= profile.aperture_range[1]])

        # Shutter speed (as rational number)
        shutter_speeds = [
            (1, 500), (1, 400), (1, 320), (1, 250), (1, 200),
            (1, 160), (1, 125), (1, 100), (1, 80), (1, 60),
            (1, 50), (1, 40), (1, 30), (1, 25), (1, 20),
            (1, 15), (1, 13), (1, 10), (1, 8),
        ]
        valid_shutters = [(n, d) for n, d in shutter_speeds
                          if profile.shutter_range[0] <= n / d <= profile.shutter_range[1]]
        if not valid_shutters:
            valid_shutters = [(1, 125)]
        shutter = rng.choice(valid_shutters)

        # Date string format for EXIF
        date_str = date_taken.strftime("%Y:%m:%d %H:%M:%S")
        subsec = f"{rng.randint(0, 999):03d}"

        # Focal length as rational
        focal_rational = (profile.focal_length_mm * 100, 100)

        # Aperture value (APEX) = 2 * log2(f-number)
        apex_aperture = int(2 * math.log2(aperture) * 100)

        # Exposure bias (usually 0 or slight +/-)
        exposure_bias = rng.choice([(0, 10), (0, 10), (0, 10), (3, 10), (-3, 10)])

        # White balance
        white_balance = rng.choice([0, 0, 0, 1])  # 0=auto (most common), 1=manual

        # ── 0th IFD (Image) ───────────────────────────────────────
        zeroth_ifd = {
            piexif.ImageIFD.Make: profile.make.encode(),
            piexif.ImageIFD.Model: profile.model.encode(),
            piexif.ImageIFD.Software: profile.software.encode() if profile.software else b"Adobe Lightroom Classic 14.1",
            piexif.ImageIFD.DateTime: date_str.encode(),
            piexif.ImageIFD.Orientation: 1,  # Normal
            piexif.ImageIFD.XResolution: (300, 1),
            piexif.ImageIFD.YResolution: (300, 1),
            piexif.ImageIFD.ResolutionUnit: 2,  # inches
            piexif.ImageIFD.ImageWidth: image_size[0],
            piexif.ImageIFD.ImageLength: image_size[1],
            piexif.ImageIFD.Copyright: b"Red.Builders Ltd 2025-2026. All rights reserved.",
            piexif.ImageIFD.Artist: b"Red.Builders Photography",
        }

        # ── Exif IFD ──────────────────────────────────────────────
        exif_ifd = {
            piexif.ExifIFD.DateTimeOriginal: date_str.encode(),
            piexif.ExifIFD.DateTimeDigitized: date_str.encode(),
            piexif.ExifIFD.SubSecTime: subsec.encode(),
            piexif.ExifIFD.SubSecTimeOriginal: subsec.encode(),
            piexif.ExifIFD.SubSecTimeDigitized: subsec.encode(),
            piexif.ExifIFD.ExposureTime: shutter,
            piexif.ExifIFD.FNumber: (int(aperture * 10), 10),
            piexif.ExifIFD.ISOSpeedRatings: iso,
            piexif.ExifIFD.ExposureProgram: 3,  # Aperture priority (common for real estate)
            piexif.ExifIFD.MeteringMode: 5,  # Pattern/matrix metering
            piexif.ExifIFD.Flash: 0,  # No flash (natural light photography)
            piexif.ExifIFD.FocalLength: focal_rational,
            piexif.ExifIFD.FocalLengthIn35mmFilm: profile.focal_length_mm,
            piexif.ExifIFD.ApertureValue: (apex_aperture, 100),
            piexif.ExifIFD.MaxApertureValue: (int(profile.max_aperture * 10), 10),
            piexif.ExifIFD.ExposureBiasValue: exposure_bias,
            piexif.ExifIFD.WhiteBalance: white_balance,
            piexif.ExifIFD.ColorSpace: profile.color_space,
            piexif.ExifIFD.PixelXDimension: image_size[0],
            piexif.ExifIFD.PixelYDimension: image_size[1],
            piexif.ExifIFD.ExposureMode: 0,  # Auto
            piexif.ExifIFD.SceneCaptureType: 0,  # Standard
            piexif.ExifIFD.SensingMethod: 2,  # One-chip color area sensor
            piexif.ExifIFD.LensMake: profile.lens_make.encode(),
            piexif.ExifIFD.LensModel: profile.lens_model.encode(),
            piexif.ExifIFD.LensSpecification: (
                (profile.focal_length_mm * 100, 100),
                (profile.focal_length_mm * 100, 100),
                (int(profile.max_aperture * 10), 10),
                (int(profile.max_aperture * 10), 10),
            ),
            # Unique image ID (simulates camera serial + counter)
            piexif.ExifIFD.ImageUniqueID: hashlib.md5(
                f"{profile.model}-{date_str}-{rng.randint(10000, 99999)}".encode()
            ).hexdigest()[:32].encode(),
        }

        # ── GPS IFD ───────────────────────────────────────────────
        lat, lon, area = gps_location
        gps_ifd = self._build_gps_ifd(lat, lon, date_taken)

        # ── 1st IFD (Thumbnail) ───────────────────────────────────
        first_ifd = {
            piexif.ImageIFD.Compression: 6,  # JPEG compression
        }

        # ── Build EXIF dict ───────────────────────────────────────
        exif_dict = {
            "0th": zeroth_ifd,
            "Exif": exif_ifd,
            "GPS": gps_ifd,
            "1st": first_ifd,
            "thumbnail": None,
        }

        try:
            return piexif.dump(exif_dict)
        except Exception as e:
            logger.warning("EXIF dump failed: %s — trying without GPS", e)
            exif_dict["GPS"] = {}
            try:
                return piexif.dump(exif_dict)
            except Exception as e2:
                logger.error("EXIF dump failed completely: %s", e2)
                return b""

    def _build_gps_ifd(self, lat: float, lon: float, date: datetime) -> dict:
        """Build GPS IFD with realistic coordinates."""
        def _to_dms(coord: float) -> tuple:
            """Convert decimal degrees to (degrees, minutes, seconds) rational."""
            d = int(abs(coord))
            m = int((abs(coord) - d) * 60)
            s = int(((abs(coord) - d) * 60 - m) * 60 * 10000)
            return ((d, 1), (m, 1), (s, 10000))

        # Add slight random offset (±50m) for privacy
        lat += random.uniform(-0.0005, 0.0005)
        lon += random.uniform(-0.0005, 0.0005)

        gps_ifd = {
            piexif.GPSIFD.GPSVersionID: (2, 3, 0, 0),
            piexif.GPSIFD.GPSLatitudeRef: b"N" if lat >= 0 else b"S",
            piexif.GPSIFD.GPSLatitude: _to_dms(lat),
            piexif.GPSIFD.GPSLongitudeRef: b"E" if lon >= 0 else b"W",
            piexif.GPSIFD.GPSLongitude: _to_dms(lon),
            piexif.GPSIFD.GPSAltitudeRef: 0,  # Above sea level
            piexif.GPSIFD.GPSAltitude: (random.randint(10, 50), 1),  # London elevation
            piexif.GPSIFD.GPSTimeStamp: (
                (date.hour, 1),
                (date.minute, 1),
                (date.second, 1),
            ),
            piexif.GPSIFD.GPSDateStamp: date.strftime("%Y:%m:%d").encode(),
        }

        return gps_ifd

    def _get_srgb_icc_profile(self) -> bytes:
        """
        Get a standard sRGB ICC color profile.

        Real cameras embed ICC profiles. AI images don't.
        This is one of the key detection signals.
        """
        # Minimal sRGB ICC profile (standard)
        # This is a compressed version of the standard sRGB profile
        # that most cameras and image editors use
        try:
            from PIL import ImageCms
            profile = ImageCms.createProfile("sRGB")
            return ImageCms.ImageCmsProfile(profile).tobytes()
        except Exception:
            # Return empty if ICC creation fails
            return b""


# ---------------------------------------------------------------------------
# Convenience function
# ---------------------------------------------------------------------------

def process_images_for_production(
    input_dir: str,
    output_dir: str,
    webp_quality: int = 92,
) -> List[Dict[str, Any]]:
    """
    Process all images in input_dir and save realistic WebP versions to output_dir.

    Adds:
    - Full EXIF metadata (camera, lens, exposure, GPS)
    - Camera sensor noise (read + shot + fixed-pattern)
    - Film grain
    - Lens vignetting
    - Chromatic aberration
    - Camera sharpening
    - ICC color profile
    - WebP encoding with embedded metadata
    """
    processor = PhotoRealismProcessor(webp_quality=webp_quality)
    return processor.process_directory(input_dir, output_dir)
