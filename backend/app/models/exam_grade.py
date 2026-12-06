from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ExamGrade(Base):
    """Die genau einmal gespeicherte Gesamtbewertung einer Klausur."""

    __tablename__ = "exam_grades"
    __table_args__ = (
        UniqueConstraint("exam_id", name="uq_exam_grades_exam"),
        CheckConstraint("total_points >= 0", name="ck_exam_grades_total_points"),
        CheckConstraint("max_points > 0", name="ck_exam_grades_max_points"),
        CheckConstraint(
            "total_points <= max_points",
            name="ck_exam_grades_points_within_maximum",
        ),
        CheckConstraint(
            "percentage >= 0 AND percentage <= 100",
            name="ck_exam_grades_percentage",
        ),
        Index("ix_exam_grades_exam_graded", "exam_id", "graded_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(
        ForeignKey("exams.id", ondelete="CASCADE"),
        nullable=False,
    )
    total_points: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    max_points: Mapped[int] = mapped_column(Integer, nullable=False)
    percentage: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    graded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
