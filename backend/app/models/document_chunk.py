
from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from pgvector.sqlalchemy import Vector

from app.database import Base


class DocumentChunk(Base):
    """Speichert einen PDF-Textabschnitt mit seinem Embedding."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        CheckConstraint(
            "content_type IN ('educational', 'organizational', 'mixed', 'unknown')",
            name="ck_document_chunks_content_type",
        ),
    )

    # Eindeutige ID des Chunks.
    id: Mapped[int] = mapped_column(
        primary_key=True
    )

    # Verknüpfung zum hochgeladenen PDF-Dokument.
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    # Ursprüngliche Seitenzahl innerhalb der PDF.
    page: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    # Reihenfolge des Chunks innerhalb des Dokuments.
    chunk_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    # Extrahierter Textabschnitt.
    text: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    # Auch unklassifizierte Abschnitte bleiben für die Suche verfügbar.
    content_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unknown", server_default="unknown"
    )

    # Nur für mixed: NULL = ungeprüft, leer = kein sicher trennbarer Lernstoff.
    learning_text: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Embedding-Vektor mit 768 Dimensionen.
    embedding: Mapped[list[float]] = mapped_column(
        Vector(768),
        nullable=False
    )
