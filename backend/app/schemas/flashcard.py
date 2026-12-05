from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FlashcardDeckCreate(BaseModel):
    document_id: int = Field(gt=0)
    count: int = Field(default=10, ge=5, le=20)
    title: str | None = Field(default=None, max_length=200)

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None

        title = value.strip()

        if not title:
            raise ValueError("Der Titel darf nicht leer sein.")

        return title


class FlashcardResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    deck_id: int
    question: str
    answer: str
    pages: list[int]
    position: int


class FlashcardDeckResponse(BaseModel):
    id: int
    document_id: int
    title: str
    card_count: int
    created_at: datetime
    updated_at: datetime


class FlashcardDeckDetailResponse(FlashcardDeckResponse):
    cards: list[FlashcardResponse]


class StudySessionStart(BaseModel):
    restart_active: bool = False


class StudyAnswerCreate(BaseModel):
    flashcard_id: int = Field(gt=0)
    known: bool


class StudySessionCard(FlashcardResponse):
    known: bool | None = None
    answered_at: datetime | None = None


class StudySessionResponse(BaseModel):
    id: int
    deck_id: int
    source_session_id: int | None
    mode: Literal["full", "review"]
    status: Literal["active", "completed", "abandoned"]
    started_at: datetime
    completed_at: datetime | None
    total_count: int
    answered_count: int
    known_count: int
    unknown_count: int
    progress_percent: float
    success_rate: float | None


class StudySessionDetailResponse(StudySessionResponse):
    cards: list[StudySessionCard]
