
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import engine
from app.models.document_chunk import DocumentChunk
from app.services.rag_service import answer_question


def test_rag():
    """Testet eine RAG-Antwort anhand gespeicherter PDF-Chunks."""

    with Session(engine) as db:

        # Dokument-ID eines gespeicherten Chunks ermitteln.
        document_id = db.scalar(
            select(DocumentChunk.document_id).limit(1)
        )

        if document_id is None:
            raise RuntimeError("Keine gespeicherten Chunks vorhanden.")

        # Frage an unser RAG-System stellen.
        result = answer_question(
            db=db,
            question="Welche Vorteile bietet RAG?",
            document_id=document_id,
            top_k=2,
        )

        # Ergebnis überprüfen.
        assert result["answer"]
        assert len(result["sources"]) == 2

        print("\n--- StudyAI RAG-Antwort ---")
        print(result["answer"])

        print("\n--- Gefundene Quellen ---")
        for source in result["sources"]:
            print(
                f"Chunk {source['chunk_id']}, "
                f"Seite {source['page']}"
            )


if __name__ == "__main__":
    test_rag()
