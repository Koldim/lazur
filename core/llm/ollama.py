"""Ollama LLM client with streaming."""

from __future__ import annotations

import json
import logging
from typing import AsyncIterator

import httpx

from core.config import settings
from core.llm.context import TranscriptBuffer
from core.llm.prompts import (
    build_system_prompt,
    get_generate_instruction,
    get_temperature,
    is_question,
)
from core.llm.response_mode import (
    needs_extended_output,
    resolve_response_mode,
    response_format_suffix,
    response_mode_instruction,
)
from core.llm.screen_context import (
    active_screen_instruction,
    code_generation_instruction,
    resolve_active_screen,
    resolve_generation_focus,
    resolve_screen_question_context,
    screen_answer_instruction,
    screen_task_instruction,
)

logger = logging.getLogger(__name__)

_CONTINUE_PROMPT = (
    "Продолжи ответ с места обрыва. Закрой незавершённые ``` блоки кода и допиши пояснение. "
    "Не повторяй уже написанное."
)


class OllamaClient:
    def __init__(self):
        self.base_url = settings.ollama_url.rstrip("/")
        self.last_done_reason: str | None = None
        self.last_num_predict: int = settings.num_predict

    def _chat_payload(
        self,
        messages: list[dict],
        mode: str | None = None,
        *,
        num_predict: int | None = None,
    ) -> dict:
        predict = num_predict if num_predict is not None else settings.num_predict
        self.last_num_predict = predict
        return {
            "model": settings.llm_model,
            "messages": messages,
            "stream": True,
            "keep_alive": settings.keep_alive,
            "options": {
                "temperature": get_temperature(mode),
                "num_ctx": settings.num_ctx,
                "num_predict": predict,
            },
            "think": settings.think,
        }

    def _num_predict_for_mode(self, response_mode: str) -> int:
        if needs_extended_output(response_mode):
            return settings.num_predict_code
        return settings.num_predict

    async def _stream_chat(
        self,
        messages: list[dict],
        profile_mode: str | None,
        *,
        num_predict: int,
    ) -> AsyncIterator[str]:
        timeout = 300.0 if num_predict > settings.num_predict else 120.0
        self.last_done_reason = None

        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/api/chat",
                json=self._chat_payload(messages, profile_mode, num_predict=num_predict),
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    piece = data.get("message", {}).get("content", "")
                    if piece:
                        yield piece
                    if data.get("done"):
                        self.last_done_reason = data.get("done_reason")
                        break

    async def generate(
        self,
        transcript: TranscriptBuffer,
        mode: str | None = None,
        user_instruction: str | None = None,
    ) -> AsyncIterator[str]:
        profile_mode = mode
        system = build_system_prompt(profile_mode)
        logger.info(
            "LLM system prompt: %d chars (mode=%s)",
            len(system),
            profile_mode,
        )
        messages: list[dict] = [{"role": "system", "content": system}]

        screen_ctx = resolve_screen_question_context(transcript)
        active_screen = resolve_active_screen(transcript)
        focus = resolve_generation_focus(transcript)
        latest = screen_ctx.question if screen_ctx else focus

        formatted = transcript.format_for_llm(active_screen=active_screen)
        if not formatted:
            return

        user_msg = ""
        if latest:
            from core.llm.focus import is_follow_up

            if is_follow_up(latest.text):
                user_msg += (
                    "Это уточнение (follow-up) к предыдущему обсуждению — "
                    "ответь именно на него, с учётом контекста выше.\n\n"
                )
            user_msg += (
                f"Ответь именно на этот последний вопрос ({latest.label}): "
                f"«{latest.text.strip()}»\n\n"
            )
        user_msg += f"Транскрипт:\n{formatted}\n\n"

        screen_instr = screen_answer_instruction(transcript)
        task_instr = screen_task_instruction(transcript)
        code_instr = code_generation_instruction(transcript)
        screen_hint = active_screen_instruction(active_screen) if active_screen else None
        if not user_instruction:
            user_instruction = task_instr or screen_instr or code_instr or screen_hint

        response_mode = resolve_response_mode(transcript, user_instruction)
        from core.screen.format import looks_like_code

        has_screen_code = active_screen is not None and (
            active_screen.content_kind == "code" or looks_like_code(active_screen.text)
        )

        if user_instruction:
            user_msg += user_instruction
        else:
            mode_hint = response_mode_instruction(
                response_mode,
                has_screen_code=has_screen_code,
            )
            user_msg += mode_hint or get_generate_instruction(profile_mode)

        user_msg += response_format_suffix(response_mode)

        messages.append({"role": "user", "content": user_msg})

        num_predict = self._num_predict_for_mode(response_mode)
        logger.info(
            "LLM generate: response_mode=%s num_predict=%d",
            response_mode,
            num_predict,
        )

        collected: list[str] = []
        async for token in self._stream_chat(messages, profile_mode, num_predict=num_predict):
            collected.append(token)
            yield token

        if (
            self.last_done_reason == "length"
            and needs_extended_output(response_mode)
            and collected
        ):
            logger.warning("LLM hit num_predict=%d — continuing once", num_predict)
            messages.append({"role": "assistant", "content": "".join(collected)})
            messages.append({"role": "user", "content": _CONTINUE_PROMPT})
            cont_predict = min(settings.num_predict_code, 4096)
            async for token in self._stream_chat(
                messages, profile_mode, num_predict=cont_predict
            ):
                yield token

    async def health(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(f"{self.base_url}/api/tags")
                return r.status_code == 200
        except Exception:
            return False
