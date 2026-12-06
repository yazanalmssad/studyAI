from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.exam import Exam
from app.models.exam_answer import ExamAnswer
from app.models.exam_grade import ExamGrade
from app.models.exam_question import ExamQuestion
from app.models.exam_question_grade import ExamQuestionGrade
from app.schemas.exam import (
    ExamGradePreviewResponse,
    ExamGradeResponse,
    ExamGradingStudentAnswer,
    ExamQuestionGradeResponse,
    ExamSource,
)
from app.services.exam_grading_service import InvalidExamGradeResponseError


POINT_QUANTUM = Decimal("0.01")


class InvalidStoredExamGradeError(RuntimeError):
    """Eine gespeicherte Bewertung ist unvollständig oder inkonsistent."""


def _points(value: int | float | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(POINT_QUANTUM, rounding=ROUND_HALF_UP)


def get_exam_grade_record(db: Session, exam_id: int) -> ExamGrade | None:
    return db.scalar(select(ExamGrade).where(ExamGrade.exam_id == exam_id))


def save_exam_grade(
    db: Session,
    exam: Exam,
    result: ExamGradePreviewResponse,
) -> ExamGrade:
    """Validiert und staged eine vollständige Bewertung atomar zur Speicherung."""

    expected_questions = db.execute(
        select(ExamQuestion.id, ExamQuestion.max_points)
        .where(ExamQuestion.exam_id == exam.id)
    ).all()
    expected_maxima = {
        question_id: max_points
        for question_id, max_points in expected_questions
    }
    result_ids = [question.question_id for question in result.questions]

    if (
        result.exam_id != exam.id
        or not expected_maxima
        or len(result_ids) != len(set(result_ids))
        or set(result_ids) != set(expected_maxima)
    ):
        raise InvalidExamGradeResponseError(
            "Die Bewertung enthält nicht genau ein Ergebnis pro Klausurfrage."
        )

    total_points = Decimal("0")

    for question in result.questions:
        awarded_points = _points(question.awarded_points)
        expected_maximum = expected_maxima[question.question_id]

        if (
            question.max_points != expected_maximum
            or awarded_points < 0
            or awarded_points > expected_maximum
            or not question.feedback.strip()
        ):
            raise InvalidExamGradeResponseError(
                "Die Bewertung enthält ein ungültiges Einzelergebnis."
            )

        total_points += awarded_points

    total_points = _points(total_points)
    maximum_points = sum(expected_maxima.values())
    percentage = (total_points / Decimal(maximum_points) * 100).quantize(
        POINT_QUANTUM,
        rounding=ROUND_HALF_UP,
    )

    if (
        _points(result.awarded_points) != total_points
        or result.max_points != maximum_points
        or _points(result.percentage) != percentage
        or result.graded_question_count != len(expected_maxima)
    ):
        raise InvalidExamGradeResponseError(
            "Die Gesamtbewertung stimmt nicht mit den Einzelergebnissen überein."
        )

    grade = ExamGrade(
        exam_id=exam.id,
        total_points=total_points,
        max_points=maximum_points,
        percentage=percentage,
    )
    db.add(grade)
    db.flush()
    db.add_all([
        ExamQuestionGrade(
            exam_grade_id=grade.id,
            exam_question_id=question.question_id,
            awarded_points=_points(question.awarded_points),
            max_points=question.max_points,
            feedback=question.feedback.strip(),
            strengths=question.strengths,
            improvements=question.improvements,
        )
        for question in result.questions
    ])
    db.flush()
    return grade


def build_exam_grade_response(
    db: Session,
    exam: Exam,
    grade: ExamGrade,
) -> ExamGradeResponse:
    """Verbindet gespeicherte Punkte mit den unveränderten Klausur-Snapshots."""

    rows = db.execute(
        select(ExamQuestion, ExamAnswer, ExamQuestionGrade)
        .join(
            ExamQuestionGrade,
            ExamQuestionGrade.exam_question_id == ExamQuestion.id,
        )
        .outerjoin(
            ExamAnswer,
            ExamAnswer.exam_question_id == ExamQuestion.id,
        )
        .where(
            ExamQuestion.exam_id == exam.id,
            ExamQuestionGrade.exam_grade_id == grade.id,
        )
        .order_by(ExamQuestion.position, ExamQuestion.id)
    ).all()

    if not rows:
        raise InvalidStoredExamGradeError(
            "Die gespeicherte Klausurbewertung enthält keine Einzelergebnisse."
        )

    questions = []
    total_points = Decimal("0")
    maximum_points = 0

    for question, answer, question_grade in rows:
        awarded_points = _points(question_grade.awarded_points)

        if (
            question_grade.max_points != question.max_points
            or awarded_points < 0
            or awarded_points > question.max_points
            or not question_grade.feedback.strip()
        ):
            raise InvalidStoredExamGradeError(
                "Ein gespeichertes Klausurergebnis ist inkonsistent."
            )

        total_points += awarded_points
        maximum_points += question_grade.max_points
        questions.append(
            ExamQuestionGradeResponse(
                question_id=question.id,
                type=question.type,
                question=question.question,
                options=question.options,
                student_answer=ExamGradingStudentAnswer(
                    selected_answers=(answer.selected_answers if answer else []),
                    text_answer=(answer.text_answer if answer else None),
                ),
                correct_answers=question.correct_answers,
                sample_answer=question.sample_answer,
                awarded_points=float(awarded_points),
                max_points=question_grade.max_points,
                feedback=question_grade.feedback,
                strengths=question_grade.strengths,
                improvements=question_grade.improvements,
                sources=[
                    ExamSource.model_validate(source)
                    for source in question.sources
                ],
            )
        )

    total_points = _points(total_points)
    percentage = (total_points / Decimal(maximum_points) * 100).quantize(
        POINT_QUANTUM,
        rounding=ROUND_HALF_UP,
    )

    if (
        total_points != _points(grade.total_points)
        or maximum_points != grade.max_points
        or percentage != _points(grade.percentage)
    ):
        raise InvalidStoredExamGradeError(
            "Gesamt- und Einzelergebnisse der Klausur stimmen nicht überein."
        )

    return ExamGradeResponse(
        grade_id=grade.id,
        exam_id=exam.id,
        title=exam.title,
        graded_at=grade.graded_at,
        awarded_points=float(total_points),
        max_points=maximum_points,
        percentage=float(percentage),
        graded_question_count=len(questions),
        questions=questions,
    )
