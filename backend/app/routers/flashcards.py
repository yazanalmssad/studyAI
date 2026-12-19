from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from google.genai.errors import APIError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database import get_db
from app.models.document import Document
from app.models.flashcard import Flashcard
from app.models.flashcard_deck import FlashcardDeck
from app.models.flashcard_study_answer import FlashcardStudyAnswer
from app.models.flashcard_study_session import FlashcardStudySession
from app.models.subject import Subject
from app.models.user import User
from app.schemas.flashcard import (
    FlashcardDeckCreate,
    FlashcardDeckDetailResponse,
    FlashcardDeckResponse,
    FlashcardResponse,
    StudyAnswerCreate,
    StudySessionCard,
    StudySessionDetailResponse,
    StudySessionResponse,
    StudySessionStart,
)
from app.services.learning_content_service import (
    NO_LEARNING_CONTENT,
    ClassificationUnavailableError,
)
from app.services.flashcard_service import (
    InvalidFlashcardResponseError,
    NoFlashcardContentError,
    generate_flashcards,
)


router = APIRouter(prefix="/api/flashcards", tags=["Flashcards"])

DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _get_owned_document(
    db: Session,
    document_id: int,
    user_id: int,
) -> Document:
    document = db.scalar(
        select(Document)
        .join(Subject, Document.subject_id == Subject.id)
        .where(
            Document.id == document_id,
            Subject.user_id == user_id,
        )
    )

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Dokument nicht gefunden.",
        )

    return document


def _get_owned_deck(
    db: Session,
    deck_id: int,
    user_id: int,
    for_update: bool = False,
) -> FlashcardDeck:
    statement = (
        select(FlashcardDeck)
        .join(Document, FlashcardDeck.document_id == Document.id)
        .join(Subject, Document.subject_id == Subject.id)
        .where(
            FlashcardDeck.id == deck_id,
            Subject.user_id == user_id,
        )
    )

    if for_update:
        statement = statement.with_for_update(of=FlashcardDeck)

    deck = db.scalar(statement)

    if deck is None:
        raise HTTPException(
            status_code=404,
            detail="Lernkartensatz nicht gefunden.",
        )

    return deck


def _get_owned_session(
    db: Session,
    session_id: int,
    user_id: int,
    for_update: bool = False,
) -> FlashcardStudySession:
    statement = (
        select(FlashcardStudySession)
        .join(
            FlashcardDeck,
            FlashcardStudySession.deck_id == FlashcardDeck.id,
        )
        .join(Document, FlashcardDeck.document_id == Document.id)
        .join(Subject, Document.subject_id == Subject.id)
        .where(
            FlashcardStudySession.id == session_id,
            Subject.user_id == user_id,
        )
    )

    if for_update:
        statement = statement.with_for_update(of=FlashcardStudySession)

    study_session = db.scalar(statement)

    if study_session is None:
        raise HTTPException(
            status_code=404,
            detail="Lernrunde nicht gefunden.",
        )

    return study_session


def _study_session_response(
    db: Session,
    study_session: FlashcardStudySession,
    include_cards: bool = True,
):
    answers = db.scalars(
        select(FlashcardStudyAnswer).where(
            FlashcardStudyAnswer.session_id == study_session.id
        )
    ).all()
    answers_by_card = {answer.flashcard_id: answer for answer in answers}
    total_count = len(study_session.card_ids)
    answered_count = len(answers)
    known_count = sum(answer.known for answer in answers)
    unknown_count = answered_count - known_count
    common = {
        "id": study_session.id,
        "deck_id": study_session.deck_id,
        "source_session_id": study_session.source_session_id,
        "mode": study_session.mode,
        "status": study_session.status,
        "started_at": study_session.started_at,
        "completed_at": study_session.completed_at,
        "total_count": total_count,
        "answered_count": answered_count,
        "known_count": known_count,
        "unknown_count": unknown_count,
        "progress_percent": round(
            answered_count / total_count * 100,
            1,
        ) if total_count else 0.0,
        "success_rate": round(
            known_count / answered_count * 100,
            1,
        ) if answered_count else None,
    }

    if not include_cards:
        return StudySessionResponse(**common)

    cards = db.scalars(
        select(Flashcard).where(
            Flashcard.id.in_(study_session.card_ids),
            Flashcard.deck_id == study_session.deck_id,
        )
    ).all()
    cards_by_id = {card.id: card for card in cards}
    response_cards = []

    for card_id in study_session.card_ids:
        card = cards_by_id.get(card_id)

        if card is None:
            continue

        answer = answers_by_card.get(card_id)
        response_cards.append(
            StudySessionCard(
                id=card.id,
                deck_id=card.deck_id,
                question=card.question,
                answer=card.answer,
                pages=card.pages,
                position=card.position,
                known=answer.known if answer else None,
                answered_at=answer.answered_at if answer else None,
            )
        )

    return StudySessionDetailResponse(cards=response_cards, **common)


