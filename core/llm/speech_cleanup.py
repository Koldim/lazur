"""Fix common STT mistakes when speech mentions code."""

from __future__ import annotations

import re

# D() - hello() / D() - hello — STT often hears dot as dash
_METHOD_CALL_DASH_RE = re.compile(r"\)\s*-\s*([a-z_]\w*)(\(\))?", re.IGNORECASE)


def _fix_method_call_dash(match: re.Match[str]) -> str:
    name = match.group(1)
    parens = match.group(2) or "()"
    return f").{name}{parens}"
# D - hello() when parens omitted in speech
_NAME_METHOD_DASH_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9_]*)\s*-\s*([a-z_]\w*\s*\()",
)


def fix_speech_code_artifacts(text: str) -> str:
    if not text or not text.strip():
        return text
    text = _METHOD_CALL_DASH_RE.sub(_fix_method_call_dash, text)
    text = _NAME_METHOD_DASH_RE.sub(r"\1.\2", text)
    return text
