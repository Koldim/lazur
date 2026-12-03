"""Session lifecycle: audio pipeline + STT + LLM orchestration."""

from __future__ import annotations

import asyncio
import logging
import queue
import time
from typing import Awaitable, Callable

import numpy as np

from core.audio.capture import DualAudioCapture
from core.audio.vad import VADPipeline, SpeechSegment
from core.config import normalize_mode, settings
from core.llm.context import TranscriptBuffer, TranscriptEntry
from core.llm.ollama import OllamaClient
from core.llm.triggers import (
    auto_generate_delay_sec,
    is_live_coding_task,
    is_meta_speech,
    is_prep_instruction,
    is_ready_to_answer,
    prep_duration_sec,
    should_trigger_auto_generate,
)
from core.llm.prompts import is_question, profile_auto_generate, profile_question_detection
from core.llm.speech_cleanup import fix_speech_code_artifacts
from core.session.response_history import ResponseHistory
from core.llm.screen_context import (
    code_generation_instruction,
    missing_screen_for_question,
    needs_screen_capture,
    screen_answer_instruction,
    screen_task_instruction,
)
from core.screen.ocr_cleanup import ocr_text_looks_truncated
from core.screen import load_capture_image, process_screen_capture
from core.screen.format import prepare_screen_content
from core.stt.filters import is_hallucination, is_low_energy, normalize_text
from core.stt.whisper import WhisperSTT

logger = logging.getLogger(__name__)

EmitFn = Callable[[str, dict], Awaitable[None]]


