"""Verarbeitungsstatus für den Chat ohne Kopplung an HTTP oder SSE."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Literal

from pydantic import BaseModel


Stage = Literal[
    "preparation", "pdf_retrieval", "context_evaluation", "web_decision",
    "web_search", "web_ranking", "answer_generation", "source_validation", "persistence",
]
Status = Literal["running", "completed", "skipped", "warning", "failed"]


class ProgressMetadata(BaseModel):
    chunk_count: int | None = None
    context_status: Literal["sufficient", "partial", "insufficient"] | None = None
    hit_count: int | None = None
    source_count: int | None = None
    source_type: Literal["pdf", "web"] | None = None
    reason: Literal[
        "disabled", "unsuitable", "clarification_required", "no_pdf_hits",
        "unavailable", "not_enough_evidence", "retry",
    ] | None = None


class ChatProgress(BaseModel):
    stage: Stage
    status: Status
    message: str
    metadata: ProgressMetadata | None = None


ProgressCallback = Callable[[ChatProgress], None]


def report(
    callback: ProgressCallback | None, stage: Stage, status: Status, message: str,
    **metadata,
) -> None:
    if callback is not None:
        callback(ChatProgress(
            stage=stage, status=status, message=message,
            metadata=ProgressMetadata(**metadata) if metadata else None,
        ))


@contextmanager
def processing(
    callback: ProgressCallback | None, stage: Stage, message: str, *,
    failure: str, recoverable: bool = False, **metadata,
) -> Iterator[None]:
    """Meldet den Beginn und bei einer Exception eine feste, öffentliche Meldung."""
    report(callback, stage, "running", message, **metadata)
    try:
        yield
    except Exception:
        report(callback, stage, "warning" if recoverable else "failed", failure, **metadata)
        raise
