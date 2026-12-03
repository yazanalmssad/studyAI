
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)

    filename: Mapped[str] = mapped_column(
        String(255), nullable=False
    )

    file_path: Mapped[str] = mapped_column(
        String(500), nullable=False
    )

    subject_id: Mapped[int] = mapped_column(
        ForeignKey("subjects.id"), nullable=False
    )

    file_size: Mapped[int] = mapped_column(
        Integer, nullable=False
    )

    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

    # Status der automatischen PDF-Verarbeitung.
    # pending: Noch nicht verarbeitet
    # processing: Verarbeitung läuft
    # completed: Alle Chunks und Embeddings gespeichert
    # failed: Fehler bei der Verarbeitung
    processing_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default="pending",
    )
