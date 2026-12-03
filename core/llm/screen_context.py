"""Detect screen/code questions and build LLM instructions."""

from __future__ import annotations

import time
from dataclasses import dataclass

from core.llm.context import TranscriptBuffer, TranscriptEntry
from core.llm.focus import code_context_stale, is_architecture_task, is_code_topic, is_compact_code_task, is_follow_up, is_task_statement, is_type_definition_task, screen_is_task_anchor
from core.llm.triggers import is_live_coding_task, is_ready_to_answer
from core.llm.prompts import is_question

_SCREEN_HINTS = (
    "блок кода",
    "этот код",
    "этот блок",
    "на экране",
    "js код",
    "отрывок",
    "сниппет",
    "snippet",
    "что он делает",
    "что возвращает",
    "где ошибка",
    "что не так",
    "что здесь",
    "this code",
    "code block",
    "on screen",
    "on the screen",
    "what does this",
    "what's wrong",
    "what is wrong",
    "find the bug",
    "debug this",
    "вывести массив",
    "исправить",
)

_CODE_WORDS = ("код", "code", "функци", "function", "скрипт", "script", "экран", "screen", "алгоритм", "задач")

_TECH_WORDS = (
    "javascript", "typescript", "python", "java", "golang", " react", "node.js", "nodejs",
    "sql", "redis", "docker", "kubernetes", "vue", "angular", "swift", "kotlin",
)

_OCR_CODE_NOTE = (
    "Текст Экран — OCR с экрана: возможны мелкие искажения (например => как =, `.` как `-`, пропущенная `}`). "
    "Различай синтаксическую ошибку и логическую/runtime (неверные аргументы, деструктуризация). "
    "Вызов func(0,1,2) при параметре ({a,b,c}) — func остаётся функцией; a,b,c будут undefined, это не TypeError «func is not a function». "
    "Не называй логическую ошибку синтаксической. "
    "Если OCR-код выглядит невалидно, но по задаче это маловероятно — учти типичные OCR-ошибки (в т.ч. `) - method` вместо `).method()`)."
)

_GENERATE_CODE_REQUESTS = (
    "приведи пример",
    "привести пример",
    "приведите пример",
    "напиши пример",
    "напишите пример",
    "покажи пример",
    "покажите пример",
    "приведи код",
    "напиши код",
    "покажи код",
    "напишите код",
    "покажите код",
    "такой же пример",
    "пример на ",
    "пример в ",
    "give an example",
    "give me an example",
    "write an example",
    "show an example",
    "show me an example",
)


def is_generate_code_request(text: str) -> bool:
    t = text.strip().lower()
    if not t:
        return False
    return any(p in t for p in _GENERATE_CODE_REQUESTS)


def resolve_active_screen(transcript: TranscriptBuffer) -> TranscriptEntry | None:
    """Latest screen capture — the only code/screen block that matters."""
    return transcript.last_from("screen")


def active_screen_instruction(screen: TranscriptEntry) -> str:
    """LLM hint when answering from a fresh screen capture."""
    from core.screen.format import looks_like_code

    ts = time.strftime("%H:%M", time.localtime(screen.timestamp))
    lang = f" ({screen.language})" if screen.language else ""
    base = (
        f"Актуальный снимок экрана — только блок Экран{lang} [{ts}] ниже. "
        "Предыдущие снимки экрана в этой сессии отменены — игнорируй любые старые версии кода из памяти. "
    )
    if screen_is_task_anchor(screen):
        base += (
            "Речь в транскрипте до этого снимка относилась к другой задаче — не смешивай требования. "
            "Отвечай только по условию из актуального блока Экран. "
        )
    if screen.content_kind == "code" or looks_like_code(screen.text):
        return (
            f"{base}{_OCR_CODE_NOTE} "
            "Ответь по актуальному коду из этого блока Экран. "
            "Сохраняй отступы и синтаксис из Экран."
        )
    return f"{base}Ответь по содержимому этого блока Экран."


def needs_screen_capture(text: str) -> bool:
    t = text.strip().lower()
    if not t:
        return False
    if is_generate_code_request(t):
        return False
    if any(
        w in t
        for w in (
            "найди ошибку",
            "найти ошибку",
            "найдите ошибку",
            "есть ли ошибка",
            "ошибка в коде",
            "ошибка в этом",
            "баг в коде",
        )
    ):
        return True
    if any(h in t for h in _SCREEN_HINTS):
        return True
    if "про код" in t or "про этот" in t or "про данный" in t:
        return True
    if any(w in t for w in ("опишите", "опиши", "объясни", "объясните", "расскажи", "расскажите", "разбери", "разберите")):
        if any(w in t for w in _CODE_WORDS):
            return True
    return False


def _last_screen_question_entry(transcript: TranscriptBuffer):
    for entry in reversed(transcript.entries):
        if entry.speaker not in ("them", "you"):
            continue
        if needs_screen_capture(entry.text):
            return entry
    return None


