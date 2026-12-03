"""Read/write user context files (profile, notes, prompts)."""

from __future__ import annotations

import re
from pathlib import Path

from core.config import settings

DOCUMENTS: dict[str, tuple[str, str]] = {
    "profile": ("profile.md", "Профиль"),
    "prompt_call": ("prompts/call.md", "Промпт: созвон"),
}


def _normalize_case_filename(name: str) -> str:
    name = name.strip()
    if not name:
        name = "novyj-kejs"
    name = re.sub(r"\s+", "-", name)
    name = re.sub(r'[/\\:*?"<>|]', "", name)
    if not name.endswith(".md"):
        name += ".md"
    if ".." in name or "/" in name or "\\" in name:
        raise ValueError("invalid case name")
    return name


def _root() -> Path:
    return settings.context_dir.resolve()


def _safe_path(rel: str) -> Path:
    root = _root()
    path = (root / rel).resolve()
    if root not in path.parents and path != root:
        raise ValueError("path outside context dir")
    return path


def _path_for_id(doc_id: str) -> Path:
    if doc_id.startswith("case:"):
        name = doc_id[5:]
        if not name.endswith(".md") or ".." in name or "/" in name:
            raise ValueError("invalid case id")
        return _safe_path(f"cases/{name}")

    if doc_id not in DOCUMENTS:
        raise ValueError(f"unknown document: {doc_id}")

    return _safe_path(DOCUMENTS[doc_id][0])


def list_documents() -> list[dict]:
    root = _root()
    docs: list[dict] = []

    for doc_id, (rel, label) in DOCUMENTS.items():
        path = root / rel
        docs.append({
            "id": doc_id,
            "label": label,
            "kind": "document",
            "exists": path.exists(),
        })

    cases_dir = root / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)

    for path in sorted(cases_dir.glob("*.md")):
        if path.name.startswith("_"):
            label = "Шаблон заметки" if path.name == "_template.md" else path.stem
        else:
            label = path.stem.replace("-", " ").replace("_", " ").title()
        docs.append({
            "id": f"case:{path.name}",
            "label": label,
            "kind": "case",
            "exists": True,
            "template": path.name.startswith("_"),
        })

    return docs


def read_document(doc_id: str) -> str:
    path = _path_for_id(doc_id)
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def write_document(doc_id: str, content: str) -> None:
    path = _path_for_id(doc_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def create_case(slug: str) -> dict:
    base = _normalize_case_filename(slug)
    stem = Path(base).stem
    filename = base
    path = _safe_path(f"cases/{filename}")
    n = 2
    while path.exists():
        filename = f"{stem}-{n}.md"
        path = _safe_path(f"cases/{filename}")
        n += 1

    template_path = _safe_path("cases/_template.md")
    if template_path.exists():
        body = template_path.read_text(encoding="utf-8")
    else:
        body = (
            "# Заметка\n\n"
            "## Контекст\n\n"
            "## Что важно\n\n"
            "## Как отвечать\n\n"
        )

    path.write_text(body, encoding="utf-8")
    stem = Path(filename).stem
    label = stem.replace("-", " ").replace("_", " ").title()
    return {
        "id": f"case:{filename}",
        "label": label,
        "kind": "case",
        "exists": True,
        "template": False,
    }


def delete_case(doc_id: str) -> None:
    if not doc_id.startswith("case:"):
        raise ValueError("not a case")
    name = doc_id[5:]
    if name.startswith("_"):
        raise ValueError("cannot delete template")
    path = _path_for_id(doc_id)
    if path.exists():
        path.unlink()
