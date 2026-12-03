"""Detect when the other party returns to a previously discussed question."""

from __future__ import annotations

import re

from core.stt.filters import normalize_text

_REVISIT_PHRASES = (
    "вернёмся",
    "вернемся",
    "давайте верн",
    "как мы говорили",
    "как я говорил",
    "ещё раз про",
    "еще раз про",
    "снова про",
    "повторим",
    "вернуться к",
    "going back",
    "back to",
    "as we discussed",
    "earlier you",
    "you mentioned",
)

_STOP_WORDS = frozenset({
    "что", "как", "это", "в", "на", "и", "а", "the", "is", "are", "a", "an",
    "to", "of", "for", "you", "me", "we", "do", "does", "did", "can", "could",
    "расскажи", "расскажите", "объясни", "объясните", "please", "about",
})


def _keywords(text: str) -> set[str]:
    norm = normalize_text(text)
    words = {w for w in re.split(r"\s+", norm) if len(w) > 2 and w not in _STOP_WORDS}
    return words


def question_similarity(a: str, b: str) -> float:
    wa, wb = _keywords(a), _keywords(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


def is_revisit_phrase(text: str) -> bool:
    t = text.strip().lower()
    return any(p in t for p in _REVISIT_PHRASES)


def is_same_question(current: str, previous: str, *, threshold: float = 0.58) -> bool:
    if not current or not previous:
        return False
    if normalize_text(current) == normalize_text(previous):
        return True
    sim = question_similarity(current, previous)
    if sim >= threshold:
        return True
    if is_revisit_phrase(current) and sim >= 0.28:
        return True
    # Subset: shorter question is mostly contained in longer
    nc, np = normalize_text(current), normalize_text(previous)
    if len(nc) > 12 and (nc in np or np in nc):
        return True
    return False
