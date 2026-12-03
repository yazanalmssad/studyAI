
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.services.embedding_service import create_embedding


def search_chunks(
    db: Session,
    question: str,
    document_id: int,
    top_k: int = 3,
) -> list[dict]:
    """
    Sucht die relevantesten Textabschnitte in einem PDF.

    Rückgabe: Text, Seitenzahl, Chunk-ID und Distanz.
    """

    # Ungültige Eingaben verhindern.
    if not question.strip():
        raise ValueError("Die Frage darf nicht leer sein.")

    if document_id < 1:
        raise ValueError("Ungültige Dokument-ID.")

    if not 1 <= top_k <= 10:
        raise ValueError("top_k muss zwischen 1 und 10 liegen.")

    # Die Nutzerfrage mit dem Query-Aufgabentyp einbetten.
    query_embedding = create_embedding(
        question,
        task_type="RETRIEVAL_QUERY",
    )

    # Cosine-Distanz zwischen Frage und Dokument-Chunks berechnen.
    distance = DocumentChunk.embedding.cosine_distance(
        query_embedding
    ).label("distance")

    # Nur Chunks des ausgewählten Dokuments durchsuchen.
    statement = (
        select(DocumentChunk, distance)
        .where(DocumentChunk.document_id == document_id)
        .order_by(distance)
        .limit(top_k)
    )

    results = db.execute(statement).all()

    # Gefundene Daten in ein einfaches Antwortformat umwandeln.
    return [
        {
            "chunk_id": chunk.id,
            "page": chunk.page,
            "text": chunk.text,
            "distance": float(score),
        }
        for chunk, score in results
    ]


def search_subject_chunks(
    db: Session,
    question: str,
    subject_id: int,
    top_k: int = 5,
) -> list[dict]:
    """
    Sucht die relevantesten Chunks aller fertig verarbeiteten PDFs
    eines Studienfachs. Das Limit gilt global über alle Dokumente.
    """

    if not question.strip():
        raise ValueError("Die Frage darf nicht leer sein.")

    if subject_id < 1:
        raise ValueError("Ungültige Fach-ID.")

    if not 1 <= top_k <= 10:
        raise ValueError("top_k muss zwischen 1 und 10 liegen.")

    # Ohne fertig verarbeitetes Dokument ist kein Gemini-Aufruf nötig.
    completed_document_id = db.scalar(
        select(Document.id)
        .where(
            Document.subject_id == subject_id,
            Document.processing_status == "completed",
        )
        .limit(1)
    )

    if completed_document_id is None:
        return []

    query_embedding = create_embedding(
        question,
        task_type="RETRIEVAL_QUERY",
    )

    distance = DocumentChunk.embedding.cosine_distance(
        query_embedding
    ).label("distance")

    # Ein einzelner JOIN-basierter Query liefert die fachweit besten Treffer.
    # Nicht fertig verarbeitete Dokumente werden bereits in PostgreSQL gefiltert.
    statement = (
        select(
            DocumentChunk.id,
            DocumentChunk.document_id,
            Document.filename,
            DocumentChunk.page,
            DocumentChunk.text,
            distance,
        )
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(
            Document.subject_id == subject_id,
            Document.processing_status == "completed",
        )
        .order_by(distance)
        .limit(top_k)
    )

    results = db.execute(statement).all()

    return [
        {
            "chunk_id": chunk_id,
            "document_id": document_id,
            "filename": filename,
            "page": page,
            "text": text,
            "distance": float(score),
        }
        for chunk_id, document_id, filename, page, text, score in results
    ]
