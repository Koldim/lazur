"""Rolling transcript buffer for LLM context."""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class TranscriptEntry:
    speaker: str
    text: str
    timestamp: float = field(default_factory=time.time)
    llm_text: str | None = None
    content_kind: str = "text"  # text | code
    language: str | None = None

    @property
    def label(self) -> str:
        if self.speaker == "them":
            return "Собеседник"
        if self.speaker == "screen":
            if self.content_kind == "code":
                lang = f" {self.language.upper()}" if self.language else ""
                return f"Экран{lang}"
            return "Экран"
        return "Я"

    @property
    def llm_body(self) -> str:
        return self.llm_text if self.llm_text is not None else self.text


class TranscriptBuffer:
    def __init__(self, max_entries: int = 30):
        self.max_entries = max_entries
        self._entries: list[TranscriptEntry] = []

    def add(
        self,
        speaker: str,
        text: str,
        *,
        llm_text: str | None = None,
        content_kind: str = "text",
        language: str | None = None,
    ) -> TranscriptEntry:
        entry = TranscriptEntry(
            speaker=speaker,
            text=text,
            llm_text=llm_text,
            content_kind=content_kind,
            language=language,
        )
        self._entries.append(entry)
        if len(self._entries) > self.max_entries:
            self._entries = self._entries[-self.max_entries :]
        return entry

    def clear(self) -> None:
        self._entries.clear()

    @property
    def entries(self) -> list[TranscriptEntry]:
        return list(self._entries)

    def add_screen(
        self,
        text: str,
        *,
        llm_text: str | None = None,
        content_kind: str = "text",
        language: str | None = None,
    ) -> TranscriptEntry:
        """Latest screen capture replaces all previous — single source of truth."""
        self._entries = [e for e in self._entries if e.speaker != "screen"]
        return self.add(
            "screen",
            text,
            llm_text=llm_text,
            content_kind=content_kind,
            language=language,
        )

    def format(
        self,
        last_n: int | None = None,
        *,
        active_screen: TranscriptEntry | None = None,
    ) -> str:
        return self._format_entries(
            self._entries_for_llm(active_screen=active_screen),
            last_n=last_n,
            active_screen=active_screen or self.last_from("screen"),
        )

    def format_for_llm(
        self,
        last_n: int | None = None,
        *,
        active_screen: TranscriptEntry | None = None,
    ) -> str:
        """Transcript for LLM — drops speech from superseded tasks when screen is anchor."""
        active_screen = active_screen or self.last_from("screen")
        return self._format_entries(
            self._entries_for_llm(active_screen=active_screen),
            last_n=last_n,
            active_screen=active_screen,
        )

    def _entries_for_llm(
        self,
        *,
        active_screen: TranscriptEntry | None,
    ) -> list[TranscriptEntry]:
        from core.llm.focus import screen_is_task_anchor

        active_screen = active_screen or self.last_from("screen")
        if active_screen and screen_is_task_anchor(active_screen):
            grace_sec = 12.0
            cutoff = active_screen.timestamp - grace_sec
            out: list[TranscriptEntry] = []
            for e in self._entries:
                if e.speaker == "screen":
                    if e is active_screen:
                        out.append(e)
                    continue
                if e.speaker in ("you", "them") and e.timestamp >= cutoff:
                    out.append(e)
            return out
        return list(self._entries)

    def _format_entries(
        self,
        entries: list[TranscriptEntry],
        *,
        last_n: int | None,
        active_screen: TranscriptEntry | None,
    ) -> str:
        if last_n:
            entries = entries[-last_n:]
        if active_screen is None:
            active_screen = self.last_from("screen")
        lines = []
        for e in entries:
            if (
                active_screen is not None
                and e.speaker == "screen"
                and e is not active_screen
            ):
                continue
            ts = time.strftime("%H:%M", time.localtime(e.timestamp))
            body = e.llm_body
            if e.speaker == "screen" and e.content_kind == "code":
                lines.append(f"[{e.label} {ts}]\n{body}")
            else:
                lines.append(f"[{e.label} {ts}] {body}")
        return "\n".join(lines)

    def last_from(self, speaker: str) -> TranscriptEntry | None:
        for entry in reversed(self._entries):
            if entry.speaker == speaker:
                return entry
        return None

    def last_them_text(self) -> str | None:
        entry = self.last_from("them")
        return entry.text if entry else None

    def latest_speech(self) -> TranscriptEntry | None:
        """Last YOU or THEM utterance (not screen)."""
        for entry in reversed(self._entries):
            if entry.speaker in ("you", "them"):
                return entry
        return None

    def latest_question(self, *, is_question) -> TranscriptEntry | None:
        """Last speech entry that looks like a question; else latest speech."""
        for entry in reversed(self._entries):
            if entry.speaker in ("you", "them") and is_question(entry.text):
                return entry
        return self.latest_speech()

    def recent_speech_entries(self, window_sec: float = 75.0) -> list[TranscriptEntry]:
        now = time.time()
        out: list[TranscriptEntry] = []
        for entry in reversed(self._entries):
            if entry.speaker not in ("you", "them"):
                continue
            if now - entry.timestamp > window_sec:
                break
            out.append(entry)
        return list(reversed(out))

    def aggregated_speech_text(self, window_sec: float = 75.0) -> str:
        parts = [e.text.strip() for e in self.recent_speech_entries(window_sec) if e.text.strip()]
        return " ".join(parts)

    def current_focus(self, *, is_question) -> TranscriptEntry | None:
        """What to answer now — respects topic changes after an old question."""
        from core.llm.focus import (
            focus_supersedes_question,
            is_architecture_task,
            is_follow_up,
            is_task_statement,
        )

        latest = self.latest_speech()
        if not latest:
            return None

        if is_follow_up(latest.text):
            return latest

        last_q: TranscriptEntry | None = None
        for entry in reversed(self._entries):
            if entry.speaker in ("you", "them") and is_question(entry.text):
                last_q = entry
                break

        base: TranscriptEntry | None
        if last_q and focus_supersedes_question(latest, last_q, is_question=is_question):
            base = latest
        elif last_q:
            base = last_q
        elif is_task_statement(latest.text, is_question=is_question):
            base = latest
        else:
            base = latest

        block = self.aggregated_speech_text()
        if (
            block
            and len(block) > len(base.text.strip()) + 16
            and (
                is_task_statement(block, is_question=is_question)
                or is_architecture_task(block)
            )
        ):
            return TranscriptEntry(
                speaker=latest.speaker,
                text=block,
                timestamp=latest.timestamp,
            )

        return base
