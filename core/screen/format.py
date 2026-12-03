"""Detect and format screen OCR text (especially code) for UI and LLM."""

from __future__ import annotations

import re
from dataclasses import dataclass

from core.screen.ocr_cleanup import clean_ocr_code, repair_missing_braces_by_indent

CODE_MARKERS = re.compile(
    r"(?:^|[\s;{}()])(?:function|const|let|var|class|import|export|async|await|def |return |if\s*\(|for\s*\(|while\s*\(|switch\s*\(|try\s*\{|catch\s*\(|=>|public |private |static |void |int |string |interface |type )",
    re.MULTILINE,
)

LANG_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("typescript", re.compile(r"\b(interface|type)\s+\w|:\s*(string|number|boolean|void)\b|import\s+type\b")),
    ("javascript", re.compile(r"\b(const|let|function|=>|console\.)\b")),
    ("python", re.compile(r"^\s*(def |class |import |from .+ import |elif |except )", re.MULTILINE)),
    ("java", re.compile(r"\b(public|private|protected)\s+(static\s+)?(class|void|int|String)\b")),
    ("go", re.compile(r"^\s*func\s+\w|^\s*package\s+\w", re.MULTILINE)),
    ("rust", re.compile(r"\b(fn|let mut|impl|pub struct|use crate::)\b")),
    ("sql", re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE|FROM|WHERE|JOIN)\b", re.IGNORECASE)),
    ("html", re.compile(r"<\/?[a-z][\w-]*", re.IGNORECASE)),
    ("css", re.compile(r"[.#][\w-]+\s*\{|@media\b")),
    ("shell", re.compile(r"^\s*(#!/|sudo |npm |yarn |git |docker )\b", re.MULTILINE)),
]


@dataclass(frozen=True)
class ScreenContent:
    display_text: str
    llm_text: str
    content_kind: str  # "text" | "code"
    language: str | None = None


def detect_language(text: str) -> str | None:
    for lang, pattern in LANG_PATTERNS:
        if pattern.search(text):
            return lang
    if "{" in text and "}" in text and ";" in text:
        return "javascript"
    return None


def looks_like_code(text: str) -> bool:
    stripped = text.strip()
    if len(stripped) < 4:
        return False

    lines = [ln for ln in stripped.splitlines() if ln.strip()]
    if not lines:
        return False

    marker_hits = sum(1 for ln in lines if CODE_MARKERS.search(ln))
    brace_lines = sum(1 for ln in lines if re.search(r"[{}();]", ln))
    comment_lines = sum(
        1 for ln in lines if ln.strip().startswith(("//", "#", "/*", "*", "--"))
    )

    if marker_hits >= 1 and brace_lines >= 1:
        return True
    if len(lines) >= 2 and (marker_hits + brace_lines + comment_lines) >= max(2, len(lines) // 3):
        return True
    if stripped.count("\n") >= 2 and brace_lines >= 2:
        return True

    return False


def prepare_screen_content(raw: str) -> ScreenContent:
    text = raw.strip()
    if not text:
        return ScreenContent("", "", "text", None)

    language = detect_language(text) if looks_like_code(text) else None
    if language or looks_like_code(text):
        text = clean_ocr_code(text, language=language)
        text = repair_missing_braces_by_indent(text)

    if not looks_like_code(text):
        return ScreenContent(text, text, "text", None)

    language = detect_language(text) or language
    fence = language or ""
    llm_text = f"```{fence}\n{text}\n```"
    return ScreenContent(
        display_text=text,
        llm_text=llm_text,
        content_kind="code",
        language=language,
    )
