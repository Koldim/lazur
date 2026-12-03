"""Adaptive response format: short speech vs code tasks."""

from __future__ import annotations

import time

from core.llm.context import TranscriptBuffer

from core.llm.focus import is_architecture_task, is_compact_code_task, screen_is_task_anchor
from core.llm.triggers import is_live_coding_task, is_ready_to_answer

# Duplicate minimal set to avoid circular import with screen_context.
_GENERATE_CODE_PHRASES = (
    "приведи пример",
    "напиши пример",
    "напиши код",
    "напишите код",
    "покажи код",
    "give an example",
    "write an example",
)

_SQL_OR_SKETCH_MARKERS = (
    "набросай sql",
    "набросать sql",
    "набросайте sql",
    "напиши sql",
    "напишите sql",
    "покажи sql",
    "покажите sql",
    "sql запрос",
    "sql-запрос",
    "запрос sql",
    "напиши select",
    "набросай select",
)

_LIVE_CODING_BLOCK = (
    "лайфкодинг",
    "лайвкодинг",
    "лайв-кодинг",
    "лайф-кодинг",
    "live coding",
    "live-coding",
    "livecoding",
)


def _is_generate_code_request(text: str) -> bool:
    t = text.strip().lower()
    if any(p in t for p in _GENERATE_CODE_PHRASES):
        return True
    if any(p in t for p in _SQL_OR_SKETCH_MARKERS):
        return True
    # «набросай SQL / функцию / запрос»
    if any(p in t for p in ("набросай", "набросать", "набросайте", "sketch")):
        if any(w in t for w in ("sql", "код", "code", "функц", "запрос", "select", "query")):
            return True
    # блок live-coding + явная просьба артефакта
    if any(p in t for p in _LIVE_CODING_BLOCK):
        if any(w in t for w in ("sql", "код", "напис", "наброса", "функц", "реализ", "запрос", "select")):
            return True
    return False

MODE_SHORT = "short"
MODE_ARCHITECTURE = "architecture"
MODE_LIVE_CODING_PLAN = "live_coding_plan"
MODE_CODE_WRITE = "code_write"
MODE_CODE_FIX = "code_fix"
MODE_LINE_BY_LINE = "line_by_line"
MODE_CODE_EXPLAIN = "code_explain"
MODE_EXPANDED = "expanded"
MODE_THEORY = "theory"
MODE_COMPACT_TYPE = "compact_type"
MODE_CHEAT_SHEET = "cheat_sheet"

_CHEAT_SHEET_MARKERS = (
    "шпаргалк",
    "cheat sheet",
    "cheat-sheet",
    "сигнатур",
    "только план",
    "план и сигнатур",
    "без полной реализации",
    "без полного кода",
)


def is_cheat_sheet_request(text: str) -> bool:
    t = text.strip().lower()
    return any(p in t for p in _CHEAT_SHEET_MARKERS)

_EXTENDED_OUTPUT_MODES = frozenset({
    MODE_CODE_WRITE,
    MODE_CODE_FIX,
    MODE_LINE_BY_LINE,
    MODE_CODE_EXPLAIN,
    MODE_EXPANDED,
    MODE_COMPACT_TYPE,
    MODE_CHEAT_SHEET,
})


def needs_extended_output(mode: str) -> bool:
    return mode in _EXTENDED_OUTPUT_MODES

_LINE_BY_LINE = (
    "построчно",
    "по строкам",
    "по строчкам",
    "каждую строку",
    "каждая строка",
    "строка за строкой",
    "line by line",
    "line-by-line",
)

_FIX_CODE = (
    "исправ",
    "исправь",
    "исправить",
    "исправьте",
    "найди ошибку",
    "найти ошибку",
    "найдите ошибку",
    "где ошибка",
    "где баг",
    "найди баг",
    "fix the",
    "fix this",
    "debug",
    "отлад",
    "где в коде",
    "где в файл",
    "в каком файл",
    "где это в",
    "где поправить",
    "что поправить",
    "куда править",
    "где править",
    "покажи место",
    "в каком месте",
)

_SOLVE_TASK = (
    "реши",
    "решить",
    "решение",
    "напиши решение",
    "напишите решение",
    "реши задач",
    "решить задач",
    "решение задач",
    "solve",
    "логическ",
    "реализуй",
    "реализовать",
    "implement",
)

