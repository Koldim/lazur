"""Fix common Vision OCR mistakes in source code."""

from __future__ import annotations

import ast
import re

_ARROW_RE = re.compile(r"[→⇒−–]")
_DOT_SPACE_RE = re.compile(r"\.\s+([a-z_]\w*)", re.IGNORECASE)
_BRACKET_SPACE_RE = re.compile(r"(\w)\s+\[")
_PIPE_SLICE_RE = re.compile(r"(\w)\s*\|\s*(\d+:\])")
_PIPE_INDEX_RE = re.compile(r"(\w)\s*\|\s*(\d+)")
_RETURN_DASH_RE = re.compile(r"\)\s*-\s*None\b")
_ARROW_FN_EQ_RE = re.compile(r"\)\s*=\s*\{")
_ARROW_SPLIT_RE = re.compile(r"=\s*>")
_METHOD_CALL_DASH_RE = re.compile(r"\)\s*-\s*([a-z_]\w*)(\(\))?", re.IGNORECASE)
_DESTRUCT_SPACE_RE = re.compile(r"\(\s+\{")
_WINDOW_CHROME_RE = re.compile(r"^[•●○◦·\s…]+$")
_STARTSWITH_EXTRA_QUOTE_RE = re.compile(
    r"""\.startswith\(\s*["']'([^"']+)["']\s*\)""",
)
_LEADING_QUOTE_IF_LINE_RE = re.compile(
    r"""^\s*'(\w+)\.\s*startswith\(([^)]+)\)\s*:""",
    re.MULTILINE,
)
_ASSIGN_UNDERSCORE_RE = re.compile(r"(\w)\s*=\s*(_\w)")
_NAME_UNDERSCORE_STARTSWITH_RE = re.compile(
    r"""name\.\s*startswith\(\s*["']\s+["']\s*\)""",
    re.IGNORECASE,
)
# OCR: { misread as €, l as (, "'a'" as "a", [1, 21): as [1, 2]):
_STRAY_EURO_BRACE_RE = re.compile(r"^€\s*", re.MULTILINE)
_DICT_L_PAREN_RE = re.compile(r"\{l\"", re.IGNORECASE)
_DOUBLE_WRAPPED_STRING_RE = re.compile(r"""'\s*'([^'"]+)'\s*'""")
_LIST_BRACKET_DIGIT_RE = re.compile(r",\s*(\d)(\d)\)\s*:")
_BRACE_SPACE_PAREN_RE = re.compile(r"\{\s+\(")
_PIPE_EMPTY_LIST_RE = re.compile(r"=\s*\|\]")
_SPACE_BEFORE_PAREN_RE = re.compile(r"(\w)\s+\(")


def _collapse_code_blank_lines(text: str) -> str:
    lines = text.splitlines()
    if len(lines) > 40:
        return re.sub(r"\n{3,}", "\n\n", text).strip()
    return "\n".join(ln for ln in lines if ln.strip())


def normalize_indentation(text: str) -> str:
    lines = text.splitlines()
    indents = [len(ln) - len(ln.lstrip()) for ln in lines if ln.strip()]
    if not indents:
        return text

    min_pos = min(i for i in indents if i > 0) if any(i > 0 for i in indents) else 4
    min_pos = max(min_pos, 1)

    out: list[str] = []
    for ln in lines:
        stripped = ln.strip()
        if not stripped:
            continue
        curr = len(ln) - len(ln.lstrip())
        level = round(curr / min_pos)
        out.append("    " * level + stripped)
    return "\n".join(out)


