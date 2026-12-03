"""WebSocket event handler."""

from __future__ import annotations

import logging

from fastapi import WebSocket, WebSocketDisconnect

from core import context_store
from core.llm.prompts import describe_prompt_context
from core.session.manager import SessionManager

logger = logging.getLogger(__name__)

session = SessionManager()
_connections = 0
_emitters: list = []


async def broadcast(event: str, data: dict) -> None:
    """Push events to all connected WebSocket clients."""
    for emit in list(_emitters):
        try:
            await emit(event, data)
        except Exception:
            logger.exception("broadcast failed")


async def handle_websocket(ws: WebSocket) -> None:
    global _connections
    _connections += 1

    await ws.accept()

    async def emit(event: str, data: dict) -> None:
        try:
            await ws.send_json({"event": event, "data": data})
        except Exception:
            pass

    _emitters.append(emit)

    await emit("status", {"message": "LAZUR connected"})

    if session.running:
        session._emit = emit
        await emit("status", {
            "message": "session started",
            "mode": session.mode,
            "devices": session.devices,
        })

    try:
        while True:
            msg = await ws.receive_json()
            event = msg.get("event", "")
            data = msg.get("data", {})

            if event == "ping":
                await emit("pong", {})

            elif event == "start_session":
                try:
                    await session.start(emit)
                except Exception as e:
                    logger.exception("start_session failed")
                    await emit("status", {"message": f"Ошибка: {e}"})

            elif event == "stop_session":
                await session.stop()

            elif event == "clear_session":
                session.clear_context()
                await emit("session_cleared", {})

            elif event == "new_round":
                session.new_round()
                await emit("round_started", {})

            elif event == "generate":
                instruction = data.get("instruction")
                force = bool(data.get("force", True))
                await session.generate(instruction, force=force)

            elif event == "capture_screen":
                image_path = data.get("image_path")
                logger.info("capture_screen ws: path=%s", image_path)
                try:
                    image_b64 = data.get("image_b64")
                    await session.capture_screen(
                        image_path=image_path,
                        image_b64=image_b64,
                        emit=emit,
                    )
                except Exception as e:
                    logger.exception("capture_screen failed")
                    await emit("status", {"message": f"Ошибка экрана: {e}"})

            elif event == "set_mode":
                session.set_mode(data.get("mode", "call"))
                await emit("status", {"message": f"mode set to {session.mode}", "mode": session.mode})

            elif event == "get_transcript":
                await emit("transcript_full", {
                    "text": session.transcript.format(),
                    "entries": len(session.transcript.entries),
                })

            elif event == "context_list":
                try:
                    await emit("context_list", {
                        "documents": context_store.list_documents(),
                        "prompt_stats": describe_prompt_context(session.mode),
                    })
                except Exception as e:
                    logger.exception("context_list failed")
                    await emit("context_error", {"message": str(e)})

            elif event == "context_get":
                try:
                    doc_id = data.get("id", "")
                    content = context_store.read_document(doc_id)
                    await emit("context_content", {"id": doc_id, "content": content})
                except Exception as e:
                    logger.exception("context_get failed")
                    await emit("context_error", {"message": str(e), "id": data.get("id")})

            elif event == "context_save":
                try:
                    doc_id = data.get("id", "")
                    content = data.get("content", "")
                    if not isinstance(content, str):
                        raise ValueError("content must be string")
                    context_store.write_document(doc_id, content)
                    await emit("context_saved", {"id": doc_id})
                except Exception as e:
                    logger.exception("context_save failed")
                    await emit("context_error", {"message": str(e), "id": data.get("id")})

            elif event == "context_create_case":
                try:
                    slug = data.get("name", "novyj-kejs")
                    doc = context_store.create_case(str(slug))
                    await emit("context_case_created", doc)
                    await emit("context_list", {
                        "documents": context_store.list_documents(),
                        "prompt_stats": describe_prompt_context(session.mode),
                    })
                except Exception as e:
                    logger.exception("context_create_case failed")
                    await emit("context_error", {"message": str(e)})

            elif event == "context_delete_case":
                try:
                    doc_id = data.get("id", "")
                    context_store.delete_case(doc_id)
                    await emit("context_case_deleted", {"id": doc_id})
                except Exception as e:
                    logger.exception("context_delete_case failed")
                    await emit("context_error", {"message": str(e), "id": data.get("id")})

            else:
                await emit("status", {"message": f"unknown event: {event}"})

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected")
    except Exception:
        logger.exception("WebSocket error")
    finally:
        try:
            _emitters.remove(emit)
        except ValueError:
            pass
        _connections -= 1
        if _connections <= 0:
            _connections = 0
            await session.stop()
