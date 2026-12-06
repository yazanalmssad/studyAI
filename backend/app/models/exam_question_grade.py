from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ExamQuestionGrade(Base):
    """Persistiertes, nachvollziehbares Ergebnis einer einzelnen Frage."""

    __tablename__ = "exam_question_grades"
    __table_args__ = (
        UniqueConstraint(
            "exam_grade_id",
            "exam_question_id",
            name="uq_exam_question_grades_grade_question",
        ),
        UniqueConstraint(
            "exam_question_id",
            name="uq_exam_question_grades_question",
        ),
        CheckConstraint(
            "awarded_points >= 0",
            name="ck_exam_question_grades_awarded_points",
        ),
        CheckConstraint(
            "max_points > 0",
            name="ck_exam_question_grades_max_points",
        ),
        CheckConstraint(
            "awarded_points <= max_points",
            name="ck_exam_question_grades_points_within_maximum",
        ),
        Index(
            "ix_exam_question_grades_grade_question",
            "exam_grade_id",
            "exam_question_id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_grade_id: Mapped[int] = mapped_column(
        ForeignKey("exam_grades.id", ondelete="CASCADE"),
        nullable=False,
    )
    exam_question_id: Mapped[int] = mapped_column(
        ForeignKey("exam_questions.id", ondelete="CASCADE"),
        nullable=False,
    )
    awarded_points: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )
    max_points: Mapped[int] = mapped_column(Integer, nullable=False)
    feedback: Mapped[str] = mapped_column(Text, nullable=False)
    strengths: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
        default=list,
    )
    improvements: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
        default=list,
    )
