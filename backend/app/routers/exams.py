from collections import defaultdict
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from google.genai.errors import APIError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database import get_db
from app.models.exam import Exam
from app.models.exam_answer import ExamAnswer
from app.models.exam_question import ExamQuestion
from app.models.subject import Subject
from app.models.user import User
from app.schemas.exam import (
    ExamAnswerResponse,
    ExamAnswerUpdate,
    ExamCreateRequest,
    ExamDetailResponse,
    ExamGradeResponse,
    ExamSource,
    ExamSummaryResponse,
    StoredExamQuestionPublic,
)
from app.services.learning_content_service import (
    NO_LEARNING_CONTENT,
    ClassificationUnavailableError,
)
from app.services.exam_generation_service import (
    InvalidExamResponseError,
    NoExamContentError,
    generate_exam,
)
from app.services.exam_grading_service import (
    ExamNotSubmittedError,
    InvalidExamGradeResponseError,
    grade_exam,
)
from app.services.exam_grade_persistence_service import (
    InvalidStoredExamGradeError,
    build_exam_grade_response,
    get_exam_grade_record,
    save_exam_grade,
)


router = APIRouter(prefix="/api/exams", tags=["Exams"])

DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _get_owned_subject(db: Session, subject_id: int, user_id: int) -> Subject:
    subject = db.scalar(
        select(Subject).where(
            Subject.id == subject_id,
            Subject.user_id == user_id,
        )
    )

    if subject is None:
        raise HTTPException(status_code=404, detail="Studienfach nicht gefunden.")

    return subject


def _get_owned_exam(
    db: Session,
    exam_id: int,
    user_id: int,
    for_update: bool = False,
) -> Exam:
    statement = (
        select(Exam)
        .join(Subject, Exam.subject_id == Subject.id)
        .where(
            Exam.id == exam_id,
            Subject.user_id == user_id,
        )
    )

    if for_update:
        # Serialisiert Autosave, Abgabe und Löschung derselben Klausur.
        statement = statement.with_for_update(of=Exam)

    exam = db.scalar(statement)

    if exam is None:
        raise HTTPException(status_code=404, detail="Klausur nicht gefunden.")

    return exam


def _answer_response(answer: ExamAnswer) -> ExamAnswerResponse:
    return ExamAnswerResponse(
        id=answer.id,
        exam_question_id=answer.exam_question_id,
        selected_answers=answer.selected_answers,
        text_answer=answer.text_answer,
        updated_at=answer.updated_at,
    )


def _is_answered(question_type: str, answer: ExamAnswer | None) -> bool:
    if answer is None:
        return False

    if question_type == "open":
        return bool(answer.text_answer and answer.text_answer.strip())

    return bool(answer.selected_answers)


def _exam_detail(db: Session, exam: Exam) -> ExamDetailResponse:
    rows = db.execute(
        select(ExamQuestion, ExamAnswer)
        .outerjoin(
            ExamAnswer,
            ExamAnswer.exam_question_id == ExamQuestion.id,
        )
        .where(ExamQuestion.exam_id == exam.id)
        .order_by(ExamQuestion.position, ExamQuestion.id)
    ).all()
    questions = [
        StoredExamQuestionPublic(
            id=question.id,
            position=question.position,
            type=question.type,
            question=question.question,
            difficulty=question.difficulty,
            options=question.options,
            max_points=question.max_points,
            sources=[ExamSource.model_validate(source) for source in question.sources],
            answer=_answer_response(answer) if answer else None,
        )
        for question, answer in rows
    ]

    return ExamDetailResponse(
        id=exam.id,
        subject_id=exam.subject_id,
        title=exam.title,
        difficulty=exam.difficulty,
        status=exam.status,
        question_count=len(questions),
        answered_count=sum(
            _is_answered(question.type, answer)
            for question, answer in rows
        ),
        created_at=exam.created_at,
        submitted_at=exam.submitted_at,
        questions=questions,
    )


def _validate_answer(
    question: ExamQuestion,
    data: ExamAnswerUpdate,
) -> tuple[list[int], str | None]:
    selected_answers = sorted(data.selected_answers)
    text_answer = data.text_answer
    has_text = bool(text_answer and text_answer.strip())

    if question.type == "open":
        if selected_answers:
            raise HTTPException(
                status_code=422,
                detail="Offene Fragen akzeptieren keine Antwortindizes.",
            )

        return [], text_answer if has_text else None

    if has_text:
        raise HTTPException(
            status_code=422,
            detail="Choice-Fragen akzeptieren keine Freitextantwort.",
        )

    if any(index >= len(question.options) for index in selected_answers):
        raise HTTPException(
            status_code=422,
            detail="Ein ausgewählter Antwortindex ist ungültig.",
        )

    if question.type == "single_choice" and len(selected_answers) > 1:
        raise HTTPException(
            status_code=422,
            detail="Single Choice erlaubt höchstens eine Antwort.",
        )

    return selected_answers, None


