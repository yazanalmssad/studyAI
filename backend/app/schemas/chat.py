from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChatTitle(BaseModel):
    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str) -> str:
        title = value.strip()

        if not title:
            raise ValueError("Der Chat-Titel darf nicht leer sein.")

        return title


class ChatCreate(ChatTitle):
    subject_id: int = Field(gt=0)


class ChatRename(ChatTitle):
    pass


class ChatSource(BaseModel):
    # Ältere JSONB-Einträge enthalten ausschließlich PDF-Quellen ohne Typ.
    type: Literal["pdf"] = "pdf"
    chunk_id: int
    document_id: int
    filename: str
    page: int
    text: str


class WebSource(BaseModel):
    type: Literal["web"]
    title: str
    url: str
    text: str


class ChatMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    allow_web_search: bool = Field(default=False, strict=True)

    @field_validator("content")
    @classmethod
    def content_must_not_be_blank(cls, value: str) -> str:
        content = value.strip()

        if not content:
            raise ValueError("Die Nachricht darf nicht leer sein.")

        return content


class ChatMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    chat_id: int
    role: Literal["user", "assistant"]
    content: str
    sources: list[ChatSource | WebSource]
    created_at: datetime


class ChatResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    subject_id: int
    title: str
    created_at: datetime
    updated_at: datetime


class ChatDetailResponse(ChatResponse):
    messages: list[ChatMessageResponse]


class MessageExchangeResponse(BaseModel):
    user_message: ChatMessageResponse
    assistant_message: ChatMessageResponse
