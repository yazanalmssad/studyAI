from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, JSON, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class FlashcardStudySession(Base):
    """Eine vollständige oder auf schwierige Karten begrenzte Lernrunde."""

    __tablename__ = "flashcard_study_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'completed', 'abandoned')",
            name="ck_flashcard_study_sessions_status",
        ),
        CheckConstraint(
            "mode IN ('full', 'review')",
            name="ck_flashcard_study_sessions_mode",
        ),
        Index(
            "ix_flashcard_study_sessions_deck_started",
            "deck_id",
            "started_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    deck_id: Mapped[int] = mapped_column(
        ForeignKey("flashcard_decks.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_session_id: Mapped[int | None] = mapped_column(
        ForeignKey("flashcard_study_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    # Der Snapshot hält Reihenfolge und Teilmenge auch für Wiederholungen fest.
    card_ids: Mapped[list[int]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
    )
    mode: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="active",
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
