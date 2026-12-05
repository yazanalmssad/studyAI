from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class FlashcardStudyAnswer(Base):
    """Die einmalige Selbstbewertung einer Karte innerhalb einer Lernrunde."""

    __tablename__ = "flashcard_study_answers"
    __table_args__ = (
        UniqueConstraint(
            "session_id",
            "flashcard_id",
            name="uq_flashcard_study_answers_session_card",
        ),
        Index(
            "ix_flashcard_study_answers_session_answered",
            "session_id",
            "answered_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("flashcard_study_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    flashcard_id: Mapped[int] = mapped_column(
        ForeignKey("flashcards.id", ondelete="CASCADE"),
        nullable=False,
    )
    known: Mapped[bool] = mapped_column(Boolean, nullable=False)
    answered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
