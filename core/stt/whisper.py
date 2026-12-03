"""mlx-whisper speech-to-text."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from functools import partial

import numpy as np
import mlx_whisper

from core.config import settings

logger = logging.getLogger(__name__)

_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="stt")


def _transcribe_sync(audio: np.ndarray, repo: str, language: str | None) -> str:
    kwargs: dict = {
        "path_or_hf_repo": repo,
        "verbose": False,
        "temperature": 0.0,
        "condition_on_previous_text": False,
        "no_speech_threshold": 0.55,
        "logprob_threshold": -1.0,
    }
    if language:
        kwargs["language"] = language

    result = mlx_whisper.transcribe(audio, **kwargs)
    return result.get("text", "").strip()


class WhisperSTT:
    def __init__(self):
        self._repo = settings.whisper_repo
        logger.info("STT engine: %s (%s)", settings.stt_engine, self._repo)

    def transcribe(self, audio: np.ndarray, language: str | None = None) -> str:
        lang = None if settings.stt_language == "auto" else settings.stt_language
        if language:
            lang = language

        future = _pool.submit(
            partial(_transcribe_sync, audio.copy(), self._repo, lang)
        )
        try:
            text = future.result(timeout=120)
            logger.info("STT [%d samples]: %s", len(audio), text[:80] if text else "(empty)")
            return text
        except Exception as e:
            logger.error("STT failed: %s", e)
            return ""