def relevant_screen_for_question(
    transcript: TranscriptBuffer,
    question_entry: TranscriptEntry,
    *,
    max_age_sec: float = 600,
    after_question_sec: float = 90.0,
) -> TranscriptEntry | None:
    """SCREEN for the question — prefer latest capture (source of truth)."""
    latest = transcript.last_from("screen")
    if latest:
        delta = question_entry.timestamp - latest.timestamp
        if -after_question_sec <= delta <= max_age_sec:
            return latest
        if latest.timestamp >= question_entry.timestamp - 5:
            return latest

    matches: list[TranscriptEntry] = []
    for entry in transcript.entries:
        if entry.speaker != "screen":
            continue
        delta = question_entry.timestamp - entry.timestamp
        if -after_question_sec <= delta <= max_age_sec:
            matches.append(entry)
    if matches:
        return matches[-1]
    return transcript.last_from("screen")


def missing_screen_for_question(transcript: TranscriptBuffer, max_age_sec: float = 120) -> bool:
    """Latest THEM/YOU asked about screen/code but no SCREEN in context."""
    last_q = _last_screen_question_entry(transcript)
    if not last_q:
        return False
    if time.time() - last_q.timestamp > max_age_sec:
        return False
    return relevant_screen_for_question(transcript, last_q, max_age_sec=max_age_sec) is None


@dataclass
class ScreenQuestionContext:
    question: TranscriptEntry
    screen: TranscriptEntry | None


def resolve_screen_question_context(transcript: TranscriptBuffer) -> ScreenQuestionContext | None:
    """Latest code/screen question paired with the relevant SCREEN block."""
    screen = resolve_active_screen(transcript)
    if not screen:
        return None
    focus = transcript.current_focus(is_question=is_question)
    last_q = _last_screen_question_entry(transcript)
    if not last_q:
        if focus and needs_screen_capture(focus.text):
            last_q = focus
        else:
            return None
    if focus and code_context_stale(last_q, focus, is_question=is_question):
        return None
    if time.time() - last_q.timestamp > 600:
        return None
    return ScreenQuestionContext(question=last_q, screen=screen)


def resolve_generation_focus(transcript: TranscriptBuffer) -> TranscriptEntry | None:
    """What generate() should answer — screen task wins over stale speech."""
    screen = resolve_active_screen(transcript)
    if screen and screen_is_task_anchor(screen):
        speech = transcript.latest_speech()
        if speech and speech.timestamp > screen.timestamp + 4:
            if (
                needs_screen_capture(speech.text)
                or is_generate_code_request(speech.text)
                or is_question(speech.text)
                or is_follow_up(speech.text)
            ):
                return transcript.current_focus(is_question=is_question)
        return TranscriptEntry(
            speaker="screen",
            text=screen.text.strip(),
            timestamp=screen.timestamp,
            content_kind=screen.content_kind,
            language=screen.language,
        )
    return transcript.current_focus(is_question=is_question)


def screen_answer_instruction(transcript: TranscriptBuffer) -> str | None:
    """Instruction when latest THEM/YOU asked about screen/code and SCREEN exists."""
    focus = transcript.current_focus(is_question=is_question)
    last_q = _last_screen_question_entry(transcript)
    if not last_q:
        return None
    if focus and code_context_stale(last_q, focus, is_question=is_question):
        return None
    last_screen = resolve_active_screen(transcript)
    if not last_screen:
        return None

    age = time.time() - last_q.timestamp
    if age > 600:
        return None

    asker = "Собеседник" if last_q.speaker == "them" else "Пользователь"
    qtext = last_q.text.strip()
    kind = last_screen.content_kind

    from core.llm.response_mode import detect_response_mode, response_mode_instruction

    mode = detect_response_mode(qtext)
    mode_hint = response_mode_instruction(mode, has_screen_code=(kind == "code"))

    if mode_hint:
        return (
            f"{asker} спросил (последняя реплика {last_q.label}: «{qtext}»). "
            "Блок Экран в транскрипте — OCR с экрана (уже снят). "
            f"{mode_hint}"
        )

    if kind == "code":
        lang = f" ({last_screen.language})" if last_screen.language else ""
        screen_ts = time.strftime("%H:%M", time.localtime(last_screen.timestamp))
        return (
            f"{asker} спросил про код{lang} (последняя реплика {last_q.label}: «{last_q.text.strip()}»). "
            f"Актуальный код — только блок Экран{lang} [{screen_ts}] в транскрипте (старые блоки Экран игнорируй). "
            f"{_OCR_CODE_NOTE} "
            "Ответь именно на этот последний вопрос по актуальному коду из Экран. "
            "Сохраняй отступы, имена и синтаксис из Экран. "
            "Объясни вслух, 2–4 предложения, без списков и секций. Только по-русски."
        )

    return (
        f"{asker} спросил про содержимое экрана (последняя реплика {last_q.label}: «{last_q.text.strip()}»). "
        "Блок Экран — OCR, уже в транскрипте. Ответь на этот вопрос по Экран. "
        "Связным текстом, без списков. Только по-русски."
    )