def _reindent_python(text: str) -> str:
    """Rebuild indentation from block structure when OCR bbox indents are wrong."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return text

    out: list[str] = []
    indent = 0
    for ln in lines:
        if ln.startswith(("elif ", "else:", "except", "finally:")):
            indent = max(0, indent - 1)

        out.append("    " * indent + ln)

        if ln.endswith(":"):
            indent += 1
        elif ln.startswith(("return ", "raise ", "break", "continue", "pass")):
            indent = max(0, indent - 1)

    return "\n".join(out)


def strip_window_chrome(text: str) -> str:
    lines: list[str] = []
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            lines.append(ln)
            continue
        if _WINDOW_CHROME_RE.match(s):
            continue
        lines.append(ln)
    return "\n".join(lines).strip()


def _brace_imbalance(text: str) -> int:
    """Positive = unclosed `{`, negative = extra `}`."""
    return text.count("{") - text.count("}")


def repair_missing_braces_by_indent(text: str) -> str:
    """Insert missing `}` when OCR drops a lone closing brace line."""
    if _brace_imbalance(text) <= 0:
        return text

    lines = text.splitlines()
    result: list[str] = []
    depth = 0

    for ln in lines:
        stripped = ln.strip()
        if not stripped:
            result.append(ln)
            continue

        indent = len(ln) - len(ln.lstrip())
        if indent == 0 and depth > 0 and not stripped.startswith(("}", ")", "]", "else", "elif", "catch", "finally")):
            while depth > 0:
                result.append("}")
                depth -= 1

        result.append(ln)
        depth += stripped.count("{") - stripped.count("}")
        depth = max(0, depth)

    while depth > 0:
        result.append("}")
        depth -= 1

    return "\n".join(result)


def _join_scattered_code_lines(text: str) -> str:
    """Single-line snippets are often split across OCR lines."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) <= 1:
        return text
    if any(ln.startswith(("def ", "class ", "import ", "from ")) for ln in lines):
        return "\n".join(lines)
    joined = " ".join(lines)
    if len(joined) <= 240 and re.search(r"[{}()[\];:=]", joined):
        return joined
    return text


def reformat_squashed_python(text: str) -> str:
    """Restore newlines when OCR flattens a short Python snippet into one line."""
    t = text.strip()
    if not t or "\n" in t or "def " not in t:
        return text

    m = re.match(r"(def\s+\w+\([^)]*\)\s*:)\s*(.+)", t, re.DOTALL)
    if not m:
        return text

    header, rest = m.group(1), m.group(2).strip()
    chunks = re.split(r"\s+(?=return\b|print\s*\()", rest)
    out = [header]
    for chunk in chunks:
        chunk = chunk.strip()
        if not chunk:
            continue
        if chunk.startswith("print"):
            if out and out[-1] != "":
                out.append("")
            out.append(chunk)
        else:
            out.append("    " + chunk)
    return "\n".join(out)


def _fix_method_call_dash(match: re.Match[str]) -> str:
    name = match.group(1)
    parens = match.group(2) or "()"
    return f").{name}{parens}"


def fix_ocr_code_artifacts(text: str) -> str:
    text = _join_scattered_code_lines(text)
    text = _STRAY_EURO_BRACE_RE.sub("{", text)
    text = _DICT_L_PAREN_RE.sub('{("', text)
    text = _DOUBLE_WRAPPED_STRING_RE.sub(r'"\1"', text)
    text = re.sub(r'\(\s*"\'([^"]+)"', r'("\1"', text)
    text = re.sub(r"\(\s*'\"([^'\"]+)\"'", r'("\1"', text)
    text = _LIST_BRACKET_DIGIT_RE.sub(r", \1]):", text)
    text = _BRACE_SPACE_PAREN_RE.sub("{(", text)
    text = _PIPE_EMPTY_LIST_RE.sub("=[]", text)
    text = re.sub(r"\[\s*\|", "[", text)
    text = _SPACE_BEFORE_PAREN_RE.sub(r"\1(", text)
    text = _ARROW_RE.sub("->", text)
    text = _RETURN_DASH_RE.sub(") -> None", text)
    text = _PIPE_SLICE_RE.sub(r"\1[\2", text)
    text = _PIPE_INDEX_RE.sub(r"\1[\2", text)
    text = _DOT_SPACE_RE.sub(r".\1", text)
    text = _BRACKET_SPACE_RE.sub(r"\1[", text)
    text = _ARROW_SPLIT_RE.sub("=>", text)
    text = _METHOD_CALL_DASH_RE.sub(_fix_method_call_dash, text)
    text = _ARROW_FN_EQ_RE.sub(") => {", text)
    text = _DESTRUCT_SPACE_RE.sub("({", text)
    text = _STARTSWITH_EXTRA_QUOTE_RE.sub(r'.startswith("\1")', text)
    text = _LEADING_QUOTE_IF_LINE_RE.sub(r"if \1.startswith(\2):", text)
    text = _ASSIGN_UNDERSCORE_RE.sub(r"\1 = \2", text)
    text = _NAME_UNDERSCORE_STARTSWITH_RE.sub('name.startswith("_")', text)
    return text


def _looks_python(text: str) -> bool:
    return bool(re.search(r"(?:^|\s)(def |class |import |elif |raise )", text, re.MULTILINE))


def _python_parseable(text: str) -> bool:
    try:
        ast.parse(text)
        return True
    except SyntaxError:
        return False


def _fix_python_slices(text: str) -> str:
    # doc_id[5: ] / doc_id[ 5:]
    return re.sub(r"(\w)\[\s*(\d+)\s*:\s*\]", r"\1[\2:]", text)


