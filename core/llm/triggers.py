"""When to auto-generate vs wait (prep, meta, monologue)."""

from __future__ import annotations

import re

from core.llm.focus import is_architecture_task, is_task_statement

_PREP_PHRASES = (
    "подготов",
    "подготовь",
    "время на подготов",
    "время на решение",
    "потом демонстра",
    "потом покажеш",
    "потом напишеш",
    "потом пишеш",
    "дай подумать",
    "подума",
    "take your time",
    "minutes to prepare",
)

_META_PHRASES = (
    "хорошо ответил",
    "хорошо ты ответил",
    "отлично ответил",
    "молодец",
    "последняя задача",
    "следующая задача",
    "переходим к",
    "она у тебя на экране",
    "у тебя на экране",
    "вот задача",
    "условие на экране",
    "давай последн",
)

_READY_PHRASES = (
    "готов отвечать",
    "готова отвечать",
    "можно отвечать",
    "можно начинать",
    "я готов",
    "я готова",
    "пиши код",
    "напиши код",
    "давай код",
    "начинай писать",
    "начинай код",
    "демонстрац",
    "показывай код",
    "ready to",
)

_LIVE_CODING_MARKERS = (
    "разработ",
    "напиши",
    "напишите",
    "набросай",
    "набросать",
    "реализ",
    "implement",
    "приложение",
    "веб-прилож",
    "web app",
    "функци",
    "function",
    "алгоритм",
    "крестик",
    "tic-tac",
    "tictac",
    "лайфкодинг",
    "лайвкодинг",
    "лайв-кодинг",
    "лайф-кодинг",
    "live coding",
    "live-coding",
)


def is_prep_instruction(text: str) -> bool:
    t = text.strip().lower()
    if not t:
        return False
    if re.search(r"\d+\s*мин", t) and any(
        w in t for w in ("подготов", "время", "даю", "дай", "есть", "prepare", "time")
    ):
        return True
    return any(p in t for p in _PREP_PHRASES)


def prep_duration_sec(text: str) -> float:
    """Seconds to hold prep mode; 0 = until ready phrase."""
    m = re.search(r"(\d+)\s*мин", text.strip().lower())
    if m:
        return max(30.0, int(m.group(1)) * 60.0)
    return 0.0


def is_meta_speech(text: str, *, is_question) -> bool:
    t = text.strip().lower()
    if not t:
        return True
    if any(p in t for p in _META_PHRASES):
        return True
    if len(t) <= 8 and not is_question(text):
        return True
    return False


def is_ready_to_answer(text: str) -> bool:
    t = text.strip().lower()
    if not t:
        return False
    if any(p in t for p in _READY_PHRASES):
        return True
    if t in ("готов", "готова", "готов.", "готова."):
        return True
    return False


def is_live_coding_task(text: str) -> bool:
    t = text.strip().lower()
    if not t:
        return False
    from core.llm.focus import is_compact_code_task

    if is_compact_code_task(t):
        return False
    if is_architecture_task(t):
        return False
    if any(p in t for p in _LIVE_CODING_MARKERS):
        return True
    if re.search(r"(?:^|\n)\s*\d+[\.\)]\s", t) and any(
        w in t for w in ("приложен", "игр", "код", "страниц", "без сервер")
    ):
        return True
    return False


def should_trigger_auto_generate(
    text: str,
    speaker: str,
    *,
    mode: str,
    is_question,
) -> bool:
    if is_meta_speech(text, is_question=is_question):
        return False
    if is_prep_instruction(text):
        return False
    if is_ready_to_answer(text):
        return True
    if mode == "call" and speaker != "them":
        return False
    if is_question(text):
        return True
    if is_task_statement(text, is_question=is_question):
        return True
    if is_architecture_task(text):
        return True
    return False


def them_monologue_delay_warranted(
    transcript,
    *,
    is_question,
    window_sec: float = 50.0,
    min_chars: int = 100,
) -> bool:
    """The other party reads a long task (system design, requirements) — wait for pause."""
    latest = transcript.latest_speech()
    if not latest or latest.speaker != "them":
        return False
    if is_question(latest.text) and len(latest.text.strip()) < 100:
        return False

    entries = transcript.recent_speech_entries(window_sec=window_sec)
    them_entries = [e for e in entries if e.speaker == "them"]
    if not them_entries:
        return False

    block = " ".join(e.text.strip() for e in them_entries if e.text.strip())
    if len(block) < min_chars:
        return False

    return (
        is_architecture_task(block)
        or is_task_statement(block, is_question=is_question)
        or len(block) >= min_chars * 2
    )


def monologue_delay_warranted(
    transcript,
    *,
    speaker: str,
    is_question,
    window_sec: float = 22.0,
) -> bool:
    """Long YOU read-aloud of a task — wait for trailing silence."""
    entries = transcript.recent_speech_entries(window_sec=window_sec)
    if len(entries) < 3:
        return False
    if {e.speaker for e in entries} != {speaker}:
        return False
    if speaker != "you":
        return False
    block = transcript.aggregated_speech_text(window_sec=window_sec)
    if not block:
        return False
    return is_task_statement(block, is_question=is_question) or is_architecture_task(block)


def auto_generate_delay_sec(
    transcript,
    *,
    speaker: str,
    is_question,
    base_ms: int,
    monologue_ms: int,
    them_monologue_ms: int,
    screen_ms: int,
    after_screen: bool = False,
) -> float:
    base = base_ms / 1000
    if after_screen:
        return screen_ms / 1000
    latest = transcript.latest_speech()
    if latest and is_question(latest.text) and not monologue_delay_warranted(
        transcript, speaker=speaker, is_question=is_question
    ) and not them_monologue_delay_warranted(transcript, is_question=is_question):
        return base
    if speaker == "them" and latest and is_question(latest.text):
        return base
    if them_monologue_delay_warranted(transcript, is_question=is_question):
        return them_monologue_ms / 1000
    if monologue_delay_warranted(transcript, speaker=speaker, is_question=is_question):
        return monologue_ms / 1000
    return base
