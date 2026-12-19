
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models.document_chunk import DocumentChunk
from app.services.pdf_service import extract_pdf_text
from app.services.chunking_service import chunk_pages
from app.services.content_classification_service import classify_chunks
from app.services.embedding_service import create_embedding


def process_document(
    db: Session,
    document_id: int,
    file_path: str,
    max_chunks: int | None = None,
) -> int:
    """
    Verarbeitet eine PDF-Datei und speichert ihre Chunks
    zusammen mit den Embeddings in PostgreSQL.

    max_chunks begrenzt die Verarbeitung für Tests.
    """

    # PDF-Datei öffnen und Text mit Seitenzahlen extrahieren.
    pages = extract_pdf_text(str(Path(file_path)))

    # Extrahierten Text in Chunks zerlegen.
    chunks = chunk_pages(pages)

    # Beim Test nur eine begrenzte Anzahl verarbeiten.
    if max_chunks is not None:
        if max_chunks < 1:
            raise ValueError("max_chunks muss mindestens 1 sein.")
        chunks = chunks[:max_chunks]

    if not chunks:
        raise ValueError("PDF enthält keinen extrahierbaren Text.")

    # Auch organisatorische und unbekannte Inhalte erhalten ein Embedding.
    chunks = classify_chunks(chunks)
    if max_chunks is not None:
        # Eine gemischte Folie kann jetzt mehrere Abschnitte ergeben.
        chunks = chunks[:max_chunks]

    # Neue Datensätze zunächst im Arbeitsspeicher vorbereiten.
    records = []

    for chunk in chunks:

        # Embedding über die Gemini API erstellen.
        embedding = create_embedding(
            chunk["text"],
            task_type="RETRIEVAL_DOCUMENT",
        )

        # Datensatz für PostgreSQL vorbereiten.
        records.append(
            DocumentChunk(
                document_id=document_id,
                page=chunk["page"],
                chunk_index=chunk["chunk_index"],
                text=chunk["text"],
                content_type=chunk["content_type"],
                embedding=embedding,
            )
        )

    # Vorhandene Chunks dieses Dokuments ersetzen.
    # Erst nach erfolgreicher Embedding-Erzeugung ändern wir die DB.
    try:
        db.execute(
            delete(DocumentChunk).where(
                DocumentChunk.document_id == document_id
            )
        )

        db.add_all(records)

        # Alle Änderungen gemeinsam speichern.
        db.commit()

    except Exception:
        # Datenbankänderungen bei Fehlern rückgängig machen.
        db.rollback()
        raise

    return len(records)
