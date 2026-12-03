"""Application configuration loaded from config.yaml and .env."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent

ALLOWED_MODES = frozenset({"call"})


def normalize_mode(mode: str | None) -> str:
    value = (mode or "call").strip().lower()
    if value not in ALLOWED_MODES:
        return "call"
    return value


WHISPER_REPOS = {
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
    "large-v3": "mlx-community/whisper-large-v3-mlx",
    "medium": "mlx-community/whisper-medium-mlx",
    "small": "mlx-community/whisper-small-mlx",
}


@dataclass
class Settings:
    llm_model: str = "batiai/qwen3.6-35b:iq4"
    ollama_url: str = "http://localhost:11434"
    num_ctx: int = 65536
    num_predict: int = 2048
    num_predict_code: int = 8192
    temperature: float = 0.3
    think: bool = False
    keep_alive: int = -1

    stt_engine: str = "mlx-whisper"
    stt_model: str = "large-v3-turbo"
    stt_language: str = "auto"

    sample_rate: int = 48000
    vad_silence_ms: int = 500
    min_speech_ms: int = 300
    max_speech_ms: int = 6000
    system_device: str | None = None
    mic_device: str | None = None
    system_gain: float = 2.5
    them_vad_threshold: float = 0.002
    you_vad_threshold: float = 0.005
    system_source: str = "tap"  # tap | blackhole

    auto_generate: bool = True
    auto_delay_ms: int = 1500
    auto_monologue_delay_ms: int = 3500
    auto_them_monologue_delay_ms: int = 5000
    auto_screen_delay_ms: int = 2000
    question_detection: bool = True
    auto_screen_capture: bool = False

    server_host: str = "127.0.0.1"
    server_port: int = 8765

    vision_model: str | None = None

    mode: str = "call"
    profiles_dir: Path = field(default_factory=lambda: ROOT / "profiles")
    context_dir: Path = field(default_factory=lambda: ROOT / "context")

    @property
    def whisper_repo(self) -> str:
        return WHISPER_REPOS.get(self.stt_model, f"mlx-community/whisper-{self.stt_model}")


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")

    s = Settings()
    s.llm_model = os.getenv("LAZUR_LLM_MODEL", s.llm_model)
    s.ollama_url = os.getenv("LAZUR_OLLAMA_URL", s.ollama_url)
    s.server_host = os.getenv("LAZUR_SERVER_HOST", s.server_host)
    s.server_port = int(os.getenv("LAZUR_SERVER_PORT", str(s.server_port)))
    s.mode = normalize_mode(os.getenv("LAZUR_MODE", s.mode))

    config_path = ROOT / "config.yaml"
    if config_path.exists():
        with open(config_path) as f:
            cfg = yaml.safe_load(f) or {}

        if llm := cfg.get("llm"):
            s.llm_model = llm.get("model", s.llm_model)
            s.ollama_url = llm.get("base_url", s.ollama_url)
            s.num_ctx = llm.get("num_ctx", s.num_ctx)
            s.num_predict = llm.get("num_predict", s.num_predict)
            s.num_predict_code = llm.get("num_predict_code", s.num_predict_code)
            s.temperature = llm.get("temperature", s.temperature)
            s.think = llm.get("think", s.think)
            s.keep_alive = llm.get("keep_alive", s.keep_alive)

        if stt := cfg.get("stt"):
            s.stt_engine = stt.get("engine", s.stt_engine)
            s.stt_model = stt.get("model", s.stt_model)
            s.stt_language = stt.get("language", s.stt_language)

        if audio := cfg.get("audio"):
            s.sample_rate = audio.get("sample_rate", s.sample_rate)
            s.vad_silence_ms = audio.get("vad_silence_ms", s.vad_silence_ms)
            s.min_speech_ms = audio.get("min_speech_ms", s.min_speech_ms)
            s.max_speech_ms = audio.get("max_speech_ms", s.max_speech_ms)
            s.system_device = audio.get("system_device")
            s.mic_device = audio.get("mic_device")
            s.system_gain = float(audio.get("system_gain", s.system_gain))
            s.them_vad_threshold = float(audio.get("them_vad_threshold", s.them_vad_threshold))
            s.you_vad_threshold = float(audio.get("you_vad_threshold", s.you_vad_threshold))
            raw_source = str(audio.get("system_source", s.system_source)).lower()
            if raw_source in ("tap", "blackhole"):
                s.system_source = raw_source

        if triggers := cfg.get("triggers"):
            s.auto_generate = triggers.get("auto_generate", s.auto_generate)
            s.auto_delay_ms = triggers.get("auto_delay_ms", s.auto_delay_ms)
            s.auto_monologue_delay_ms = triggers.get(
                "auto_monologue_delay_ms", s.auto_monologue_delay_ms
            )
            s.auto_them_monologue_delay_ms = triggers.get(
                "auto_them_monologue_delay_ms", s.auto_them_monologue_delay_ms
            )
            s.auto_screen_delay_ms = triggers.get("auto_screen_delay_ms", s.auto_screen_delay_ms)
            s.question_detection = triggers.get("question_detection", s.question_detection)
            s.auto_screen_capture = triggers.get("auto_screen_capture", s.auto_screen_capture)

        if server := cfg.get("server"):
            s.server_host = server.get("host", s.server_host)
            s.server_port = server.get("port", s.server_port)

        if vision := cfg.get("vision"):
            s.vision_model = vision.get("model")

    s.vision_model = os.getenv("LAZUR_VISION_MODEL", s.vision_model)

    return s


settings = load_settings()
