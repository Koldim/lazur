"""Session-scoped AI answer history."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from core.llm.revisit import is_same_question


@dataclass
class ResponseRecord:
    id: int
    text: str
    question: str
    elapsed_ms: int
    reused: bool = False
    timestamp: float = field(default_factory=time.time)
    question_speaker: str = ""
    question_label: str = ""
    question_timestamp: float = 0.0
    matched_question: str = ""


class ResponseHistory:
    def __init__(self) -> None:
        self._items: list[ResponseRecord] = []
        self._next_id = 1

    def clear(self) -> None:
        self._items.clear()

    @property
    def items(self) -> list[ResponseRecord]:
        return list(self._items)

    def add(
        self,
        text: str,
        question: str,
        elapsed_ms: int,
        *,
        reused: bool = False,
        question_speaker: str = "",
        question_label: str = "",
        question_timestamp: float = 0.0,
        matched_question: str = "",
    ) -> ResponseRecord:
        record = ResponseRecord(
            id=self._next_id,
            text=text,
            question=question.strip(),
            elapsed_ms=elapsed_ms,
            reused=reused,
            question_speaker=question_speaker,
            question_label=question_label,
            question_timestamp=question_timestamp or time.time(),
            matched_question=matched_question.strip(),
        )
        self._next_id += 1
        self._items.append(record)
        return record

    def find_similar(
        self,
        question: str,
        *,
        require_them: bool = False,
    ) -> tuple[int, ResponseRecord] | None:
        if not question.strip():
            return None
        best_idx = -1
        best_score = 0.0
        for i, record in enumerate(self._items):
            if not record.question:
                continue
            if require_them and record.question_speaker != "them":
                continue
            if is_same_question(question, record.question):
                from core.llm.revisit import question_similarity

                score = question_similarity(question, record.question)
                if score > best_score or best_idx < 0:
                    best_score = score
                    best_idx = i
        if best_idx < 0:
            return None
        return best_idx, self._items[best_idx]
