"""Extract text from screenshots using macOS Vision (via ocrmac)."""

from __future__ import annotations

import logging
import tempfile
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from core.screen.format import looks_like_code
from core.screen.ocr_cleanup import (
    _brace_imbalance,
    _expression_parseable,
    clean_ocr_code,
    looks_like_prose_task,
    score_ocr_code_quality,
    score_ocr_prose_quality,
    strip_window_chrome,
)

logger = logging.getLogger(__name__)

_MIN_OCR_WIDTH = 1200
_UPSCALE_TARGET = 1600
_TINY_WIDTH = 700
_TINY_UPSCALE_TARGET = 2800
_MIN_DARK_RATIO = 0.02


def _load_rgb(png_bytes: bytes) -> Image.Image:
    with Image.open(BytesIO(png_bytes)) as img:
        if img.mode in ("RGBA", "LA", "P"):
            return img.convert("RGB")
        return img.convert("RGB")


def _save_temp(img: Image.Image) -> Path:
    path = Path(tempfile.mktemp(suffix=".png", prefix="lazur_ocr_"))
    img.save(path, format="PNG")
    return path


def _content_crop_box(img: Image.Image, *, lum_threshold: int = 120) -> tuple[int, int, int, int] | None:
    """Crop to dark content region (code editor on bright background)."""
    rgb = np.asarray(img.convert("RGB"))
    gray = rgb.mean(axis=2)
    mask = gray < lum_threshold
    total = mask.size
    if mask.sum() < total * _MIN_DARK_RATIO:
        return None

    ys, xs = np.where(mask)
    pad = max(8, int(min(img.size) * 0.02))
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(img.width, int(xs.max()) + pad)
    y1 = min(img.height, int(ys.max()) + pad)

    if x1 - x0 < 80 or y1 - y0 < 40:
        return None
    if (x1 - x0) * (y1 - y0) > img.width * img.height * 0.98:
        return None
    return x0, y0, x1, y1


def _upscale(img: Image.Image, target_width: int = _UPSCALE_TARGET) -> Image.Image:
    w, h = img.size
    if w >= target_width:
        return img
    scale = target_width / w
    return img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)


def _enhance_for_ocr(img: Image.Image) -> Image.Image:
    """Boost contrast/sharpness — dark IDE themes confuse Vision on small crops."""
    from PIL import ImageEnhance

    w, h = img.size
    target = _TINY_UPSCALE_TARGET if w < _TINY_WIDTH else _UPSCALE_TARGET
    out = _upscale(img, target_width=target)
    out = ImageEnhance.Contrast(out).enhance(2.4)
    out = ImageEnhance.Sharpness(out).enhance(1.8)
    return out


def _build_ocr_variants(png_bytes: bytes) -> list[tuple[str, Image.Image]]:
    base = _load_rgb(png_bytes)
    variants: list[tuple[str, Image.Image]] = [("full", base)]

    crop_box = _content_crop_box(base)
    if crop_box:
        variants.append(("crop", base.crop(crop_box)))

    if base.width < _MIN_OCR_WIDTH:
        variants.append(("upscale", _upscale(base)))
        variants.append(("enhanced", _enhance_for_ocr(base)))

    if crop_box:
        cropped = base.crop(crop_box)
        if cropped.width < _MIN_OCR_WIDTH:
            variants.append(("crop_upscale", _upscale(cropped)))
            variants.append(("crop_enhanced", _enhance_for_ocr(cropped)))

    return variants


def _simple_flat_ocr(path: Path) -> str:
    """Reliable baseline — line text without bbox reconstruction."""
    from ocrmac import ocrmac

    ocr = ocrmac.OCR(str(path), language_preference=["en-US", "ru-RU"])
    annotations = ocr.recognize()
    lines: list[str] = []
    for item in annotations:
        if isinstance(item, (list, tuple)) and len(item) >= 1:
            text = str(item[0]).strip()
        else:
            text = str(item).strip()
        if text:
            lines.append(text)
    return "\n".join(lines).strip()


