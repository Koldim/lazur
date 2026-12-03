"""FastAPI application."""

from __future__ import annotations

import asyncio
import base64
import logging

import numpy as np
from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware

from pydantic import BaseModel

from core import __version__
from core.audio.capture import list_input_devices, resample
from core.audio.vad import VAD_SAMPLE_RATE
from core.config import settings
from core.llm.ollama import OllamaClient
from core.ws.handler import broadcast, handle_websocket, session

app = FastAPI(title="LAZUR", version=__version__)
logger = logging.getLogger(__name__)


class CaptureRequest(BaseModel):
    image_path: str


class AudioChunkRequest(BaseModel):
    speaker: str = "them"
    sample_rate: int = 48000
    samples_b64: str

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/ping")
async def ping():
    return {"ok": True}


@app.get("/health")
async def health():
    ollama_ok = False
    try:
        ollama_ok = await asyncio.wait_for(OllamaClient().health(), timeout=2.0)
    except Exception:
        pass
    tap_stats = session.tap_audio_stats()
    return {
        "status": "ok",
        "version": __version__,
        "model": settings.llm_model,
        "mode": settings.mode,
        "ollama": ollama_ok,
        "session_active": session.running,
        "system_source": settings.system_source,
        "tap_audio": tap_stats,
    }


@app.get("/devices")
async def devices():
    devs = list_input_devices()
    return {
        "inputs": [{"index": d.index, "name": d.name, "channels": d.channels} for d in devs],
        "configured": {
            "system": settings.system_device,
            "mic": settings.mic_device,
        },
    }


@app.post("/audio/chunk")
async def audio_chunk(req: AudioChunkRequest):
    if not session.running:
        return {"ok": False, "reason": "session_inactive"}
    if req.speaker != "them":
        return {"ok": False, "reason": "unsupported_speaker"}

    try:
        raw = base64.b64decode(req.samples_b64, validate=True)
        audio = np.frombuffer(raw, dtype=np.float32)
    except Exception:
        logger.warning("invalid audio chunk")
        return {"ok": False, "reason": "invalid_payload"}

    if audio.size == 0:
        return {"ok": True, "frames": 0}

    if req.sample_rate != VAD_SAMPLE_RATE:
        audio = resample(audio, req.sample_rate, VAD_SAMPLE_RATE)

    session.inject_audio_chunk(req.speaker, audio)
    return {"ok": True, "frames": int(audio.size)}


@app.post("/capture")
async def capture_image(req: CaptureRequest):
    logger = logging.getLogger(__name__)
    logger.info("capture http: path=%s", req.image_path)

    async def emit(event: str, data: dict) -> None:
        await broadcast(event, data)

    await session.capture_screen(image_path=req.image_path, emit=emit)
    return {"ok": True}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await handle_websocket(ws)