_EXPLAIN_DEEP = (
    "как работает",
    "как этот код",
    "объясни как",
    "объясните как",
    "разбери",
    "разберите",
    "how does this",
    "walk through",
    "step by step",
    "по шагам",
    "подробн",
    "детальн",
    "где реализован",
    "где лежит",
    "в каком сервис",
)

_THEORY_MARKERS = (
    "что такое",
    "чем отлича",
    "зачем нуж",
    "для чего",
    "в чём разни",
    "в чем разни",
    "как устроен",
    "как устроена",
    "принцип работы",
    "event loop",
    "eventloop",
    "замыкания",
    "замыкание",
    "cap-",
    "cap теорем",
    "acid",
    "solid",
    "транзакц",
    "индекс",
    "индексы",
    "нормализац",
    "big o",
    "o(n)",
    "сложность алгоритм",
    "паттерн проект",
    "grpc",
    "websocket",
    "микросервис",
    "монолит",
    "kafka",
    "event sourcing",
    "cqrs",
    "garbage collect",
    "сборщик мусора",
    "потокобезопас",
    "deadlock",
    "взаимоблокиров",
)

_CODE_ACTION_MARKERS = (
    "напиш",
    "напишите",
    "наброса",
    "реализ",
    "implement",
    "покажи код",
    "покажите код",
    "покажи sql",
    "напиши sql",
    "набросай sql",
    "исправ",
    "найди ошибку",
    "найдите ошибку",
    "построчно",
    "line by line",
    "где в коде",
    "где в файл",
    "что поправить",
    "где поправить",
)


def is_theory_question(text: str) -> bool:
    t = text.strip().lower()
    if not t:
        return False
    if any(m in t for m in _CODE_ACTION_MARKERS):
        return False
    if is_architecture_task(t):
        return False
    if any(m in t for m in _THEORY_MARKERS):
        return True
    if any(m in t for m in ("объясни", "объясните", "расскажи", "расскажите")):
        if not any(w in t for w in ("код", "code", "функци", "function", "экран", "screen")):
            return True
    return False


def detect_response_mode(text: str) -> str:
    t = text.strip().lower()
    if not t:
        return MODE_SHORT
    if is_cheat_sheet_request(text):
        return MODE_CHEAT_SHEET
    from core.llm.focus import is_type_definition_task

    if is_type_definition_task(text):
        return MODE_COMPACT_TYPE
    if is_architecture_task(t):
        return MODE_ARCHITECTURE
    if "расширеннее" in t or "подробнее" in t or "детальнее" in t:
        return MODE_EXPANDED
    if any(p in t for p in _LINE_BY_LINE):
        return MODE_LINE_BY_LINE
    if any(p in t for p in _FIX_CODE):
        return MODE_CODE_FIX
    if _is_generate_code_request(text) or any(p in t for p in _SOLVE_TASK):
        return MODE_CODE_WRITE
    if any(p in t for p in _EXPLAIN_DEEP):
        if any(w in t for w in ("код", "code", "функци", "function", "скрипт", "script", "экран", "screen")):
            return MODE_CODE_EXPLAIN
    if is_theory_question(text):
        return MODE_THEORY
    return MODE_SHORT


