"""Pick what the current question is actually about."""

from __future__ import annotations

import re

from core.llm.context import TranscriptEntry

_TASK_PHRASES = (
    "нам нужно",
    "нужно спроект",
    "спроектир",
    "давайте спро",
    "теперь ",
    "следующ",
    "перейдём",
    "перейдем",
    "хорошо,",
    "итак,",
    "в условиях",
    "жизненный цикл",
    "архитектур",
    "транзакц",
    "подписан",
    "блокчейн",
    "неподписан",
    "подтвержд",
    "учесть то что",
    "we need to",
    "let's design",
    "now we",
)

_CODE_TOPIC = (
    "исходный код",
    "напиши код",
    "напишите код",
    "покажи код",
    "покажите код",
    "в коде",
    "фрагмент код",
    "function",
    "функци",
    "скобк",
    "bracket",
    "typescript",
    "javascript",
    "алгоритм",
    "implement",
    "реализ",
    "sql",
    "select ",
    "for update",
)


_ARCHITECTURE_PHRASES = (
    "спроектир",
    "архитектур",
    "жизненный цикл",
    "state machine",
    "стейт машин",
    "lifecycle",
    "life cycle",
    "how would you design",
    "design the architecture",
    "спроектировать",
)


def is_architecture_task(text: str) -> bool:
    t = text.strip().lower()
    if not t:
        return False
    return any(p in t for p in _ARCHITECTURE_PHRASES)


def is_task_statement(text: str, *, is_question) -> bool:
    t = text.strip().lower()
    if not t or is_question(text):
        return False
    if is_architecture_task(t):
        return True
    return any(p in t for p in _TASK_PHRASES)


def is_compact_code_task(text: str) -> bool:
    """Short on-screen task: one type, function, interface — not a full app."""
    t = text.strip().lower()
    if not t:
        return False
    compact_patterns = (
        r"напишите\s+тип",
        r"напиши\s+тип",
        r"write\s+(a\s+)?type",
        r"реализуйте\s+тип",
        r"реализуй\s+тип",
        r"тип\s+\w+\s*<",
        r"type\s+\w+\s*<",
    )
    if any(re.search(p, t) for p in compact_patterns):
        return True
    if len(t) > 320:
        return False
    if t.count("\n") > 5:
        return False
    write_markers = ("напишите", "напиши", "реализуй", "реализуйте", "implement", "write")
    heavy_markers = (
        "приложен",
        "веб-прилож",
        "web app",
        "страниц",
        "компонент",
        "localstorage",
        "игр",
        "крестик",
        "tic-tac",
    )
    if any(w in t for w in write_markers) and not any(w in t for w in heavy_markers):
        return True
    return False


def screen_is_task_anchor(screen: TranscriptEntry | None) -> bool:
    """Active screen capture defines the current task — prior speech is stale."""
    if not screen:
        return False
    text = screen.text.strip()
    if not text:
        return False
    if screen.content_kind == "code":
        return True
    if is_compact_code_task(text):
        return True
    if is_architecture_task(text):
        return True
    from core.llm.triggers import is_live_coding_task

    if is_live_coding_task(text):
        return True
    return is_task_statement(text, is_question=lambda _x: False)


def is_type_definition_task(text: str) -> bool:
    """Screen/speech asks for a TypeScript type only (e.g. MyRecord<K,T>)."""
    t = text.strip().lower()
    if not t:
        return False
    return bool(
        re.search(
            r"напишите\s+тип|напиши\s+тип|реализуйте\s+тип|реализуй\s+тип|тип\s+\w+\s*<",
            t,
        )
    )


_FOLLOW_UP_STARTERS = (
    "а если",
    "а что если",
    "а почему",
    "а зачем",
    "а как",
    "а что",
    "а не ",
    "а разве",
    "а насчёт",
    "а насчет",
    "но если",
    "но что",
    "продолж",
    "уточн",
    "поглубже",
    "разверни",
    "развей",
    "всё же",
    "все же",
    "допустим",
    "представь",
    "а в случае",
)


_IMPLICIT_QUESTION_PATTERNS = (
    r"^ну[,.\s]",
    r"^давай(?:те)?\s+про\b",
    r"^давай(?:те)?\s+о\b",
    r"^поговорим\s+про\b",
    r"^расскаж(?:и|ите)\s+про\b",
    r"^в\s+чём\s+разни",
    r"^чем\s+отлича",
    r"^как\s+бы\s+ты",
    r"^как\s+вы\s+",
)


def is_follow_up(text: str) -> bool:
    t = text.strip().lower()
    if not t:
        return False
    if any(t.startswith(p) for p in _FOLLOW_UP_STARTERS):
        return True
    return bool(re.match(r"^а\s+[а-яёa-z]", t)) and len(t) >= 10


def is_implicit_question(text: str) -> bool:
    """Prompt without «?» that still expects an answer (common in spoken Russian)."""
    t = text.strip().lower()
    if len(t) < 10:
        return False
    if is_follow_up(t):
        return True
    if any(re.search(p, t) for p in _IMPLICIT_QUESTION_PATTERNS):
        return True
    if re.match(r"^про\s+[а-яёa-z]", t) and len(t) >= 12:
        return True
    if re.search(r"\bили\b", t) and len(t) >= 10 and len(t) <= 80:
        return True
    if re.search(r"(?:подскаж|расскаж|скаж)(?:и|ите)", t):
        return True
    return False


def is_code_topic(text: str) -> bool:
    """True for programming/source-code talk — not marketplace «код» (ключ/выдача)."""
    t = text.strip().lower()
    if not t:
        return False
    # digital goods: «выдать код», «два кода», промокод — не исходники
    if re.search(r"(?:выда\w*|получи\w*|два|один|несколько|повтор\w*|безопасн\w*)\s+код", t):
        return False
    if "промокод" in t and not any(
        p in t for p in ("функци", "typescript", "javascript", "напиши код", "sql", "реализ")
    ):
        return False
    if any(p in t for p in _CODE_TOPIC):
        return True
    # «код» как исходники — только с программистским контекстом
    if re.search(r"(?:^|[^\w])код(?:а|у|ом|е|ы)?(?:[^\w]|$)", t):
        if any(p in t for p in ("напис", "покаж", "исправ", "баг", "ошибк", "функц", "файл", "строк")):
            return True
    return False


def focus_supersedes_question(
    latest: TranscriptEntry,
    question: TranscriptEntry,
    *,
    is_question,
) -> bool:
    """Newer speech moved on from an older formal question."""
    if latest.timestamp <= question.timestamp + 1.5:
        return False
    if is_follow_up(latest.text):
        return True
    if is_question(latest.text):
        return False

    t = latest.text.strip()
    if len(t) < 12:
        return False

    if is_task_statement(t, is_question=is_question):
        return True

    if len(t) >= 28:
        return True

    if is_code_topic(question.text) and not is_code_topic(t):
        return True

    return False


def code_context_stale(
    anchor: TranscriptEntry,
    focus: TranscriptEntry | None,
    *,
    is_question,
) -> bool:
    """Code/screen instructions from *anchor* should not apply to *focus*."""
    if not focus or focus is anchor:
        return False
    if focus.timestamp <= anchor.timestamp + 3:
        return False
    if is_code_topic(focus.text):
        return False
    if is_question(focus.text) and len(focus.text.strip()) < 45:
        return False
    if is_task_statement(focus.text, is_question=is_question):
        return True
    return len(focus.text.strip()) >= 20
