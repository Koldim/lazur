"""Optional vision LLM for screenshots (Ollama multimodal)."""

from __future__ import annotations

import base64
import logging

import httpx

from core.config import settings

logger = logging.getLogger(__name__)

VISION_PROMPT = (
    "Это скриншот с созвона или демонстрации экрана. "
    "Извлеки весь видимый текст и код максимально точно, символ в символ. "
    "Сохраняй =>, скобки, кавычки и отступы. Не исправляй и не интерпретируй код. "
    "Если есть задача по программированию — сформулируй её чётко. "
    "Ответ: только извлечённый код/текст; пояснения не нужны."
)


async def describe_screenshot(png_bytes: bytes) -> str:
    if not settings.vision_model or not png_bytes:
        return ""

    b64 = base64.b64encode(png_bytes).decode("ascii")

    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            resp = await client.post(
                f"{settings.ollama_url.rstrip('/')}/api/chat",
                json={
                    "model": settings.vision_model,
                    "messages": [
                        {
                            "role": "user",
                            "content": VISION_PROMPT,
                            "images": [b64],
                        }
                    ],
                    "stream": False,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            return data.get("message", {}).get("content", "").strip()
    except Exception:
        logger.exception("Vision model %s failed", settings.vision_model)
        return ""


async def vision_available() -> bool:
    if not settings.vision_model:
        return False
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{settings.ollama_url.rstrip('/')}/api/tags")
            if not resp.is_success:
                return False
            models = [m.get("name", "") for m in resp.json().get("models", [])]
            prefix = settings.vision_model.split(":")[0]
            return any(prefix in m for m in models)
    except Exception:
        return False