def resolve_response_mode(
    transcript: TranscriptBuffer,
    user_instruction: str | None = None,
) -> str:
    # Свежий вопрос важнее подсказок/агрегации — иначе залипает code_write после SQL.
    latest = transcript.latest_speech()
    if latest:
        latest_mode = detect_response_mode(latest.text)
        if latest_mode in (
            MODE_CODE_WRITE,
            MODE_CODE_FIX,
            MODE_LINE_BY_LINE,
            MODE_COMPACT_TYPE,
            MODE_CHEAT_SHEET,
            MODE_CODE_EXPLAIN,
            MODE_ARCHITECTURE,
        ):
            return latest_mode

    if user_instruction:
        if is_cheat_sheet_request(user_instruction):
            return MODE_CHEAT_SHEET
        # Не классифицировать наш mode-hint («Задача: написать код…») как вопрос пользователя.
        instr_l = user_instruction.strip().lower()
        looks_like_mode_hint = (
            instr_l.startswith("задача:")
            or instr_l.startswith("в блоке экран")
            or instr_l.startswith("в транскрипте просят")
            or "markdown ```" in instr_l
            or "ответ устно" in instr_l
        )
        if not looks_like_mode_hint:
            mode = detect_response_mode(user_instruction)
            if mode != MODE_SHORT:
                return mode
    screen = transcript.last_from("screen")
    if screen and screen_is_task_anchor(screen):
        if is_compact_code_task(screen.text):
            from core.llm.focus import is_type_definition_task

            return MODE_COMPACT_TYPE if is_type_definition_task(screen.text) else MODE_CODE_WRITE
        mode = detect_response_mode(screen.text)
        if mode == MODE_ARCHITECTURE:
            return mode
        if mode == MODE_CODE_WRITE:
            return mode
        if screen.content_kind == "text" and is_live_coding_task(screen.text):
            ready = any(
                is_ready_to_answer(e.text)
                for e in transcript.entries
                if e.speaker in ("you", "them")
                and e.timestamp >= screen.timestamp - 5
                and time.time() - e.timestamp < 300
            )
            return MODE_CODE_WRITE if ready else MODE_LIVE_CODING_PLAN
        if mode != MODE_SHORT:
            return mode
        return MODE_SHORT
    if screen and screen.content_kind == "text":
        mode = detect_response_mode(screen.text)
        if mode == MODE_ARCHITECTURE:
            return mode
        if is_live_coding_task(screen.text):
            ready = any(
                is_ready_to_answer(e.text)
                for e in transcript.entries
                if e.speaker in ("you", "them") and time.time() - e.timestamp < 300
            )
            return MODE_CODE_WRITE if ready else MODE_LIVE_CODING_PLAN
    block = transcript.aggregated_speech_text()
    if block:
        mode = detect_response_mode(block)
        if mode in (MODE_ARCHITECTURE, MODE_THEORY):
            # Не даём агрегату theory/architecture перебить свежий короткий вопрос без этих маркеров.
            if latest:
                latest_mode = detect_response_mode(latest.text)
                if latest_mode == MODE_SHORT and not is_architecture_task(latest.text):
                    return MODE_SHORT
            return mode
    if latest:
        return detect_response_mode(latest.text)
    return MODE_SHORT