def screen_task_instruction(transcript: TranscriptBuffer) -> str | None:
    """Screen shows a design/requirements brief — answer by its points (no formal question)."""
    screen = transcript.last_from("screen")
    if not screen or screen.content_kind == "code":
        return None
    if time.time() - screen.timestamp > 600:
        return None

    speech = transcript.aggregated_speech_text() or ""
    if not speech:
        latest = transcript.latest_speech()
        speech = latest.text if latest else ""

    screen_text = screen.text.strip()
    combined = f"{screen_text} {speech}".lower()
    if not (
        is_architecture_task(combined)
        or is_live_coding_task(screen_text)
        or is_task_statement(combined, is_question=is_question)
        or is_architecture_task(screen_text)
    ):
        return None

    screen_ts = time.strftime("%H:%M", time.localtime(screen.timestamp))

    if is_compact_code_task(screen_text):
        from core.llm.response_mode import MODE_COMPACT_TYPE, MODE_CODE_WRITE, response_mode_instruction

        mode = MODE_COMPACT_TYPE if is_type_definition_task(screen_text) else MODE_CODE_WRITE
        hint = response_mode_instruction(mode, has_screen_code=False)
        return (
            f"В блоке Экран [{screen_ts}] — короткая задача на код (OCR). "
            "Отвечай только по этому условию, без кода из прошлых задач сессии. "
            f"{hint or ''}"
        )

    if is_live_coding_task(screen_text):
        ready = any(
            is_ready_to_answer(e.text)
            for e in transcript.entries
            if e.speaker in ("you", "them") and time.time() - e.timestamp < 300
        )
        from core.llm.response_mode import MODE_CODE_WRITE, MODE_LIVE_CODING_PLAN, response_mode_instruction

        if ready:
            hint = response_mode_instruction(MODE_CODE_WRITE, has_screen_code=False)
            return (
                f"В блоке Экран [{screen_ts}] — live-coding, пора писать код. "
                f"Закрой все пункты ТЗ с экрана. {hint or ''}"
            )
        hint = response_mode_instruction(MODE_LIVE_CODING_PLAN, has_screen_code=False)
        return (
            f"В блоке Экран [{screen_ts}] — условие live-coding (OCR). "
            f"{hint or ''}"
        )

    from core.llm.response_mode import MODE_ARCHITECTURE, response_mode_instruction

    mode_hint = response_mode_instruction(MODE_ARCHITECTURE, has_screen_code=False)
    return (
        f"В блоке Экран [{screen_ts}] — условие задачи (OCR, конец мог обрезаться). "
        "Ответь по пунктам условия с экрана. "
        f"{mode_hint or ''}"
    )


def code_generation_instruction(transcript: TranscriptBuffer) -> str | None:
    """Someone asked to write code — only for the CURRENT question (no sticky old SQL)."""
    from core.llm.focus import is_follow_up
    from core.llm.response_mode import MODE_CODE_WRITE, detect_response_mode, response_mode_instruction

    screen = transcript.last_from("screen")
    if screen and screen_is_task_anchor(screen):
        return None

    focus = transcript.current_focus(is_question=is_question)
    latest = transcript.latest_speech()
    entry = focus or latest
    if not entry:
        return None

    if screen and screen.content_kind == "text":
        if is_architecture_task(screen.text):
            return None
        if is_live_coding_task(screen.text) and not any(
            is_ready_to_answer(e.text)
            for e in transcript.entries
            if e.speaker in ("you", "them") and time.time() - e.timestamp < 300
        ):
            return None
    if is_architecture_task(entry.text):
        return None

    def _code_hint() -> str:
        hint = response_mode_instruction(MODE_CODE_WRITE, has_screen_code=False)
        return hint or (
            "В транскрипте просят написать код. "
            "Дай решение в markdown ```блоках``` с правильным форматированием."
        )

    mode = detect_response_mode(entry.text)
    if mode == MODE_CODE_WRITE or is_generate_code_request(entry.text):
        return _code_hint()

    # Follow-up к недавней code-просьбе («а добавь индекс») — ок.
    # Новый самостоятельный вопрос («как не выдать два кода…») — не подмешивать старый SQL.
    if is_follow_up(entry.text):
        for prev in reversed(transcript.entries):
            if prev.speaker not in ("them", "you"):
                continue
            if prev.timestamp >= entry.timestamp:
                continue
            if time.time() - prev.timestamp > 120:
                break
            prev_mode = detect_response_mode(prev.text)
            if prev_mode == MODE_CODE_WRITE or is_generate_code_request(prev.text):
                return _code_hint()
            if is_architecture_task(prev.text) or (
                is_question(prev.text) and len(prev.text.strip()) >= 20
            ):
                break
    return None
