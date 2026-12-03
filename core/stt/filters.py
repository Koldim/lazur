"""Filter Whisper hallucinations and low-quality segments."""

from __future__ import annotations

import re
from collections import Counter

import numpy as np

from core.audio.vad import SpeechSegment

# Always junk, regardless of audio level.
_ALWAYS_JUNK = frozenset({
    "thanks for watching",
    "thank you for watching",
    "subscribe",
    "subtitles",
    "subtitle",
    "caption",
    "captions",
    "music",
    "applause",
    "laughter",
})

# Whisper junk on system-audio / Telemost silence (always drop on [them]).
_THEM_AUDIO_JUNK = frozenset({
    "thank you",
    "thanks",
    "you",
    "okay",
    "ok",
    "um",
    "uh",
    "yeah",
    "mm hmm",
    "mm-hmm",
    "hmm",
    "so let's go",
    "i'm going to go ahead and put it in the middle",
    "take that",
})

# Junk when audio is weak (Whisper hallucination on silence/noise).
_WEAK_AUDIO_JUNK = frozenset({
    "thank you",
    "thanks",
    "bye",
    "goodbye",
    "you",
    "okay",
    "ok",
    "hmm",
    "um",
    "uh",
    "yeah",
    "yes",
    "no",
    "the",
    "a",
    "i",
    "it",
    "so",
    "well",
    "right",
    "hello",
    "hi",
    "hey",
    "please",
    "sorry",
    "silence",
})

_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)


def normalize_text(text: str) -> str:
    return _PUNCT_RE.sub("", text.lower()).strip()


def segment_peak(audio: np.ndarray) -> float:
    return float(np.abs(audio).max())


def is_low_energy(segment: SpeechSegment, min_peak: float = 0.012) -> bool:
    return segment_peak(segment.audio) < min_peak


def _is_repetitive(text: str) -> bool:
    """Whisper loop hallucination: same word/phrase repeated many times."""
    words = text.split()
    if len(words) < 8:
        return False

    counts = Counter(w.lower() for w in words)
    _word, top_count = counts.most_common(1)[0]
    if top_count >= 8 and top_count / len(words) >= 0.35:
        return True

    # "врача, врача, врача..." or similar bigram loops
    if len(words) >= 6:
        bigrams = [f"{words[i]} {words[i + 1]}".lower() for i in range(len(words) - 1)]
        bg_counts = Counter(bigrams)
        if bg_counts and bg_counts.most_common(1)[0][1] >= 5:
            return True

    # Long stretch with almost no vocabulary variety
    if len(words) >= 15 and len(counts) <= max(3, len(words) // 6):
        return True

    return False


def is_hallucination(
    text: str,
    segment: SpeechSegment | None = None,
    *,
    speaker: str | None = None,
) -> bool:
    norm = normalize_text(text)
    if not norm:
        return True

    if _is_repetitive(text):
        return True

    if norm in _ALWAYS_JUNK:
        return True

    if speaker == "them" and norm in _THEM_AUDIO_JUNK:
        return True

    peak = segment_peak(segment.audio) if segment else 0.0
    duration = segment.duration_ms if segment else 0.0
    weak = peak < 0.03 or duration < 700

    if weak and norm in _WEAK_AUDIO_JUNK:
        return True

    if weak and len(norm.split()) <= 2:
        return True

    return False