def response_mode_instruction(
    mode: str,
    *,
    has_screen_code: bool = False,
) -> str | None:
    if mode == MODE_CHEAT_SHEET:
        return (
            "Режим шпаргалки для live-coding — НЕ полная реализация. "
            "Дай: 1) структуру файлов/модулей одной фразой; "
            "2) сигнатуры функций и типов в одном ```typescript``` (или ```javascript```) блоке; "
            "3) ключевые шаги алгоритма устно (~30 секунд). "
            "Пользователь пишет код сам на демонстрации."
        )
    if mode == MODE_ARCHITECTURE:
        return (
            "Задача: спроектировать архитектуру / жизненный цикл системы. "
            "Ответь устно, связным текстом (~30–45 секунд речи): опиши state machine или этапы, "
            "роли клиента и сервера, как синхронизируется статус. "
            "Пройди по пунктам условия с экрана или из речи. "
            "Код не нужен, если явно не просили — не уходи в Prisma/SQL/TypeScript boilerplate."
        )
    if mode == MODE_LIVE_CODING_PLAN:
        return (
            "Задача live-coding на экране — пока только подготовка. "
            "Дай короткий план устно (~20–30 секунд): структура файлов, ключевые функции, "
            "как закрыть каждый пункт ТЗ с экрана. Код не пиши — его попросят на демонстрации."
        )
    if mode == MODE_LINE_BY_LINE:
        return (
            "Формат: построчный разбор кода. Для каждой значимой строки — что она делает (коротко по-русски). "
            "Используй markdown: фрагменты кода в ```блоках``` с правильными отступами или строки в `backticks`. "
            "Не ограничивайся общим описанием — пройди по коду. Пояснения по-русски."
        )
    if mode == MODE_CODE_FIX:
        return (
            "Задача: найти место в коде и/или исправить ошибку. "
            "Синтаксическая ошибка — код не парсится; логическая/runtime — неверные аргументы, типы, деструктуризация, undefined. "
            "Не путай их и не выдумывай синтаксическую ошибку, если код валиден. "
            "Если вопрос «где / что поправить» и в заметках или на экране есть путь файла и номер строки — "
            "укажи их; не выдумывай строки. "
            "Структура: 1) где и в чём суть — 1–2 предложения (+ файл:строка); "
            "2) при правке — код в markdown ```язык``` с отступами; "
            "3) что изменить — 1–2 предложения. "
            + ("Опирайся на блок Экран в транскрипте (OCR может искажать =>, пробелы)." if has_screen_code else "")
        )
    if mode == MODE_COMPACT_TYPE:
        return (
            "Задача — только определение типа (TypeScript utility type). "
            "Дай один блок ```typescript``` с `type` или `interface` — ровно то, что просят. "
            "Без классов, функций, примеров использования, localStorage и лишнего кода. "
            "Пользователь вставит это в онлайн-редактор как есть. "
            "Краткое пояснение — 1–2 предложения после кода."
        )
    if mode == MODE_THEORY:
        return (
            "Теоретический вопрос — ответь устно, связным текстом (~15–30 секунд речи, 2–4 предложения). "
            "Объясни концепцию своими словами, без markdown-кода и без списков. "
            "Термины можно в `backticks`, но не пиши блоки ``` с реализацией. "
            "Не читай лекцию — один фокус."
        )
    if mode == MODE_CODE_WRITE:
        return (
            "Задача: написать код или SQL. Сначала дай полный рабочий артефакт в markdown-блоке "
            "(```sql / ```typescript / ```javascript — что уместно) — один или несколько закрытых блоков, "
            "без обрыва на полуслове. Не ограничивайся устным описанием, если явно просят набросать/написать "
            "SQL, запрос, функцию или код — блок кода обязателен. "
            "Краткое пояснение по-русски — 2–4 предложения после кода. "
            "Закрой только то, что явно просят в актуальном условии (экран или последний вопрос) — "
            "не добавляй код из прошлых задач сессии."
        )
    if mode == MODE_CODE_EXPLAIN:
        return (
            "Объясни, как работает код — сжато (~30–45 секунд), не мини-лекцию. "
            "Сначала общая идея (1–2 предложения), затем только ключевые детали. "
            "Если в заметках есть файл и строка — назови их. "
            "Используй ```блоки кода``` для фрагментов. Пояснения по-русски. "
            "Развёрнутый разбор — только если явно попросили подробнее."
            + (" Код бери из блока Экран." if has_screen_code else "")
        )
    if mode == MODE_EXPANDED:
        return (
            "Расширенный ответ по явной просьбе: больше деталей и контекста, но живой разговорный тон. "
            "Можно ~45–90 секунд речи. Если уместен код — в markdown ```блоках```."
        )
    return None


def response_format_suffix(mode: str) -> str:
    if mode in (MODE_ARCHITECTURE, MODE_LIVE_CODING_PLAN, MODE_THEORY):
        return (
            "\n\nОтветь по-русски, связным текстом, как объясняешь коллеге на созвоне. "
            "Без markdown-кода и без нумерованных списков — этапы вплетай в речь."
        )
    if mode == MODE_COMPACT_TYPE:
        return (
            "\n\nОтветь по-русски. Код — один markdown-блок ```typescript``` только с определением типа. "
            "Без дополнительных блоков кода."
        )
    if mode == MODE_CHEAT_SHEET:
        return (
            "\n\nОтветь по-русски. Максимум один ```typescript``` / ```javascript``` блок — только сигнатуры и типы. "
            "Без полной реализации функций."
        )
    if mode in (MODE_CODE_WRITE, MODE_CODE_FIX, MODE_LINE_BY_LINE, MODE_CODE_EXPLAIN, MODE_EXPANDED):
        return (
            "\n\nОтветь по-русски. Код — только в markdown-блоках ``` с указанием языка "
            "(javascript, python, typescript и т.д.) и с правильными отступами. "
            "Пояснения — связным текстом."
        )
    return (
        "\n\nОтветь по-русски, связным текстом, как будто говоришь вслух. "
        "Коротко: 2–4 предложения (~15–30 секунд). Без списков, заголовков и вступлений — "
        "если только вопрос не про код. Не разворачивай без просьбы."
    )
