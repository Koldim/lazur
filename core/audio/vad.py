"""Speech segmentation via energy-based VAD (reliable, low latency)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np

from core.config import settings

from core.config import settings

logger = logging.getLogger(__name__)

VAD_SAMPLE_RATE = 16000


@dataclass
class SpeechSegment:
    speaker: str
    audio: np.ndarray
    duration_ms: float


class SpeakerVAD:
    """Accumulates speech when energy exceeds threshold, emits on silence or max duration."""

    def __init__(self, speaker: str, threshold: float | None = None):
        self.speaker = speaker
        if threshold is None:
            threshold = (
                settings.them_vad_threshold
                if speaker == "them"
                else settings.you_vad_threshold
            )
        self._threshold = threshold
        self._silence_windows = max(1, int(settings.vad_silence_ms / 32))
        self._min_samples = int(VAD_SAMPLE_RATE * settings.min_speech_ms / 1000)
        self._max_samples = int(VAD_SAMPLE_RATE * settings.max_speech_ms / 1000)
        self._buffer: list[np.ndarray] = []
        self._speech_samples = 0
        self._silent_count = 0
        self._in_speech = False

    def reset(self) -> None:
        self._buffer.clear()
        self._speech_samples = 0
        self._silent_count = 0
        self._in_speech = False

    def _emit_buffer(self) -> SpeechSegment | None:
        if self._speech_samples < self._min_samples:
            self._buffer.clear()
            self._speech_samples = 0
            return None

        audio = np.concatenate(self._buffer)
        self._buffer.clear()
        self._speech_samples = 0
        duration_ms = len(audio) / VAD_SAMPLE_RATE * 1000
        return SpeechSegment(self.speaker, audio, duration_ms)

    def flush(self) -> SpeechSegment | None:
        if not self._in_speech:
            return None
        self._in_speech = False
        self._silent_count = 0
        seg = self._emit_buffer()
        if seg:
            logger.debug("[%s] flushed segment %.0fms", self.speaker, seg.duration_ms)
        return seg

    def process(self, chunk: np.ndarray) -> SpeechSegment | None:
        energy = float(np.abs(chunk).mean())

        if energy >= self._threshold:
            if not self._in_speech:
                self._buffer.clear()
                self._speech_samples = 0
                self._in_speech = True
            self._buffer.append(chunk)
            self._speech_samples += len(chunk)
            self._silent_count = 0

            if self._speech_samples >= self._max_samples:
                self._in_speech = False
                seg = self._emit_buffer()
                if seg:
                    logger.debug("[%s] max-duration segment %.0fms", self.speaker, seg.duration_ms)
                return seg
            return None

        if not self._in_speech:
            return None

        self._silent_count += 1
        if self._silent_count < self._silence_windows:
            self._buffer.append(chunk)
            self._speech_samples += len(chunk)
            return None

        self._in_speech = False
        seg = self._emit_buffer()
        if seg:
            logger.debug("[%s] segment %.0fms", self.speaker, seg.duration_ms)
        return seg


@dataclass
class VADPipeline:
    speakers: dict[str, SpeakerVAD] = field(default_factory=dict)

    def get(self, speaker: str) -> SpeakerVAD:
        if speaker not in self.speakers:
            self.speakers[speaker] = SpeakerVAD(speaker)
        return self.speakers[speaker]

    def process(self, speaker: str, chunk: np.ndarray) -> SpeechSegment | None:
        return self.get(speaker).process(chunk)

    def flush_all(self) -> list[SpeechSegment]:
        segments = []
        for vad in self.speakers.values():
            seg = vad.flush()
            if seg:
                segments.append(seg)
        return segments

    def reset(self) -> None:
        for vad in self.speakers.values():
            vad.reset()
        self.speakers.clear()
