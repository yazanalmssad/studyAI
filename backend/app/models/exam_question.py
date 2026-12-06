from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ExamQuestion(Base):
    """Unveränderlicher Fragen- und Lösungssnapshot einer Klausur."""

    __tablename__ = "exam_questions"
    __table_args__ = (
        UniqueConstraint(
            "exam_id",
            "position",
            name="uq_exam_questions_exam_position",
        ),
        CheckConstraint(
            "type IN ('single_choice', 'multiple_choice', 'open')",
            name="ck_exam_questions_type",
        ),
        CheckConstraint(
            "difficulty IN ('easy', 'medium', 'hard')",
            name="ck_exam_questions_difficulty",
        ),
        CheckConstraint("max_points > 0", name="ck_exam_questions_max_points"),
        Index("ix_exam_questions_exam_position", "exam_id", "position"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(
        ForeignKey("exams.id", ondelete="CASCADE"),
        nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(String(30), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    difficulty: Mapped[str] = mapped_column(String(20), nullable=False)
    options: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
    )
    correct_answers: Mapped[list[int]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
    )
    sample_answer: Mapped[str] = mapped_column(Text, nullable=False)
    max_points: Mapped[int] = mapped_column(Integer, nullable=False)
    # Quellen bleiben als Metadaten-Snapshot auch nach einer PDF-Löschung erhalten.
    sources: Mapped[list[dict]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
    )
