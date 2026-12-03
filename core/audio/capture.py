"""Audio device discovery and capture."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Callable

import numpy as np
import sounddevice as sd

from core.config import settings

logger = logging.getLogger(__name__)

VAD_SAMPLE_RATE = 16000

SYSTEM_HINTS = ("blackhole 2ch", "blackhole", "loopback")
MIC_HINTS = (
    "macbook pro microphone",
    "built-in microphone",
    "external microphone",
    "микрофон macbook",
    "микрофон",
)


@dataclass
class AudioDevice:
    index: int
    name: str
    channels: int


def list_input_devices() -> list[AudioDevice]:
    devices = []
    for i, dev in enumerate(sd.query_devices()):
        if dev["max_input_channels"] > 0:
            devices.append(
                AudioDevice(
                    index=i,
                    name=dev["name"],
                    channels=dev["max_input_channels"],
                )
            )
    return devices


def find_device(hints: tuple[str, ...], override: str | None = None) -> AudioDevice | None:
    devices = list_input_devices()
    if override:
        for d in devices:
            if override.lower() in d.name.lower():
                return d
        logger.warning("Device override '%s' not found", override)
        return None

    for hint in hints:
        for d in devices:
            name = d.name.lower()
            if hint in name:
                if hint == "микрофон" and "iphone" in name:
                    continue
                return d
    return None


def stereo_to_mono(indata: np.ndarray) -> np.ndarray:
    """Pick the louder channel — Zoom/Meet often send mono on one side only."""
    if indata.shape[1] == 1:
        return indata[:, 0].copy()
    peaks = np.abs(indata).max(axis=0)
    ch = int(np.argmax(peaks))
    if peaks[ch] > 1e-7:
        return indata[:, ch].astype(np.float32)
    return np.sqrt((indata.astype(np.float64) ** 2).mean(axis=1)).astype(np.float32)


def resample(audio: np.ndarray, from_rate: int, to_rate: int) -> np.ndarray:
    if from_rate == to_rate:
        return audio.astype(np.float32)
    duration = len(audio) / from_rate
    target_len = max(1, int(duration * to_rate))
    indices = np.linspace(0, len(audio) - 1, target_len)
    return np.interp(indices, np.arange(len(audio)), audio).astype(np.float32)


class AudioCapture:
    """Captures audio from a single input device in a background thread."""

    def __init__(
        self,
        device: AudioDevice,
        speaker: str,
        on_chunk: Callable[[str, np.ndarray], None],
        sample_rate: int = settings.sample_rate,
        block_ms: int = 34,
        *,
        gain: float = 1.0,
    ):
        self.device = device
        self.speaker = speaker
        self.on_chunk = on_chunk
        self.sample_rate = sample_rate
        self.block_size = int(sample_rate * block_ms / 1000)
        self.channels = min(2, device.channels) if device.channels > 1 else 1
        self.gain = gain
        self._stream: sd.InputStream | None = None
        self._thread: threading.Thread | None = None
        self._running = False

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._stream = sd.InputStream(
            device=self.device.index,
            channels=self.channels,
            samplerate=self.sample_rate,
            blocksize=self.block_size,
            callback=self._callback,
            dtype="float32",
        )
        self._stream.start()
        logger.info(
            "Capturing [%s] from %s (idx=%d, ch=%d, gain=%.1f)",
            self.speaker,
            self.device.name,
            self.device.index,
            self.channels,
            self.gain,
        )

    def stop(self) -> None:
        self._running = False
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def _callback(self, indata, frames, time_info, status) -> None:
        if status:
            logger.warning("[%s] audio status: %s", self.speaker, status)
        if not self._running:
            return
        chunk = stereo_to_mono(indata)
        if self.gain != 1.0:
            chunk = np.clip(chunk * self.gain, -1.0, 1.0)
        resampled = resample(chunk, self.sample_rate, VAD_SAMPLE_RATE)
        self.on_chunk(self.speaker, resampled)


class DualAudioCapture:
    """Captures system audio (BlackHole) and microphone in parallel."""

    def __init__(self, on_chunk: Callable[[str, np.ndarray], None]):
        self.on_chunk = on_chunk
        self.captures: list[AudioCapture] = []
        self.devices: dict[str, AudioDevice | None] = {}

    def setup(self) -> dict[str, str]:
        use_tap = settings.system_source == "tap"
        system = None if use_tap else find_device(SYSTEM_HINTS, settings.system_device)
        mic = find_device(MIC_HINTS, settings.mic_device)

        self.devices = {"them": system, "you": mic}
        status = {}

        if use_tap:
            status["them"] = "core-audio-tap"
            logger.info("System audio: Core Audio tap (LAZUR.app)")
        elif system:
            self.captures.append(
                AudioCapture(
                    system,
                    "them",
                    self.on_chunk,
                    gain=settings.system_gain,
                )
            )
            status["them"] = system.name
        else:
            status["them"] = "not found"
            logger.warning("BlackHole not found — system audio capture disabled")

        if mic:
            self.captures.append(AudioCapture(mic, "you", self.on_chunk))
            status["you"] = mic.name
        else:
            status["you"] = "not found"
            logger.warning("Microphone not found")

        return status

    def start(self) -> None:
        for cap in self.captures:
            cap.start()

    def stop(self) -> None:
        for cap in self.captures:
            cap.stop()
        self.captures.clear()
