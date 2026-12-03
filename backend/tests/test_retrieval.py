
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import engine
from app.models.document_chunk import DocumentChunk
from app.services.retrieval_service import search_chunks


def test_retrieval():
    """Prüft die semantische Suche in gespeicherten Chunks."""

    with Session(engine) as db:

        # Dokument-ID eines bereits gespeicherten Chunks ermitteln.
        document_id = db.scalar(
            select(DocumentChunk.document_id)
            .limit(1)
        )

        if document_id is None:
            raise RuntimeError("Keine gespeicherten Chunks gefunden.")

        # Testfrage an die Vektorsuche übergeben.
        results = search_chunks(
            db=db,
            question="Was ist Retrieval-Augmented Generation?",
            document_id=document_id,
            top_k=2,
        )

        # Ergebnisse ausgeben und prüfen.
        assert len(results) == 2

        for result in results:
            print(f"\nChunk-ID: {result['chunk_id']}")
            print(f"Seite: {result['page']}")
            print(f"Distanz: {result['distance']:.4f}")
            print(f"Text: {result['text'][:250]}")

        print("\nVektorsuche erfolgreich!")


if __name__ == "__main__":
    test_retrieval()