def _indent_from_boxes(
    items: list[tuple[str, float, list[float]]],
    img_width: int,
) -> str:
    if not items:
        return ""

    rows: list[tuple[float, float, str]] = []
    for text, _conf, bbox in items:
        if not text or not str(text).strip():
            continue
        if not bbox or len(bbox) < 4:
            rows.append((0.0, 0.0, str(text).strip()))
            continue
        x, y, _w, _h = bbox[:4]
        px_x = x * img_width if 0.0 <= x <= 1.0 else x
        rows.append((y, px_x, str(text).rstrip()))

    if not rows:
        return ""

    rows.sort(key=lambda r: (r[0], r[1]))
    min_x = min(r[1] for r in rows)

    xs = sorted({round(r[1], 1) for r in rows})
    step = 24.0
    if len(xs) >= 2:
        diffs = [b - a for a, b in zip(xs, xs[1:]) if b - a > 4]
        if diffs:
            step = sorted(diffs)[len(diffs) // 2]

    lines: list[str] = []
    last_y: float | None = None
    for y, px_x, text in rows:
        if last_y is not None and abs(y - last_y) > 0.02:
            lines.append("")
        level = max(0, round((px_x - min_x) / step))
        indent = "    " * level
        lines.append(f"{indent}{text.strip()}")
        last_y = y

    return "\n".join(lines).strip()


def _recognize_with_indent(path: Path, width: int) -> str:
    from ocrmac import ocrmac

    try:
        lt = ocrmac.OCR(
            str(path),
            framework="livetext",
            language_preference=["en-US", "ru-RU"],
            unit="line",
        )
        annotations = lt.recognize(detail=True)
        if annotations:
            text = _indent_from_boxes(
                [(str(t), float(c), list(b)) for t, c, b in annotations],
                width,
            )
            if len(text) >= 4:
                return text
    except Exception:
        logger.debug("livetext OCR unavailable", exc_info=True)

    ocr = ocrmac.OCR(str(path), language_preference=["en-US", "ru-RU"])
    try:
        annotations = ocr.recognize(px=True)
        if annotations:
            items = [(str(t), float(c), list(b)) for t, c, b in annotations]
            text = _indent_from_boxes(items, width)
            if len(text) >= 4:
                return text
    except Exception:
        logger.debug("vision px OCR failed", exc_info=True)

    return ""


def _ocr_image(img: Image.Image) -> list[tuple[int, str, str]]:
    path = _save_temp(img)
    try:
        width = img.size[0]
        indent_raw = _recognize_with_indent(path, width)
        flat_raw = _simple_flat_ocr(path)

        scored: list[tuple[int, str, str]] = []
        for raw, mode in ((indent_raw, "indent"), (flat_raw, "flat")):
            if len(raw.strip()) < 4:
                continue
            if looks_like_prose_task(raw) and not looks_like_code(raw):
                cleaned = strip_window_chrome(raw)
            else:
                cleaned = clean_ocr_code(raw)
            if looks_like_prose_task(raw) and not looks_like_code(raw):
                scored.append((score_ocr_prose_quality(cleaned), cleaned, mode))
            else:
                score = score_ocr_code_quality(cleaned)
                scored.append((score, cleaned, mode))
        return scored
    finally:
        path.unlink(missing_ok=True)


def _pick_best_text(
    all_scored: list[tuple[int, str, str]],
) -> tuple[str, str]:
    if not all_scored:
        return "", ""

    prose_pool = [
        c for c in all_scored if looks_like_prose_task(c[1]) and not looks_like_code(c[1])
    ]
    if prose_pool:
        prose_pool.sort(
            key=lambda c: (score_ocr_prose_quality(c[1]), len(c[1])),
            reverse=True,
        )
        best = prose_pool[0]
        return best[1], best[2]

    all_scored.sort(key=lambda item: item[0], reverse=True)
    best_score, best_text, best_mode = all_scored[0]

    top_score = all_scored[0][0]
    tied = [c for c in all_scored if c[0] == top_score]
    if len(tied) > 1:
        tied.sort(
            key=lambda c: (
                0 if _expression_parseable(c[1]) else 1,
                abs(_brace_imbalance(c[1])),
                c[0],
                -len(c[1]),
            )
        )
        best_score, best_text, best_mode = tied[0]

    return best_text, best_mode


def extract_text_from_png(png_bytes: bytes) -> str:
    if not png_bytes:
        return ""

    try:
        all_scored: list[tuple[int, str, str]] = []
        for variant_name, img in _build_ocr_variants(png_bytes):
            for score, cleaned, mode in _ocr_image(img):
                all_scored.append((score, cleaned, f"{variant_name}/{mode}"))

        if all_scored:
            best_text, best_mode = _pick_best_text(all_scored)
            best_score = max(c[0] for c in all_scored)

            logger.info(
                "OCR picked %s: %d chars, score=%d",
                best_mode,
                len(best_text),
                best_score,
            )
            return best_text

        logger.info("OCR: no text recognized")
        return ""
    except ImportError:
        logger.warning("ocrmac not installed — pip install ocrmac")
    except Exception:
        logger.exception("OCR failed")

    return ""
