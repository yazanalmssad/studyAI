from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.subject import Subject
from app.services.content_classification_service import classify_for_learning


LEARNING_INSTRUCTION = (
    " Behandle ausschließlich fachliche Lerninhalte. Überspringe Kurstermine, "
    "Abgabefristen, Kontaktdaten, Prüfungsorganisation und Kursverwaltung. "
    "Entscheide anhand des Zusammenhangs. Begriffe wie Prüfung, Organisation, "
    "Termin oder Verwaltung können auch Teil einer fachlichen Erklärung sein."
)
NO_LEARNING_CONTENT = (
    "Keine geeigneten Lerninhalte gefunden. Die verarbeiteten Unterlagen "
    "enthalten möglicherweise nur organisatorische oder unklare Informationen."
)
CLASSIFICATION_UNAVAILABLE = (
    "Die Lerninhalte konnten technisch nicht zuverlässig geprüft werden. "
    "Bitte versuche es später erneut."
)


class ClassificationUnavailableError(RuntimeError):
    """Ohne die ausgefallene Klassifizierung fehlt eine sichere Textgrundlage."""


@dataclass(frozen=True)
class SourceChunk:
    chunk_id: int
    document_id: int
    filename: str
    page: int
    chunk_index: int
    text: str


def _needs_review(chunk: DocumentChunk) -> bool:
    return chunk.content_type == "unknown" or (
        chunk.content_type == "mixed" and chunk.learning_text is None
    )


def _review_pending(db: Session, statement, ids: list[int]) -> bool:
    # Die Metadaten überleben auch eine spätere fehlgeschlagene Generierung.
    # Die eigene Transaktion erhält die Dokumentensperre der Zusammenfassung.
    with Session(db.get_bind()) as cache, cache.begin():
        rows = cache.execute(
            statement.where(DocumentChunk.id.in_(ids)).with_for_update(of=DocumentChunk)
        ).all()
        # Nach dem Warten auf eine parallele Anfrage den aktuellen Stand prüfen.
        pending = [chunk for chunk, _ in rows if _needs_review(chunk)]
        unknown = {c.id: c.text for c in pending if c.content_type == "unknown"}
        mixed = {c.id: c.text for c in pending if c.content_type == "mixed"}
        categories, texts, failed = classify_for_learning(unknown, mixed)
        for chunk in pending:
            if chunk.id in categories:
                chunk.content_type = categories[chunk.id]
            if chunk.id in texts:
                chunk.learning_text = texts[chunk.id]
        return failed


def load_learning_content(
    db: Session,
    user_id: int,
    *,
    document_id: int | None = None,
    subject_id: int | None = None,
) -> list[SourceChunk]:
    """Liefert nur geprüfte Originalabschnitte aus eigenen, fertigen PDFs."""
    if (subject_id is None) == (document_id is None):
        raise ValueError("Genau ein Dokument oder Fach auswählen.")

    statement = (
        select(DocumentChunk, Document.filename)
        .options(defer(DocumentChunk.embedding))
        .join(Document, DocumentChunk.document_id == Document.id)
        .join(Subject, Document.subject_id == Subject.id)
        .where(
            Subject.user_id == user_id,
            Document.processing_status == "completed",
            DocumentChunk.content_type != "organizational",
        )
    )
    if subject_id is not None:
        statement = statement.where(Document.subject_id == subject_id).order_by(Document.id)
    else:
        statement = statement.where(DocumentChunk.document_id == document_id)
    statement = statement.order_by(DocumentChunk.chunk_index, DocumentChunk.id)
    rows = db.execute(statement).all()
    ids = [c.id for c, _ in rows if c.text.strip() and _needs_review(c)]
    failed = False
    if ids:
        failed = _review_pending(db, statement, ids)
        rows = db.execute(statement.execution_options(populate_existing=True)).all()

    sources = []
    for chunk, filename in rows:
        if chunk.content_type == "educational":
            text = chunk.text
        elif chunk.content_type == "mixed":
            text = chunk.learning_text
        else:
            continue
        if text and text.strip():
            sources.append(SourceChunk(
                chunk_id=chunk.id,
                document_id=chunk.document_id,
                filename=filename,
                page=chunk.page,
                chunk_index=chunk.chunk_index,
                text=text.strip(),
            ))

    if failed and not sources:
        raise ClassificationUnavailableError(CLASSIFICATION_UNAVAILABLE)
    return sources