@router.post(
    "/",
    response_model=ExamDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_exam(
    data: ExamCreateRequest,
    db: DbSession,
    current_user: CurrentUser,
):
    """Generiert und speichert eine Klausur atomar inklusive Lösungen."""

    subject = _get_owned_subject(db, data.subject_id, current_user.id)

    try:
        generated_questions = generate_exam(
            db=db,
            user_id=current_user.id,
            subject_id=subject.id,
            requested_count=data.question_count,
            difficulty=data.difficulty,
            question_types=data.question_types,
        )

        if not generated_questions:
            raise InvalidExamResponseError(
                "Gemini hat keine gültigen Klausurfragen erzeugt."
            )

        now = datetime.now(timezone.utc)
        exam = Exam(
            subject_id=subject.id,
            title=f"Übungsklausur – {subject.name} – {now:%d.%m.%Y}"[:200],
            difficulty=data.difficulty,
            status="in_progress",
        )
        db.add(exam)
        db.flush()
        db.add_all([
            ExamQuestion(
                exam_id=exam.id,
                position=position,
                type=question.type,
                question=question.question,
                difficulty=question.difficulty,
                options=question.options,
                correct_answers=question.correct_answers,
                sample_answer=question.sample_answer,
                max_points=question.max_points,
                sources=[source.model_dump() for source in question.sources],
            )
            for position, question in enumerate(generated_questions)
        ])
        db.commit()
        db.refresh(exam)

    except NoExamContentError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=NO_LEARNING_CONTENT) from error
    except ClassificationUnavailableError as error:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(error)) from error
    except APIError as error:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Gemini ist derzeit nicht verfügbar.",
        ) from error
    except InvalidExamResponseError as error:
        db.rollback()
        raise HTTPException(
            status_code=502,
            detail="Gemini konnte keine gültigen Klausurfragen erzeugen.",
        ) from error
    except SQLAlchemyError:
        db.rollback()
        raise

    return _exam_detail(db, exam)


