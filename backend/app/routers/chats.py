import logging
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from google.genai.errors import APIError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database import get_db
from app.models.chat import Chat
from app.models.chat_message import ChatMessage
from app.models.subject import Subject
from app.models.user import User
from app.schemas.chat import (
    ChatCreate,
    ChatDetailResponse,
    ChatMessageCreate,
    ChatMessageResponse,
    ChatRename,
    ChatResponse,
    MessageExchangeResponse,
)
from app.services.chat_generation_errors import GeminiFailure
from app.services.rag_service import answer_subject_question


router = APIRouter(prefix="/api/chats", tags=["Chats"])
logger = logging.getLogger("uvicorn.error.studyai.web")

DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]

HISTORY_MESSAGE_LIMIT = 8


def _get_owned_subject(
    db: Session,
    subject_id: int,
    user_id: int,
) -> Subject:
    subject = db.scalar(
        select(Subject).where(
            Subject.id == subject_id,
            Subject.user_id == user_id,
        )
    )

    if subject is None:
        raise HTTPException(
            status_code=404,
            detail="Studienfach nicht gefunden.",
        )

    return subject


def _get_owned_chat(db: Session, chat_id: int, user_id: int) -> Chat:
    chat = db.scalar(
        select(Chat)
        .join(Subject, Chat.subject_id == Subject.id)
        .where(
            Chat.id == chat_id,
            Subject.user_id == user_id,
        )
    )

    if chat is None:
        raise HTTPException(
            status_code=404,
            detail="Chat nicht gefunden.",
        )

    return chat


@router.post("/", response_model=ChatResponse, status_code=status.HTTP_201_CREATED)
def create_chat(
    data: ChatCreate,
    db: DbSession,
    current_user: CurrentUser,
):
    """Erstellt einen neuen Chat in einem eigenen Studienfach."""

    _get_owned_subject(db, data.subject_id, current_user.id)
    chat = Chat(subject_id=data.subject_id, title=data.title)

    try:
        db.add(chat)
        db.commit()
        db.refresh(chat)
    except SQLAlchemyError:
        db.rollback()
        raise

    return chat


@router.get("/subject/{subject_id}", response_model=list[ChatResponse])
def list_subject_chats(
    subject_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    """Listet die Chats eines eigenen Fachs nach letzter Aktivität."""

    _get_owned_subject(db, subject_id, current_user.id)

    statement = (
        select(Chat)
        .where(Chat.subject_id == subject_id)
        .order_by(Chat.updated_at.desc(), Chat.id.desc())
    )

    return db.scalars(statement).all()


@router.get("/{chat_id}", response_model=ChatDetailResponse)
def get_chat(
    chat_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    """Lädt einen eigenen Chat mit chronologisch sortierten Nachrichten."""

    chat = _get_owned_chat(db, chat_id, current_user.id)
    messages = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.chat_id == chat.id)
        .order_by(ChatMessage.created_at, ChatMessage.id)
    ).all()

    return ChatDetailResponse(
        id=chat.id,
        subject_id=chat.subject_id,
        title=chat.title,
        created_at=chat.created_at,
        updated_at=chat.updated_at,
        messages=[
            ChatMessageResponse.model_validate(message)
            for message in messages
        ],
    )


@router.patch("/{chat_id}", response_model=ChatResponse)
def rename_chat(
    chat_id: int,
    data: ChatRename,
    db: DbSession,
    current_user: CurrentUser,
):
    """Benennt einen eigenen Chat um."""

    chat = _get_owned_chat(db, chat_id, current_user.id)
    chat.title = data.title
    chat.updated_at = datetime.now(timezone.utc)

    try:
        db.commit()
        db.refresh(chat)
    except SQLAlchemyError:
        db.rollback()
        raise

    return chat


@router.delete("/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_chat(
    chat_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    """Löscht einen eigenen Chat inklusive seiner Nachrichten."""

    chat = _get_owned_chat(db, chat_id, current_user.id)

    try:
        db.delete(chat)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise

    return None


@router.post(
    "/{chat_id}/messages",
    response_model=MessageExchangeResponse,
    status_code=status.HTTP_201_CREATED,
)
def send_message(
    chat_id: int,
    data: ChatMessageCreate,
    db: DbSession,
    current_user: CurrentUser,
):
    """Erzeugt und speichert eine quellenbasierte RAG-Antwort."""

    chat = _get_owned_chat(db, chat_id, current_user.id)
    logger.debug("chat_web allow_web_search=%s", data.allow_web_search)

    try:
        # Die letzten Nachrichten werden rückwärts effizient begrenzt und
        # anschließend wieder in chronologische Reihenfolge gebracht.
        recent_messages = db.scalars(
            select(ChatMessage)
            .where(ChatMessage.chat_id == chat.id)
            .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
            .limit(HISTORY_MESSAGE_LIMIT)
        ).all()
        recent_messages.reverse()

        history = [
            {"role": message.role, "content": message.content}
            for message in recent_messages
        ]

        # RAG und Gemini laufen vor den Datenbankänderungen. Bei einem Fehler
        # wird deshalb weder die Nutzerfrage noch eine Teilantwort gespeichert.
        result = answer_subject_question(
            db=db,
            question=data.content,
            subject_id=chat.subject_id,
            top_k=5,
            conversation_history=history,
            allow_web_search=data.allow_web_search,
        )

        user_message = ChatMessage(
            chat_id=chat.id,
            role="user",
            content=data.content,
            sources=[],
        )
        assistant_message = ChatMessage(
            chat_id=chat.id,
            role="assistant",
            content=result["answer"],
            sources=result["sources"],
        )

        chat.updated_at = datetime.now(timezone.utc)
        db.add_all([user_message, assistant_message])
        db.commit()
        logger.debug("chat_web messages=committed sources=%d", len(result["sources"]))
        db.refresh(user_message)
        db.refresh(assistant_message)

    except GeminiFailure as error:
        db.rollback()
        raise HTTPException(status_code=error.http_status, detail=str(error)) from error

    except APIError as error:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Gemini ist derzeit nicht verfügbar.",
        ) from error

    except RuntimeError as error:
        db.rollback()
        raise HTTPException(
            status_code=502,
            detail="Die RAG-Antwort konnte nicht erstellt werden.",
        ) from error

    except SQLAlchemyError:
        db.rollback()
        raise

    return MessageExchangeResponse(
        user_message=ChatMessageResponse.model_validate(user_message),
        assistant_message=ChatMessageResponse.model_validate(
            assistant_message
        ),
    )
