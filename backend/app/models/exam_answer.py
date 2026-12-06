from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Index, JSON, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ExamAnswer(Base):
    """Der aktuelle, wiederholt überschreibbare Antwortstand einer Frage."""

    __tablename__ = "exam_answers"
    __table_args__ = (
        UniqueConstraint(
            "exam_question_id",
            name="uq_exam_answers_question",
        ),
        Index("ix_exam_answers_question_updated", "exam_question_id", "updated_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_question_id: Mapped[int] = mapped_column(
        ForeignKey("exam_questions.id", ondelete="CASCADE"),
        nullable=False,
    )
    selected_answers: Mapped[list[int]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
        default=list,
    )
    text_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
