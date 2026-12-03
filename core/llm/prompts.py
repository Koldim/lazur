"""System prompt builder from profiles and context files."""

from __future__ import annotations

import re

import yaml

from core.config import normalize_mode, settings

RUSSIAN_ONLY_RULE = """## Язык ответа
ВСЕГДА отвечай только на русском языке — даже если вопрос, транскрипт или код на английском.
Термины, имена переменных, API и фрагменты кода оставляй в оригинале; все пояснения — по-русски.
Не переключайся на английский в тексте ответа."""

HUMAN_SPEECH_RULE = """## Стиль: живой разговор
Это текст, который человек произнесёт вслух на созвоне — не отчёт, не конспект, не шпаргалка от ChatGPT.

Пиши так:
- Сразу по сути. Без вступлений вроде «вот структурированный ответ», «ниже разбор», «можно произнести за N секунд».
- Связным текстом: **2–4 коротких предложения**. Говори, как объясняешь коллеге у доски — просто и по-человечески.
- Длина по умолчанию: **~15–30 секунд речи (примерно 35–70 слов)**. Простой вопрос — ещё короче (1–2 предложения).
- **Не разворачивай** ответ в мини-лекцию: один фокус, без «а ещё», без второго уровня деталей.
- Подробности и расширение — **только** если в user-сообщении явно просят подробнее / расширеннее / детальнее.
- **Исключение — задачи с кодом** (написать решение, исправить баг, построчный разбор, подробное объяснение): следуй инструкции в user-сообщении. Там можно и нужно давать код в markdown ```блоках``` с отступами и структурированный разбор.
- Если просят **привести/написать пример кода** — дай код в markdown-блоках; пояснение коротко по-русски.
- Уместны живые связки: «по сути», «то есть», «в общем», «ну» — но без перебора.
- Если просят рассказать, как это было на практике — опирайся на профиль, не выдумывай факты.
- Технические: объясняй своими словами; имена из кода вставляй в фразу, не перечисляй API-справочником.

Не пиши так:
- Нумерованные списки с подзаголовками («1. Назначение», «2. Безопасность», «Trade-offs»).
- Markdown: **жирный**, заголовки, буллеты — если только вопрос не требует явно перечислить 2–3 пункта.
- Шаблонные блоки: «Логика работы», «Замечания по улучшению», «Валидация» как отдельные секции.
- Длинные ответы из 4+ пунктов или «энциклопедию» по теме, если вопрос простой."""

def load_profile(mode: str | None = None) -> dict:
    mode = normalize_mode(mode or settings.mode)
    path = settings.profiles_dir / f"{mode}.yaml"
    if not path.exists():
        return {"system_prompt": "Ты полезный ассистент. Отвечай только на русском языке.", "temperature": 0.3}
    with open(path) as f:
        return yaml.safe_load(f) or {}


def load_prompt_file(relative_path: str) -> str:
    path = settings.context_dir / relative_path
    if path.exists():
        return path.read_text().strip()
    return ""


