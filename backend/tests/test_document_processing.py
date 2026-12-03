
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import engine
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.services.document_processing_service import process_document


def test_document_processing():
    """Verarbeitet zwei Chunks eines hochgeladenen PDFs."""

    # Verbindung zur StudyAI-Datenbank öffnen.
    with Session(engine) as db:

        # Das zuletzt hochgeladene Dokument auswählen.
        document = db.scalar(
            select(Document).order_by(Document.id.desc())
        )

        if document is None:
            raise RuntimeError("Kein hochgeladenes Dokument gefunden.")

        # Den gespeicherten Dateipfad ermitteln.
        file_path = Path(document.file_path)

        # Relative Pfade beziehen sich auf den Backend-Ordner.
        if not file_path.is_absolute():
            backend_dir = Path(__file__).resolve().parents[1]
            file_path = backend_dir / file_path

        print(f"Dokument-ID: {document.id}")
        print(f"Dateiname: {document.filename}")

        # Nur zwei Chunks verarbeiten, um API-Aufrufe zu begrenzen.
        count = process_document(
            db=db,
            document_id=document.id,
            file_path=str(file_path),
            max_chunks=2,
        )

        print(f"Gespeicherte Chunks: {count}")

        # Gespeicherte Chunks aus PostgreSQL zurücklesen.
        chunks = db.scalars(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document.id)
            .order_by(DocumentChunk.chunk_index)
        ).all()

        # Prüfen, ob beide Chunks korrekt gespeichert wurden.
        assert count == 2
        assert len(chunks) == 2

        for chunk in chunks:
            assert chunk.text
            assert len(chunk.embedding) == 768

            print(
                f"Chunk {chunk.chunk_index}: "
                f"Seite {chunk.page}, "
                f"{len(chunk.embedding)} Dimensionen"
            )

        print("Test erfolgreich!")


if __name__ == "__main__":
    test_document_processing()