def _deck_detail(
    db: Session,
    deck: FlashcardDeck,
) -> FlashcardDeckDetailResponse:
    cards = db.scalars(
        select(Flashcard)
        .where(Flashcard.deck_id == deck.id)
        .order_by(Flashcard.position, Flashcard.id)
    ).all()

    return FlashcardDeckDetailResponse(
        id=deck.id,
        document_id=deck.document_id,
        title=deck.title,
        card_count=len(cards),
        created_at=deck.created_at,
        updated_at=deck.updated_at,
        cards=[FlashcardResponse.model_validate(card) for card in cards],
    )


@router.post(
    "/",
    response_model=FlashcardDeckDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_flashcard_deck(
    data: FlashcardDeckCreate,
    db: DbSession,
    current_user: CurrentUser,
):
    """Generiert und speichert einen neuen Lernkartensatz atomar."""

    document = _get_owned_document(db, data.document_id, current_user.id)

    if document.processing_status != "completed":
        raise HTTPException(
            status_code=409,
            detail="Das Dokument ist noch nicht vollständig verarbeitet.",
        )

    try:
        generated_cards = generate_flashcards(
            db=db,
            user_id=current_user.id,
            document_id=document.id,
            requested_count=data.count,
        )

        if not generated_cards:
            raise InvalidFlashcardResponseError(
                "Es wurden keine Lernkarten erzeugt."
            )

        default_title = f"Lernkarten – {Path(document.filename).stem}"[:200]
        deck = FlashcardDeck(
            document_id=document.id,
            title=data.title or default_title,
        )
        db.add(deck)
        db.flush()

        cards = [
            Flashcard(
                deck_id=deck.id,
                question=card["question"],
                answer=card["answer"],
                pages=card["pages"],
                position=position,
            )
            for position, card in enumerate(generated_cards)
        ]
        db.add_all(cards)
        db.commit()
        db.refresh(deck)

    except NoFlashcardContentError as error:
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

    except InvalidFlashcardResponseError as error:
        db.rollback()
        raise HTTPException(
            status_code=502,
            detail="Gemini konnte keine gültigen Lernkarten erzeugen.",
        ) from error

    except SQLAlchemyError:
        db.rollback()
        raise

    return _deck_detail(db, deck)


@router.get(
    "/document/{document_id}",
    response_model=list[FlashcardDeckResponse],
)
def list_document_decks(
    document_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    """Listet gespeicherte Lernkartensätze eines eigenen Dokuments."""

    _get_owned_document(db, document_id, current_user.id)
    rows = db.execute(
        select(FlashcardDeck, func.count(Flashcard.id))
        .outerjoin(Flashcard, Flashcard.deck_id == FlashcardDeck.id)
        .where(FlashcardDeck.document_id == document_id)
        .group_by(FlashcardDeck.id)
        .order_by(FlashcardDeck.created_at.desc(), FlashcardDeck.id.desc())
    ).all()

    return [
        FlashcardDeckResponse(
            id=deck.id,
            document_id=deck.document_id,
            title=deck.title,
            card_count=card_count,
            created_at=deck.created_at,
            updated_at=deck.updated_at,
        )
        for deck, card_count in rows
    ]


@router.get("/{deck_id}", response_model=FlashcardDeckDetailResponse)
def get_flashcard_deck(
    deck_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    """Lädt einen Lernkartensatz ohne erneuten Gemini-Aufruf."""

    deck = _get_owned_deck(db, deck_id, current_user.id)
    return _deck_detail(db, deck)


@router.delete("/{deck_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_flashcard_deck(
    deck_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    """Löscht einen eigenen Lernkartensatz inklusive seiner Karten."""

    deck = _get_owned_deck(db, deck_id, current_user.id)

    try:
        db.delete(deck)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise

    return None


@router.post(
    "/{deck_id}/study-sessions",
    response_model=StudySessionDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def start_study_session(
    deck_id: int,
    data: StudySessionStart,
    db: DbSession,
    current_user: CurrentUser,
):
    """Startet eine Runde oder setzt die vorhandene aktive Runde fort."""

    deck = _get_owned_deck(
        db,
        deck_id,
        current_user.id,
        for_update=True,
    )
    active_sessions = db.scalars(
        select(FlashcardStudySession)
        .where(
            FlashcardStudySession.deck_id == deck.id,
            FlashcardStudySession.status == "active",
        )
        .order_by(
            FlashcardStudySession.started_at.desc(),
            FlashcardStudySession.id.desc(),
        )
    ).all()

    if active_sessions and not data.restart_active:
        return _study_session_response(db, active_sessions[0])

    now = datetime.now(timezone.utc)

    for active_session in active_sessions:
        active_session.status = "abandoned"
        active_session.completed_at = now

    card_ids = list(
        db.scalars(
            select(Flashcard.id)
            .where(Flashcard.deck_id == deck.id)
            .order_by(Flashcard.position, Flashcard.id)
        ).all()
    )

    if not card_ids:
        raise HTTPException(
            status_code=409,
            detail="Der Lernkartensatz enthält keine Karten.",
        )

    study_session = FlashcardStudySession(
        deck_id=deck.id,
        card_ids=card_ids,
        mode="full",
        status="active",
    )

    try:
        db.add(study_session)
        db.commit()
        db.refresh(study_session)
    except SQLAlchemyError:
        db.rollback()
        raise

    return _study_session_response(db, study_session)


@router.get(
    "/{deck_id}/study-sessions/active",
    response_model=StudySessionDetailResponse | None,
)
def get_active_study_session(
    deck_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    """Gibt die laufende Runde oder eindeutig JSON null zurück."""

    deck = _get_owned_deck(db, deck_id, current_user.id)
    study_session = db.scalar(
        select(FlashcardStudySession)
        .where(
            FlashcardStudySession.deck_id == deck.id,
            FlashcardStudySession.status == "active",
        )
        .order_by(
            FlashcardStudySession.started_at.desc(),
            FlashcardStudySession.id.desc(),
        )
    )

    if study_session is None:
        return None

    return _study_session_response(db, study_session)


@router.get(
    "/{deck_id}/study-sessions",
    response_model=list[StudySessionResponse],
)
def list_study_sessions(
    deck_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    """Listet die dauerhafte Lernhistorie eines eigenen Kartensatzes."""

    deck = _get_owned_deck(db, deck_id, current_user.id)
    sessions = db.scalars(
        select(FlashcardStudySession)
        .where(FlashcardStudySession.deck_id == deck.id)
        .order_by(
            FlashcardStudySession.started_at.desc(),
            FlashcardStudySession.id.desc(),
        )
    ).all()

    return [
        _study_session_response(db, study_session, include_cards=False)
        for study_session in sessions
    ]


@router.get(
    "/study-sessions/{session_id}",
    response_model=StudySessionDetailResponse,
)
def get_study_session(
    session_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    study_session = _get_owned_session(db, session_id, current_user.id)
    return _study_session_response(db, study_session)


@router.post(
    "/study-sessions/{session_id}/answers",
    response_model=StudySessionDetailResponse,
)
def answer_study_card(
    session_id: int,
    data: StudyAnswerCreate,
    db: DbSession,
    current_user: CurrentUser,
):
    """Speichert genau eine Bewertung pro Karte und Lernrunde."""

    study_session = _get_owned_session(
        db,
        session_id,
        current_user.id,
        for_update=True,
    )

    if study_session.status != "active":
        raise HTTPException(
            status_code=409,
            detail="Diese Lernrunde kann nicht mehr verändert werden.",
        )

    if data.flashcard_id not in study_session.card_ids:
        raise HTTPException(
            status_code=404,
            detail="Lernkarte nicht gefunden.",
        )

    card = db.scalar(
        select(Flashcard).where(
            Flashcard.id == data.flashcard_id,
            Flashcard.deck_id == study_session.deck_id,
        )
    )

    if card is None:
        raise HTTPException(
            status_code=404,
            detail="Lernkarte nicht gefunden.",
        )

    existing_answer = db.scalar(
        select(FlashcardStudyAnswer).where(
            FlashcardStudyAnswer.session_id == study_session.id,
            FlashcardStudyAnswer.flashcard_id == card.id,
        )
    )

    if existing_answer is not None:
        raise HTTPException(
            status_code=409,
            detail="Diese Lernkarte wurde bereits bewertet.",
        )

    answer = FlashcardStudyAnswer(
        session_id=study_session.id,
        flashcard_id=card.id,
        known=data.known,
    )

    try:
        db.add(answer)
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Diese Lernkarte wurde bereits bewertet.",
        ) from error
    except SQLAlchemyError:
        db.rollback()
        raise

    return _study_session_response(db, study_session)


@router.post(
    "/study-sessions/{session_id}/complete",
    response_model=StudySessionDetailResponse,
)
def complete_study_session(
    session_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    """Schließt eine vollständig beantwortete aktive Lernrunde ab."""

    study_session = _get_owned_session(
        db,
        session_id,
        current_user.id,
        for_update=True,
    )

    if study_session.status != "active":
        raise HTTPException(
            status_code=409,
            detail="Diese Lernrunde ist bereits beendet.",
        )

    answered_count = db.scalar(
        select(func.count(FlashcardStudyAnswer.id)).where(
            FlashcardStudyAnswer.session_id == study_session.id
        )
    )

    if answered_count != len(study_session.card_ids):
        raise HTTPException(
            status_code=409,
            detail="Es wurden noch nicht alle Lernkarten bewertet.",
        )

    study_session.status = "completed"
    study_session.completed_at = datetime.now(timezone.utc)

    try:
        db.commit()
        db.refresh(study_session)
    except SQLAlchemyError:
        db.rollback()
        raise

    return _study_session_response(db, study_session)


@router.post(
    "/study-sessions/{session_id}/repeat",
    response_model=StudySessionDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def repeat_unknown_cards(
    session_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    """Startet eine eigenständige Runde nur mit nicht gewussten Karten."""

    source_session = _get_owned_session(
        db,
        session_id,
        current_user.id,
        for_update=True,
    )

    if source_session.status != "completed":
        raise HTTPException(
            status_code=409,
            detail="Nur abgeschlossene Lernrunden können wiederholt werden.",
        )

    answers = db.scalars(
        select(FlashcardStudyAnswer).where(
            FlashcardStudyAnswer.session_id == source_session.id
        )
    ).all()
    unknown_ids = {
        answer.flashcard_id for answer in answers if not answer.known
    }
    review_card_ids = [
        card_id
        for card_id in source_session.card_ids
        if card_id in unknown_ids
    ]

    if not review_card_ids:
        raise HTTPException(
            status_code=409,
            detail="Diese Lernrunde enthält keine nicht gewussten Karten.",
        )

    active_session = db.scalar(
        select(FlashcardStudySession)
        .where(
            FlashcardStudySession.deck_id == source_session.deck_id,
            FlashcardStudySession.status == "active",
        )
        .order_by(FlashcardStudySession.started_at.desc())
    )

    if active_session is not None:
        if (
            active_session.mode == "review"
            and active_session.source_session_id == source_session.id
        ):
            return _study_session_response(db, active_session)

        raise HTTPException(
            status_code=409,
            detail="Für diesen Lernkartensatz läuft bereits eine Lernrunde.",
        )

    review_session = FlashcardStudySession(
        deck_id=source_session.deck_id,
        source_session_id=source_session.id,
        card_ids=review_card_ids,
        mode="review",
        status="active",
    )

    try:
        db.add(review_session)
        db.commit()
        db.refresh(review_session)
    except SQLAlchemyError:
        db.rollback()
        raise

    return _study_session_response(db, review_session)