def clean_ocr_code(text: str, language: str | None = None) -> str:
    if not text.strip():
        return text

    text = strip_window_chrome(text)
    text = _collapse_code_blank_lines(text)
    text = fix_ocr_code_artifacts(text)
    text = reformat_squashed_python(text)
    text = normalize_indentation(text)
    text = repair_missing_braces_by_indent(text)

    lang = language or ("python" if _looks_python(text) else None)
    if lang == "python":
        text = _fix_python_slices(text)
        if not _python_parseable(text):
            text2 = re.sub(
                r"""\.startswith\(\s*["']\s+["']\s*\)""",
                '.startswith("_")',
                text,
            )
            text2 = normalize_indentation(fix_ocr_code_artifacts(text2))
            if _python_parseable(text2):
                return text2.strip()
            text3 = _reindent_python(fix_ocr_code_artifacts(text2))
            if _python_parseable(text3):
                return text3.strip()

    return text.strip()


def _expression_parseable(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    try:
        ast.parse(stripped, mode="eval")
        return True
    except SyntaxError:
        return False


def looks_like_prose_task(text: str) -> bool:
    """Numbered requirements / design brief — not source code."""
    t = text.strip()
    if not t or len(t) < 20:
        return False
    lower = t.lower()
    prose_markers = (
        "спроектир",
        "архитектур",
        "жизненный цикл",
        "условие",
        "требован",
        "учесть",
        "подтвержд",
        "транзакц",
        "design",
        "lifecycle",
    )
    if not any(m in lower for m in prose_markers):
        return False
    if re.search(r"(?:^|\n)\s*\d+[\.\)]\s", t):
        return True
    if re.search(r"(?:^|\n)\s*[-•]\s", t):
        return True
    return len(t) > 80 and not re.search(r"\b(def |function |class |import )", t)


def ocr_text_looks_truncated(text: str) -> bool:
    """Heuristic: OCR likely missed the bottom of the capture."""
    t = text.strip()
    if not t:
        return False
    last_line = t.splitlines()[-1].strip()
    if not last_line:
        return False
    if re.search(r"\d+[\.\)]\s*$", last_line):
        return True
    if re.search(r",\s*$", last_line):
        return True
    if re.search(r"\b(на|отправка|подпис|подтвержд|блокчейн|и|или|а|the|to|on)\s*$", last_line, re.I):
        return True
    if len(last_line) > 12 and last_line[-1].isalnum() and last_line[-1].lower() not in ".)»\"'":
        return True
    return False


def score_ocr_prose_quality(text: str) -> int:
    if not text.strip():
        return -10_000
    score = len(text)
    if re.search(r"(?:^|\n)\s*\d+[\.\)]\s", text):
        score += 200
    if looks_like_prose_task(text):
        score += 150
    if ocr_text_looks_truncated(text):
        score -= 80
    return score


def score_ocr_code_quality(text: str) -> int:
    """Higher is better — pick between OCR modes after cleanup."""
    if not text.strip():
        return -10_000

    score = 0
    penalties = [
        (r"\)\s*=\s*\{", 45),
        (r"\.\s+\w", 8),
        (r"\|\d", 12),
        (r"→", 6),
        (r"\)\s*-\s*None", 8),
        (r"""\.startswith\(\s*["']'""", 10),
        (r"""^\s*'\w+\.""", 12),
        (r"""\.startswith\(\s*["']\s+["']\)""", 15),
        (r",\s*\d\d\)\s*:", 20),
        (r"\{l\"", 18),
        (r"""'\s*'[^'"]+'\s*'""", 12),
        (r'\(\s*"\'', 25),
        (r"=\s*\|\]", 30),
        (r"(\w)\s+\(", 6),
    ]
    for pattern, weight in penalties:
        score -= len(re.findall(pattern, text, re.MULTILINE)) * weight

    bonuses = [
        (r"=>", 12),
        (r"\bif\b", 2),
        (r"->", 3),
        (r"\bdef\b", 3),
        (r"\braise\b", 1),
    ]
    for pattern, weight in bonuses:
        score += len(re.findall(pattern, text)) * weight

    imbalance = _brace_imbalance(text)
    if imbalance > 0:
        score -= imbalance * 40
    elif imbalance < 0:
        score -= abs(imbalance) * 30

    if _looks_python(text) and _python_parseable(text):
        score += 80
    if _expression_parseable(text):
        score += 120
    if "\n" in text and re.search(r"^\s*def ", text, re.MULTILINE):
        score += 40

    return score