def _read_context_file(path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()


def load_user_context() -> str:
    """Profile and optional notes for personalized answers."""
    parts: list[str] = []

    profile_text = _read_context_file(settings.context_dir / "profile.md")
    if profile_text:
        parts.append(f"## Профиль\n{profile_text}")

    notes_dir = settings.context_dir / "cases"
    if notes_dir.is_dir():
        note_blocks: list[str] = []
        for path in sorted(notes_dir.glob("*.md")):
            if path.name.startswith("_"):
                continue
            text = _read_context_file(path)
            if text:
                title = path.stem.replace("-", " ").replace("_", " ").title()
                note_blocks.append(f"### {title}\n{text}")
        if note_blocks:
            parts.append("## Заметки\n" + "\n\n".join(note_blocks))

    return "\n\n".join(parts)


def build_system_prompt(mode: str | None = None) -> str:
    profile = load_profile(mode)
    if prompt_file := profile.get("prompt_file"):
        prompt = load_prompt_file(prompt_file)
    else:
        prompt = profile.get("system_prompt", "").strip()

    parts = [prompt, RUSSIAN_ONLY_RULE, HUMAN_SPEECH_RULE]
    user_context = load_user_context()
    if user_context:
        parts.append(
            "\nДанные пользователя — опирайся на них при ответах, "
            "не выдумывай факты, которых нет в контексте:\n"
            + user_context
        )

    return "\n".join(p for p in parts if p)


def describe_prompt_context(mode: str | None = None) -> dict:
    """What goes into the LLM system message (for UI/debug)."""
    mode = normalize_mode(mode or settings.mode)
    profile = load_profile(mode)
    root = settings.context_dir

    profile_text = _read_context_file(root / "profile.md")

    note_files: list[str] = []
    notes_dir = root / "cases"
    if notes_dir.is_dir():
        for path in sorted(notes_dir.glob("*.md")):
            if path.name.startswith("_"):
                continue
            if _read_context_file(path):
                note_files.append(path.name)

    prompt_file = profile.get("prompt_file", "")
    prompt_text = load_prompt_file(prompt_file) if prompt_file else profile.get("system_prompt", "")
    system = build_system_prompt(mode)

    return {
        "mode": mode,
        "system_chars": len(system),
        "prompt_file": prompt_file or None,
        "prompt_chars": len(prompt_text.strip()),
        "profile_chars": len(profile_text),
        "case_count": len(note_files),
        "case_files": note_files,
        "included_in_llm": {
            "prompt": bool(prompt_text.strip()),
            "profile": bool(profile_text),
            "cases": len(note_files) > 0,
        },
    }


def get_temperature(mode: str | None = None) -> float:
    profile = load_profile(mode)
    return float(profile.get("temperature", settings.temperature))


def get_generate_instruction(mode: str | None = None) -> str:
    profile = load_profile(mode)
    return profile.get(
        "generate_instruction",
        "Помоги пользователю на основе транскрипта. Ответь по-русски, связным текстом, как будто говоришь вслух.",
    ).strip()


def profile_auto_generate(mode: str | None = None) -> bool:
    profile = load_profile(mode)
    if "auto_generate" in profile:
        return bool(profile["auto_generate"])
    return settings.auto_generate


def profile_question_detection(mode: str | None = None) -> bool:
    profile = load_profile(mode)
    if "question_detection" in profile:
        return bool(profile["question_detection"])
    return settings.question_detection


_QUESTION_PHRASES = (
    r"\bчто такое\b",
    r"\bчем отлича",
    r"\bкак работает\b",
    r"\bзачем нуж",
    r"\bдля чего\b",
    r"\bнасколько\b",
    r"\bможет ли\b",
    r"\bможно ли\b",
    r"\bвыполн",
    r"\bоцени(?:те)?\b",
    r"\bкакой (?:у тебя|у вас|твой|ваш)\b",
    r"\bwhat is\b",
    r"\bhow does\b",
    r"\bhow (?:good|well|experienced)\b",
    r"\bhow much experience\b",
    r"\btell me about\b",
)

_QUESTION_STARTERS = (
    "tell me", "describe", "explain", "what", "how", "why",
    "when", "where", "who", "can you", "could you", "would you",
    "have you", "do you", "did you", "walk me", "give me",
    "расскажи", "опиши", "объясни", "что", "как", "почему",
    "когда", "где", "кто", "можете", "можешь", "расскажите",
    "приведи", "приведите", "покажи", "покажите", "напиши", "напишите",
    "давайте", "насколько", "оцени", "оцените", "please",
    "может ли", "можно ли",
)


def is_question(text: str) -> bool:
    from core.llm.focus import is_follow_up, is_implicit_question

    text = text.strip().lower()
    if not text:
        return False
    if is_follow_up(text):
        return True
    if is_implicit_question(text):
        return True
    if "?" in text:
        return True
    if any(text.startswith(s) for s in _QUESTION_STARTERS):
        return True
    if any(re.search(p, text) for p in _QUESTION_PHRASES):
        return True
    for s in _QUESTION_STARTERS:
        if re.search(rf"(^|[\s,;]){re.escape(s)}", text):
            if s == "что" and re.search(r"(^|[\s,;])то\s+что\b", text):
                continue
            return True
    return False