@router.get(
    "/subject/{subject_id}",
    response_model=list[ExamSummaryResponse],
)
def list_subject_exams(
    subject_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    _get_owned_subject(db, subject_id, current_user.id)
    exams = db.scalars(
        select(Exam)
        .where(Exam.subject_id == subject_id)
        .order_by(Exam.created_at.desc(), Exam.id.desc())
    ).all()

    if not exams:
        return []

    rows = db.execute(
        select(ExamQuestion, ExamAnswer)
        .outerjoin(
            ExamAnswer,
            ExamAnswer.exam_question_id == ExamQuestion.id,
        )
        .where(ExamQuestion.exam_id.in_([exam.id for exam in exams]))
    ).all()
    counts = defaultdict(lambda: {"questions": 0, "answered": 0})

    for question, answer in rows:
        counts[question.exam_id]["questions"] += 1
        counts[question.exam_id]["answered"] += int(
            _is_answered(question.type, answer)
        )

    return [
        ExamSummaryResponse(
            id=exam.id,
            subject_id=exam.subject_id,
            title=exam.title,
            difficulty=exam.difficulty,
            status=exam.status,
            question_count=counts[exam.id]["questions"],
            answered_count=counts[exam.id]["answered"],
            created_at=exam.created_at,
            submitted_at=exam.submitted_at,
        )
        for exam in exams
    ]


@router.get("/{exam_id}", response_model=ExamDetailResponse)
def get_exam(
    exam_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    exam = _get_owned_exam(db, exam_id, current_user.id)
    return _exam_detail(db, exam)


@router.put(
    "/{exam_id}/answers/{question_id}",
    response_model=ExamAnswerResponse,
)
def save_exam_answer(
    exam_id: int,
    question_id: int,
    data: ExamAnswerUpdate,
    db: DbSession,
    current_user: CurrentUser,
):
    exam = _get_owned_exam(db, exam_id, current_user.id, for_update=True)

    if exam.status == "submitted":
        raise HTTPException(
            status_code=409,
            detail="Eine abgegebene Klausur kann nicht mehr geändert werden.",
        )

    question = db.scalar(
        select(ExamQuestion).where(
            ExamQuestion.id == question_id,
            ExamQuestion.exam_id == exam.id,
        )
    )

    if question is None:
        raise HTTPException(status_code=404, detail="Klausurfrage nicht gefunden.")

    selected_answers, text_answer = _validate_answer(question, data)
    answer = db.scalar(
        select(ExamAnswer).where(
            ExamAnswer.exam_question_id == question.id
        )
    )

    if answer is None:
        answer = ExamAnswer(exam_question_id=question.id)
        db.add(answer)

    answer.selected_answers = selected_answers
    answer.text_answer = text_answer
    answer.updated_at = datetime.now(timezone.utc)

    try:
        db.commit()
        db.refresh(answer)
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Die Antwort wurde gleichzeitig verändert. Bitte erneut versuchen.",
        ) from error
    except SQLAlchemyError:
        db.rollback()
        raise

    return _answer_response(answer)


@router.post("/{exam_id}/submit", response_model=ExamDetailResponse)
def submit_exam(
    exam_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    exam = _get_owned_exam(db, exam_id, current_user.id, for_update=True)

    # Idempotent: Ein erneuter Submit liefert unverändert den gespeicherten Stand.
    if exam.status == "submitted":
        return _exam_detail(db, exam)

    exam.status = "submitted"
    exam.submitted_at = datetime.now(timezone.utc)

    try:
        db.commit()
        db.refresh(exam)
    except SQLAlchemyError:
        db.rollback()
        raise

    return _exam_detail(db, exam)


def _require_submitted_exam(exam: Exam) -> None:
    if exam.status != "submitted":
        raise HTTPException(
            status_code=409,
            detail="Die Klausur muss vor der Bewertung abgegeben werden.",
        )


def _create_or_get_exam_grade(
    exam_id: int,
    db: Session,
    current_user: User,
) -> ExamGradeResponse:
    """Serialisiert die einmalige Bewertung und speichert sie atomar."""

    # Der enge Lock auf genau eine Klausur verhindert, dass parallele
    # Erstbewertungen doppelte Gemini-Aufrufe oder Datensätze erzeugen.
    exam = _get_owned_exam(db, exam_id, current_user.id, for_update=True)
    _require_submitted_exam(exam)
    stored_grade = get_exam_grade_record(db, exam.id)

    if stored_grade is not None:
        return build_exam_grade_response(db, exam, stored_grade)

    try:
        result = grade_exam(db, exam)
        stored_grade = save_exam_grade(db, exam, result)
        response = build_exam_grade_response(db, exam, stored_grade)
        db.commit()
        return response
    except ExamNotSubmittedError as error:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Die Klausur muss vor der Bewertung abgegeben werden.",
        ) from error
    except APIError as error:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Gemini ist derzeit nicht verfügbar.",
        ) from error
    except InvalidExamGradeResponseError as error:
        db.rollback()
        raise HTTPException(
            status_code=502,
            detail="Gemini konnte keine gültige Klausurbewertung erzeugen.",
        ) from error
    except IntegrityError as error:
        db.rollback()
        # Der Unique-Constraint bleibt die letzte Absicherung, falls ein
        # Datenbanktreiber den Row-Lock nicht wie PostgreSQL serialisiert.
        existing = get_exam_grade_record(db, exam_id)

        if existing is not None:
            exam = _get_owned_exam(db, exam_id, current_user.id)
            return build_exam_grade_response(db, exam, existing)

        raise HTTPException(
            status_code=409,
            detail="Die Klausurbewertung wurde gleichzeitig erstellt.",
        ) from error
    except SQLAlchemyError:
        db.rollback()
        raise


@router.post("/{exam_id}/grade", response_model=ExamGradeResponse)
def create_exam_grade(
    exam_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    """Erstellt eine Bewertung einmalig oder liefert das gespeicherte Ergebnis."""

    return _create_or_get_exam_grade(exam_id, db, current_user)


@router.get("/{exam_id}/grade", response_model=ExamGradeResponse)
def get_exam_grade(
    exam_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    """Lädt ausschließlich eine bereits gespeicherte Bewertung."""

    exam = _get_owned_exam(db, exam_id, current_user.id)
    _require_submitted_exam(exam)
    stored_grade = get_exam_grade_record(db, exam.id)

    if stored_grade is None:
        raise HTTPException(
            status_code=404,
            detail="Für diese Klausur ist noch keine Bewertung vorhanden.",
        )

    try:
        return build_exam_grade_response(db, exam, stored_grade)
    except InvalidStoredExamGradeError as error:
        raise HTTPException(
            status_code=500,
            detail="Die gespeicherte Klausurbewertung ist unvollständig.",
        ) from error


@router.post(
    "/{exam_id}/grade-preview",
    response_model=ExamGradeResponse,
    deprecated=True,
)
def grade_exam_preview(
    exam_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    """Kompatibilitätsalias: bewertet ebenfalls persistent und idempotent."""

    return _create_or_get_exam_grade(exam_id, db, current_user)


@router.delete("/{exam_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_exam(
    exam_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    exam = _get_owned_exam(db, exam_id, current_user.id, for_update=True)

    try:
        db.delete(exam)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise

    return None