class SessionManager:
    def __init__(self):
        self.running = False
        self.mode = settings.mode
        self.transcript = TranscriptBuffer()
        self.stt = WhisperSTT()
        self.llm = OllamaClient()
        self.vad = VADPipeline()
        self.capture = DualAudioCapture(on_chunk=self._on_audio_chunk)
        self._emit: EmitFn | None = None
        self._chunk_queue: queue.Queue[tuple[str, np.ndarray]] = queue.Queue(maxsize=500)
        self._segment_queue: asyncio.Queue[SpeechSegment] = asyncio.Queue()
        self._audio_task: asyncio.Task | None = None
        self._stt_task: asyncio.Task | None = None
        self._generating = False
        self._auto_task: asyncio.Task | None = None
        self._peak: dict[str, float] = {"you": 0.0, "them": 0.0}
        self._levels: dict[str, float] = {"you": 0.0, "them": 0.0}
        self._mic_warned = False
        self._them_warned = False
        self.devices: dict[str, str] = {}
        self._awaiting_screen_until: float = 0.0
        self._pending_instruction: str | None = None
        self._pending_regenerate = False
        self._response_history = ResponseHistory()
        self._last_generate_forced = False
        self._tap_chunks = 0
        self._tap_frames = 0
        self._tap_last_at = 0.0
        self._prep_until: float = 0.0
        self._last_screen_truncated: bool = False
        self._pending_after_screen: bool = False

    async def start(self, emit: EmitFn) -> dict:
        if self.running:
            self._emit = emit
            await self._emit_session_started(emit)
            return {"status": "already_running", "devices": self.devices}

        try:
            return await self._start_inner(emit)
        except Exception as e:
            logger.exception("Session start failed")
            self.running = False
            await emit("status", {"message": f"Ошибка аудио: {e}"})
            return {"status": "error", "detail": str(e)}

    async def _emit_session_started(self, emit: EmitFn) -> None:
        await emit("status", {
            "message": "session started",
            "mode": self.mode,
            "devices": self.devices,
            "model": settings.llm_model,
            "hint": self._audio_routing_hint(),
        })

    def _audio_routing_hint(self) -> str | None:
        them = self.devices.get("them", "")
        you = self.devices.get("you", "")
        parts: list[str] = []

        if you and you != "not found":
            parts.append(f"Я ← {you}")
        if them == "core-audio-tap":
            parts.append("Собеседник ← системный звук (Core Audio Tap)")
            parts.append("Вывод остаётся на AirPods/динамиках — BlackHole не нужен")
        elif them == "not found":
            parts.append("Собеседник: BlackHole не найден — brew install --cask blackhole-2ch")
        elif "blackhole" in str(them).lower():
            parts.append(f"Собеседник ← {them}")
            parts.append(
                "Звук звонка в BlackHole: Системные настройки → Звук → Вывод → BlackHole 2ch"
            )
        return " · ".join(parts) if parts else None

    def tap_audio_stats(self) -> dict:
        return {
            "chunks": self._tap_chunks,
            "frames": self._tap_frames,
            "last_at": self._tap_last_at,
        }

    def inject_audio_chunk(self, speaker: str, chunk: np.ndarray) -> None:
        """External system audio (Core Audio tap from LAZUR.app)."""
        if not self.running or speaker != "them":
            return
        self._tap_chunks += 1
        self._tap_frames += int(chunk.size)
        self._tap_last_at = time.time()
        if settings.system_gain != 1.0:
            chunk = np.clip(chunk * settings.system_gain, -1.0, 1.0)
        self._on_audio_chunk(speaker, chunk.astype(np.float32, copy=False))

    async def _start_inner(self, emit: EmitFn) -> dict:
        self._emit = emit
        self.running = True
        self._mic_warned = False
        self._them_warned = False
        self._tap_chunks = 0
        self._tap_frames = 0
        self._tap_last_at = 0.0
        self._prep_until = 0.0
        self._last_screen_truncated = False
        self._peak = {"you": 0.0, "them": 0.0}
        self._levels = {"you": 0.0, "them": 0.0}
        self._awaiting_screen_until = 0.0
        self._pending_instruction = None
        self._pending_regenerate = False
        self.vad.reset()
        while not self._chunk_queue.empty():
            try:
                self._chunk_queue.get_nowait()
            except queue.Empty:
                break
        while not self._segment_queue.empty():
            try:
                self._segment_queue.get_nowait()
            except asyncio.QueueEmpty:
                break

        self.devices = self.capture.setup()
        self.capture.start()

        self._audio_task = asyncio.create_task(self._audio_loop())
        self._stt_task = asyncio.create_task(self._stt_loop())

        ollama_ok = False
        try:
            ollama_ok = await asyncio.wait_for(self.llm.health(), timeout=3.0)
        except Exception:
            pass

        await emit("status", {
            "message": "session started",
            "mode": self.mode,
            "devices": self.devices,
            "ollama": ollama_ok,
            "model": settings.llm_model,
            "hint": self._audio_routing_hint(),
        })
        logger.info("Session started: mode=%s devices=%s", self.mode, self.devices)
        return {"status": "started", "devices": self.devices}

    def clear_context(self) -> None:
        """Wipe transcript and answer history (explicit user action only)."""
        self._response_history.clear()
        self.transcript.clear()
        self._awaiting_screen_until = 0.0
        self._pending_instruction = None
        self._pending_regenerate = False
        self._prep_until = 0.0
        self._last_screen_truncated = False

    def new_round(self) -> None:
        """Clear transcript and LLM focus state; keep answer carousel history."""
        self.transcript.clear()
        self._awaiting_screen_until = 0.0
        self._pending_instruction = None
        self._pending_regenerate = False
        self._prep_until = 0.0
        self._last_screen_truncated = False

    async def stop(self) -> None:
        if not self.running:
            return
        self.running = False

        for seg in self.vad.flush_all():
            try:
                self._segment_queue.put_nowait(seg)
            except asyncio.QueueFull:
                pass

        self.capture.stop()

        if self._audio_task and not self._audio_task.done():
            self._audio_task.cancel()
            try:
                await self._audio_task
            except asyncio.CancelledError:
                pass

        if self._stt_task and not self._stt_task.done():
            self._stt_task.cancel()
            try:
                await self._stt_task
            except asyncio.CancelledError:
                pass

        if self._auto_task and not self._auto_task.done():
            self._auto_task.cancel()

        self.vad.reset()

        if self._emit:
            await self._emit("status", {"message": "session stopped"})
        logger.info("Session stopped")

    def set_mode(self, mode: str) -> None:
        self.mode = normalize_mode(mode)

    def _on_audio_chunk(self, speaker: str, chunk: np.ndarray) -> None:
        if not self.running:
            return
        peak = float(np.abs(chunk).max())
        if peak > self._peak.get(speaker, 0):
            self._peak[speaker] = peak
        prev = self._levels.get(speaker, 0.0)
        self._levels[speaker] = max(peak, prev * 0.55)
        try:
            self._chunk_queue.put_nowait((speaker, chunk))
        except queue.Full:
            pass

    async def _enqueue_segment(self, segment: SpeechSegment) -> None:
        await self._segment_queue.put(segment)

    async def _audio_loop(self) -> None:
        started = time.monotonic()
        last_levels_emit = 0.0

        while self.running:
            had_chunk = False
            try:
                speaker, chunk = self._chunk_queue.get_nowait()
                had_chunk = True
            except queue.Empty:
                speaker, chunk = None, None

            if had_chunk and speaker is not None and chunk is not None:
                try:
                    segment = self.vad.process(speaker, chunk)
                except Exception:
                    logger.exception("VAD failed for %s", speaker)
                    segment = None

                if segment is not None:
                    await self._enqueue_segment(segment)

            now = time.monotonic()
            if self._emit and now - last_levels_emit >= 0.08:
                await self._emit("audio_levels", {
                    "you": round(min(1.0, self._levels.get("you", 0.0) * 10), 3),
                    "them": round(min(1.0, self._levels.get("them", 0.0) * 10), 3),
                })
                for key in self._levels:
                    self._levels[key] *= 0.8
                last_levels_emit = now

            elapsed = now - started
            if (
                not self._mic_warned
                and elapsed > 4.0
                and self._peak.get("you", 0) < 0.001
                and self._emit
            ):
                self._mic_warned = True
                await self._emit("status", {
                    "message": "Микрофон не слышит — проверь разрешения в Системных настройках → LAZUR",
                })

            if (
                not self._them_warned
                and elapsed > 8.0
                and settings.system_source == "tap"
                and self.devices.get("them") == "core-audio-tap"
                and self._peak.get("them", 0) < 0.001
                and self._emit
            ):
                self._them_warned = True
                await self._emit("status", {
                    "message": (
                        "Собеседник: тишина — разреши «Запись системного звука» для LAZUR "
                        "и перезапусти приложение. Звонок должен идти через Mac (Zoom/Meet)."
                    ),
                })

            if (
                not self._them_warned
                and elapsed > 4.0
                and settings.system_source == "blackhole"
                and "blackhole" in str(self.devices.get("them", "")).lower()
                and self._peak.get("them", 0) < 0.001
                and self._emit
            ):
                self._them_warned = True
                await self._emit("status", {
                    "message": (
                        "Собеседник: тишина на BlackHole — проверь Вывод macOS → BlackHole 2ch "
                        "(запусти ./scripts/check-audio.sh). "
                        "Голос с телефона у микрофона — это «Я», не «Собеседник»."
                    ),
                })

            if not had_chunk:
                await asyncio.sleep(0.02)

    async def _stt_loop(self) -> None:
        loop = asyncio.get_running_loop()
        while self.running:
            try:
                segment = await asyncio.wait_for(self._segment_queue.get(), timeout=0.5)
            except asyncio.TimeoutError:
                continue
            try:
                await self._process_segment(segment, loop)
            except Exception:
                logger.exception("STT/segment failed")

    async def _process_segment(self, segment: SpeechSegment, loop: asyncio.AbstractEventLoop) -> None:
        if not self._emit:
            return

        if is_low_energy(
            segment,
            min_peak=0.007 if segment.speaker == "them" else 0.012,
        ):
            logger.debug("Skip low-energy segment %.0fms", segment.duration_ms)
            return

        t0 = time.monotonic()
        text = await loop.run_in_executor(
            None,
            lambda: self.stt.transcribe(segment.audio),
        )
        stt_ms = int((time.monotonic() - t0) * 1000)

        if not text or is_hallucination(text, segment, speaker=segment.speaker):
            logger.debug("STT filtered for %s: %r", segment.speaker, text)
            return

        if self._is_duplicate(segment.speaker, text):
            logger.debug("STT dedup for %s: %r", segment.speaker, text)
            return

        text = fix_speech_code_artifacts(text)

        entry = self.transcript.add(segment.speaker, text)
        await self._emit("transcript", {
            "speaker": segment.speaker,
            "label": entry.label,
            "text": text,
            "stt_ms": stt_ms,
        })

        if (
            settings.auto_screen_capture
            and segment.speaker == "them"
            and needs_screen_capture(text)
        ):
            self._awaiting_screen_until = time.time() + 45
            if self._auto_task and not self._auto_task.done():
                self._auto_task.cancel()
            await self._emit("request_capture", {"reason": "code_question"})
            await self._emit("status", {"message": "Выделите код на экране (⎘)"})
            return

        should_auto = self._should_auto_for_mode(segment.speaker)

        if is_prep_instruction(text):
            duration = prep_duration_sec(text)
            if duration > 0:
                self._prep_until = time.time() + duration
            else:
                self._prep_until = time.time() + 3600.0
            if self._auto_task and not self._auto_task.done():
                self._auto_task.cancel()
            if self._emit:
                mins = int(duration / 60) if duration else 0
                hint = f"Подготовка{f' ~{mins} мин' if mins else ''} — ⌘⇧G когда готов"
                await self._emit("status", {"message": hint})
            return

        if is_ready_to_answer(text):
            self._prep_until = 0.0
            if should_auto or profile_auto_generate(self.mode):
                logger.info("Ready phrase — generate for [%s]: %r", segment.speaker, text[:80])
                await self._request_auto_generate(delay=settings.auto_delay_ms / 1000)
            return

        if should_auto:
            if self._in_prep_mode():
                logger.debug("Skip auto-generate — prep mode: %r", text[:80])
                return
            if settings.auto_screen_capture and self._awaiting_screen_until > time.time():
                return
            if should_trigger_auto_generate(
                text,
                segment.speaker,
                mode=self.mode,
                is_question=is_question,
            ):
                logger.info("Auto-generate for [%s]: %r", segment.speaker, text[:100])
                await self._request_auto_generate(speaker=segment.speaker)
            else:
                logger.info(
                    "Skip auto-generate (not a question): [%s] %r",
                    segment.speaker,
                    text[:100],
                )

    def _should_auto_for_mode(self, speaker: str) -> bool:
        if not profile_auto_generate(self.mode):
            return False
        # Only the other party can trigger an answer. The user's own speech
        # must not re-trigger the model (they may be reading the hint aloud).
        return speaker == "them"

    async def _request_auto_generate(
        self,
        *,
        instruction: str | None = None,
        delay: float | None = None,
        speaker: str | None = None,
        after_screen: bool = False,
    ) -> None:
        if instruction is not None:
            self._pending_instruction = instruction
        if self._generating:
            self._pending_regenerate = True
            return
        await self._schedule_auto_generate(
            delay=delay,
            instruction=instruction,
            speaker=speaker,
            after_screen=after_screen,
        )

    def _is_duplicate(self, speaker: str, text: str) -> bool:
        last = self.transcript.last_from(speaker)
        if not last:
            return False
        if normalize_text(last.text) != normalize_text(text):
            return False
        return time.time() - last.timestamp < 20.0

    async def _schedule_auto_generate(
        self,
        delay: float | None = None,
        instruction: str | None = None,
        *,
        speaker: str | None = None,
        after_screen: bool = False,
    ) -> None:
        if self._auto_task and not self._auto_task.done():
            self._auto_task.cancel()
        if instruction is not None:
            self._pending_instruction = instruction
        sp = speaker or (self.transcript.latest_speech().speaker if self.transcript.latest_speech() else "you")
        wait = delay if delay is not None else self._auto_generate_delay(
            speaker=sp,
            after_screen=after_screen,
        )
        logger.info("Auto-generate scheduled in %.1fs (speaker=%s)", wait, sp)
        if self._emit and wait > settings.auto_delay_ms / 1000 + 0.3:
            await self._emit("status", {"message": f"Жду окончания речи… ({wait:.0f}с)"})
        self._auto_task = asyncio.create_task(
            self._delayed_generate(wait, after_screen=after_screen)
        )

    async def _delayed_generate(self, delay: float, *, after_screen: bool = False) -> None:
        self._pending_after_screen = after_screen
        try:
            await asyncio.sleep(delay)
            if self._in_prep_mode() and not after_screen:
                logger.info("Skip generate — prep mode active")
                if self._emit:
                    await self._emit("status", {"message": "Подготовка — ⌘⇧G когда готов"})
                return
            if self._pending_after_screen and self._last_screen_truncated:
                logger.info("Skip generate — screen OCR truncated")
                if self._emit:
                    await self._emit("status", {
                        "message": "Экран обрезан — пересними область, затем ⌘⇧G",
                    })
                return
            instruction = self._pending_instruction
            if instruction is None and not after_screen:
                latest = self.transcript.latest_speech()
                if latest and is_meta_speech(latest.text, is_question=is_question):
                    logger.info("Skip generate — meta speech: %r", latest.text[:60])
                    return
            if settings.auto_screen_capture and missing_screen_for_question(self.transcript):
                self._awaiting_screen_until = time.time() + 45
                await self._emit("request_capture", {"reason": "code_question"})
                await self._emit("status", {"message": "Сначала выдели код на экране (⎘)"})
                return
            self._pending_instruction = None
            await self.generate(instruction=instruction, force=False)
        except asyncio.CancelledError:
            pass

    def _in_prep_mode(self) -> bool:
        return time.time() < self._prep_until

    def _auto_generate_delay(self, *, speaker: str, after_screen: bool = False) -> float:
        return auto_generate_delay_sec(
            self.transcript,
            speaker=speaker,
            is_question=is_question,
            base_ms=settings.auto_delay_ms,
            monologue_ms=settings.auto_monologue_delay_ms,
            them_monologue_ms=settings.auto_them_monologue_delay_ms,
            screen_ms=settings.auto_screen_delay_ms,
            after_screen=after_screen,
        )

    def _should_auto_after_screen(self, prepared) -> bool:
        if ocr_text_looks_truncated(prepared.display_text):
            return False
        if self._in_prep_mode():
            return False
        text = prepared.display_text
        from core.llm.focus import is_architecture_task, is_compact_code_task

        if is_compact_code_task(text):
            return True
        if prepared.content_kind == "code":
            return True
        if is_architecture_task(text):
            return True
        if is_live_coding_task(text):
            return False
        latest = self.transcript.latest_speech()
        if latest and (
            is_prep_instruction(latest.text)
            or is_meta_speech(latest.text, is_question=is_question)
        ):
            return False
        # Short OCR task text on screen (e.g. one-line TypeScript puzzle)
        if len(text.strip()) < 400 and any(
            w in text.lower() for w in ("напиш", "реализ", "найди", "исправ", "тип", "type")
        ):
            return True
        return False

    def _last_them_prompt_entry(self, *, max_age_sec: float = 150.0) -> TranscriptEntry | None:
        """Latest line from the other party that expects an answer (incl. split follow-ups)."""
        now = time.time()
        them_entries: list[TranscriptEntry] = []
        for entry in reversed(self.transcript.entries):
            if entry.speaker != "them":
                continue
            if now - entry.timestamp > max_age_sec:
                break
            text = entry.text.strip()
            if not text or is_meta_speech(text, is_question=is_question):
                continue
            them_entries.append(entry)

        if not them_entries:
            return None

        latest = them_entries[0]
        text = latest.text.strip()
        if should_trigger_auto_generate(
            text,
            "them",
            mode=self.mode,
            is_question=is_question,
        ):
            parts = [text]
            for older in them_entries[1:3]:
                if latest.timestamp - older.timestamp > 10.0:
                    break
                older_text = older.text.strip()
                if len(older_text) < 80:
                    parts.insert(0, older_text)
                else:
                    break
            merged = " ".join(parts).strip()
            if merged != text:
                return TranscriptEntry(
                    speaker="them",
                    text=merged,
                    timestamp=latest.timestamp,
                )
            return latest

        if len(them_entries) >= 2:
            older = them_entries[1]
            if latest.timestamp - older.timestamp <= 10.0:
                merged = f"{older.text.strip()} {text}".strip()
                if should_trigger_auto_generate(
                    merged,
                    "them",
                    mode=self.mode,
                    is_question=is_question,
                ):
                    return TranscriptEntry(
                        speaker="them",
                        text=merged,
                        timestamp=latest.timestamp,
                    )
        return None

    def _resolve_answer_focus(self) -> TranscriptEntry | None:
        from core.llm.screen_context import resolve_generation_focus

        screen_focus = resolve_generation_focus(self.transcript)
        if screen_focus and screen_focus.speaker == "screen":
            return screen_focus

        return screen_focus or self.transcript.current_focus(is_question=is_question)

    def _question_reuse_eligible(self, question: str, *, speaker: str) -> bool:
        if not question.strip() or speaker != "them":
            return False
        if len(question) > 220:
            return False
        low = question.lower()
        junk_markers = ("thank you", "mm-hmm", "you ", " um ", "okay.")
        if any(m in low for m in junk_markers):
            return False
        return True

    def _current_question_text(self) -> str:
        entry = self._resolve_answer_focus()
        return entry.text.strip() if entry else ""

    def _focus_metadata(self) -> dict:
        entry = self._resolve_answer_focus()
        if not entry:
            return {
                "question": "",
                "question_speaker": "",
                "question_label": "",
                "question_timestamp": 0.0,
            }
        return {
            "question": entry.text.strip(),
            "question_speaker": entry.speaker,
            "question_label": entry.label,
            "question_timestamp": entry.timestamp,
        }

    async def _emit_response_reuse(
        self,
        idx: int,
        record,
        question: str,
        focus: dict | None = None,
    ) -> None:
        focus = focus or self._focus_metadata()
        await self._emit("response_reuse", {
            "history_index": idx,
            "id": record.id,
            "text": record.text,
            "question": question,
            "matched_question": record.question,
            "elapsed_ms": record.elapsed_ms,
            "question_speaker": focus.get("question_speaker") or record.question_speaker,
            "question_label": focus.get("question_label") or record.question_label,
            "question_timestamp": focus.get("question_timestamp") or record.question_timestamp,
        })
        await self._emit("status", {
            "message": "Вернулись к прошлому вопросу — ответ из истории",
        })

    async def generate(self, instruction: str | None = None, *, force: bool = False) -> None:
        if not self._emit:
            return
        if self._generating:
            self._pending_regenerate = True
            if instruction is not None:
                self._pending_instruction = instruction
            await self._emit("status", {"message": "Генерация уже идёт — ответ обновится после"})
            return
        if not self.transcript.entries:
            await self._emit("status", {"message": "no transcript yet"})
            return

        if instruction is None:
            instruction = (
                screen_answer_instruction(self.transcript)
                or screen_task_instruction(self.transcript)
                or code_generation_instruction(self.transcript)
            )

        question = self._current_question_text()
        focus = self._focus_metadata()
        self._last_generate_forced = force

        if not force and self._question_reuse_eligible(
            question,
            speaker=focus["question_speaker"],
        ):
            hit = self._response_history.find_similar(question, require_them=True)
            if hit is not None:
                idx, record = hit
                last_screen = self.transcript.last_from("screen")
                if last_screen and last_screen.timestamp > record.timestamp + 1:
                    logger.info(
                        "Skip reuse #%d — newer screen capture after answer",
                        idx,
                    )
                    hit = None
                elif last_screen:
                    from core.llm.focus import screen_is_task_anchor
                    from core.llm.revisit import question_similarity

                    if screen_is_task_anchor(last_screen):
                        sim = question_similarity(question, last_screen.text)
                        if sim < 0.35 and question_similarity(record.question, last_screen.text) < 0.35:
                            logger.info(
                                "Skip reuse #%d — screen task changed",
                                idx,
                            )
                            hit = None
            if hit is not None:
                idx, record = hit
                logger.info("Reusing answer #%d for revisit: %r", idx, question[:80])
                await self._emit_response_reuse(idx, record, question)
                return

        if force and question:
            hit = self._response_history.find_similar(question)
            if hit is not None:
                _, prev = hit
                hint = (
                    f"\n\nСобеседник вернулся к ранее обсуждённому вопросу "
                    f"(похож на: «{prev.question}»). Учти весь транскрипт и ответь на актуальную формулировку."
                )
                instruction = (instruction or "") + hint

        if settings.auto_screen_capture and missing_screen_for_question(self.transcript):
            self._awaiting_screen_until = time.time() + 45
            await self._emit("request_capture", {"reason": "code_question"})
            await self._emit("status", {"message": "Сначала выдели код на экране (⎘)"})
            return

        self._generating = True
        await self._emit("response_start", {
            "mode": self.mode,
            "question": question,
            "history_index": len(self._response_history.items),
            "question_speaker": focus["question_speaker"],
            "question_label": focus["question_label"],
            "question_timestamp": focus["question_timestamp"],
        })

        full_response = []
        t0 = time.monotonic()
        try:
            async for token in self.llm.generate(self.transcript, self.mode, instruction):
                full_response.append(token)
                await self._emit("response_token", {"token": token})
        except Exception as e:
            logger.exception("LLM generation failed")
            await self._emit("status", {"message": f"LLM error: {e}"})
        finally:
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            text = "".join(full_response)
            if self.llm.last_done_reason == "length":
                logger.warning(
                    "Response truncated at num_predict=%d (%d chars)",
                    self.llm.last_num_predict,
                    len(text),
                )
            record = self._response_history.add(
                text,
                question,
                elapsed_ms,
                question_speaker=focus["question_speaker"],
                question_label=focus["question_label"],
                question_timestamp=focus["question_timestamp"],
            )
            await self._emit("response_end", {
                "text": text,
                "elapsed_ms": elapsed_ms,
                "history_index": len(self._response_history.items) - 1,
                "id": record.id,
                "question": question,
                "question_speaker": focus["question_speaker"],
                "question_label": focus["question_label"],
                "question_timestamp": focus["question_timestamp"],
                "truncated": self.llm.last_done_reason == "length",
            })
            if self.llm.last_done_reason == "length":
                await self._emit("status", {
                    "message": "Ответ обрезан — ⌘⇧K «Расширить» или повтори Ответ",
                })
            self._generating = False
            if self._pending_regenerate:
                self._pending_regenerate = False
                if profile_auto_generate(self.mode):
                    await self._schedule_auto_generate()

    async def capture_screen(
        self,
        image_path: str | None = None,
        image_b64: str | None = None,
        emit: EmitFn | None = None,
    ) -> None:
        out = emit or self._emit
        if not out:
            logger.warning("capture_screen: no WebSocket emit — image ignored")
            return

        await out("status", {"message": "screen capturing"})

        png = load_capture_image(image_path=image_path, image_b64=image_b64)
        if png is None:
            await out("status", {
                "message": "Экран: снимок не получен — выдели область или проверь разрешение LAZUR",
            })
            return

        text, source = await process_screen_capture(png_bytes=png)

        if source == "cancelled":
            await out("status", {"message": "screen cancelled"})
            return

        if source == "no_image":
            await out("status", {
                "message": "Экран: снимок не получен — нажми ⎘ в LAZUR.app",
            })
            return

        if source == "error":
            await out("status", {
                "message": "Экран: нет доступа — Системные настройки → Конфиденциальность → Запись экрана → LAZUR",
            })
            return

        if not text:
            hint = (
                "Экран без текста — разрешение выдано другой копии LAZUR. "
                "Запусти: ./scripts/fix-screen-permission.sh — удали все старые LAZUR "
                "в Настройках → Запись экрана, открой только /Applications/LAZUR.app (⌘Q и снова)."
                if len(png) > 80_000
                else "Экран пустой — выдели область с текстом или кодом"
            )
            await out("status", {"message": hint})
            return

        if self._is_duplicate("screen", text):
            await out("status", {"message": "Экран: тот же контент"})
            return

        prepared = prepare_screen_content(text)
        truncated = ocr_text_looks_truncated(prepared.display_text)
        self._last_screen_truncated = truncated
        had_screen = self.transcript.last_from("screen") is not None
        entry = self.transcript.add_screen(
            prepared.display_text,
            llm_text=prepared.llm_text,
            content_kind=prepared.content_kind,
            language=prepared.language,
        )
        await out("transcript", {
            "speaker": "screen",
            "label": entry.label,
            "text": prepared.display_text,
            "source": source,
            "content_kind": prepared.content_kind,
            "language": prepared.language,
            "replace_previous": had_screen,
        })
        status_msg = "screen captured"
        if truncated:
            status_msg = "Экран: текст обрезан — захвати область ниже или шире"
        await out("status", {
            "message": status_msg,
            "source": source,
            "ocr_truncated": truncated,
        })

        self._awaiting_screen_until = 0.0
        instruction = screen_task_instruction(self.transcript) or screen_answer_instruction(
            self.transcript
        )

        if profile_auto_generate(self.mode) and not self._generating:
            if self._should_auto_after_screen(prepared):
                await self._request_auto_generate(
                    instruction=instruction,
                    after_screen=True,
                )
            else:
                if truncated:
                    await out("status", {
                        "message": "Экран обрезан — пересними, затем ⌘⇧G",
                    })
                else:
                    await out("status", {
                        "message": "Условие на экране — ⌘⇧G когда готов, ⌘⇧L шпаргалка",
                    })
        elif instruction:
            await out("status", {"message": "Скрин готов — нажми Ответ"})
