"""Process screen capture → OCR / vision → transcript."""

from __future__ import annotations

import base64
import logging
import os
from pathlib import Path

from core.screen.ocr import extract_text_from_png
from core.screen.vision import describe_screenshot, vision_available

logger = logging.getLogger(__name__)

MIN_OCR_CHARS = 4

CAPTURES_DIR = Path(
    os.getenv(
        "LAZUR_DATA_DIR",
        Path.home() / "Library/Application Support/LAZUR",
    )
).resolve() / "captures"


async def process_screen_capture(png_bytes: bytes | None = None) -> tuple[str, str]:
    """
    Returns (text, source).
    source: 'ocr' | 'vision' | 'error' | 'empty' | 'cancelled' | 'no_image'
    """
    if not png_bytes:
        return "", "no_image"

    logger.info("Screen capture: %d bytes", len(png_bytes))

    ocr_text = extract_text_from_png(png_bytes)
    logger.info("OCR result: %d chars", len(ocr_text))

    if len(ocr_text) >= MIN_OCR_CHARS:
        return ocr_text, "ocr"

    if await vision_available():
        vision_text = await describe_screenshot(png_bytes)
        if vision_text and len(vision_text) >= MIN_OCR_CHARS:
            return vision_text, "vision"

    if ocr_text:
        return ocr_text, "ocr"

    return "", "empty"


def load_capture_image(
    image_path: str | None = None,
    image_b64: str | None = None,
) -> bytes | None:
    if image_path:
        try:
            path = Path(image_path).expanduser().resolve()
            captures_root = CAPTURES_DIR.resolve()
            if captures_root not in path.parents:
                logger.warning("Rejected capture path outside captures dir: %s", path)
                return None
            if not path.exists():
                logger.warning("Capture file missing: %s", path)
                return None
            data = path.read_bytes()
            logger.info("Loaded capture file %s (%d bytes)", path, len(data))
            return data if len(data) >= 200 else None
        except Exception:
            logger.exception("Failed to read capture file")
            return None

    if image_b64:
        try:
            data = base64.b64decode(image_b64, validate=True)
            return data if len(data) >= 200 else None
        except Exception:
            logger.exception("invalid image_b64")
            return None

    return None
