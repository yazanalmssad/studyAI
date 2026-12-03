
from sqlalchemy import select
from sqlalchemy.orm import Session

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
