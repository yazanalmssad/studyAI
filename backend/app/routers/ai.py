
from fastapi import APIRouter, Depends, HTTPException
from google.genai.errors import APIError
from pydantic import BaseModel, Field, field_validator

from app.core.dependencies import get_current_user
from app.services.gemini_service import generate_text

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import engine
from app.models.document import Document
from app.models.subject import Subject
from app.services.rag_service import answer_question, answer_subject_question

# Router für KI-Funktionen erstellen.
router = APIRouter(
    prefix="/api/ai",
    tags=["AI"]
)


# Datenmodell für eingehende KI-Anfragen.
class AIRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)


# Datenmodell für die KI-Antwort.
class AIResponse(BaseModel):
    answer: str


# Anfrage für Fragen zu hochgeladenen PDFs.
class RAGRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    document_id: int = Field(gt=0)


# Quelle einer RAG-Antwort.
class RAGSource(BaseModel):
    chunk_id: int
    page: int
    text: str


# Antwort mit den gefundenen Quellen.
class RAGResponse(BaseModel):
    answer: str
    sources: list[RAGSource]


class SubjectRAGRequest(BaseModel):
    subject_id: int = Field(gt=0)
    question: str = Field(min_length=1, max_length=4000)

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, value: str) -> str:
        question = value.strip()

        if not question:
            raise ValueError("Die Frage darf nicht leer sein.")

        return question


class SubjectRAGSource(BaseModel):
    chunk_id: int
    document_id: int
    filename: str
    page: int
    text: str


class SubjectRAGResponse(BaseModel):
    answer: str
    sources: list[SubjectRAGSource]


# Geschützter Endpunkt für einfache KI-Anfragen.
@router.post("/generate", response_model=AIResponse)
def generate_ai_response(
    request: AIRequest,
    current_user=Depends(get_current_user),
):
    try:
        # Prompt an unseren Gemini-Service weitergeben.
        answer = generate_text(request.prompt)

        # Antwort an das Frontend zurückgeben.
        return AIResponse(answer=answer)

    except APIError:
        # Fehler der externen Gemini API behandeln.
        raise HTTPException(
            status_code=503,
            detail="Gemini ist derzeit nicht verfügbar."
        )

    except RuntimeError:
        # Fehlende oder ungültige Textantwort behandeln.
        raise HTTPException(
            status_code=502,
            detail="Gemini konnte keine gültige Antwort erzeugen."
        )


@router.post("/ask", response_model=RAGResponse)
def ask_document(
    request: RAGRequest,
    current_user=Depends(get_current_user),
):
    """Beantwortet eine Frage zu einem eigenen PDF-Dokument."""

    # Bestehende Datenbankverbindung verwenden.
    with Session(engine) as db:

        # Dokument nur auswählen, wenn sein Fach
        # dem angemeldeten Benutzer gehört.
        document = db.scalar(
            select(Document)
            .join(Subject, Document.subject_id == Subject.id)
            .where(
                Document.id == request.document_id,
                Subject.user_id == current_user.id,
            )
        )

        if document is None:
            raise HTTPException(
                status_code=404,
                detail="Dokument nicht gefunden.",
            )

        try:
            # RAG-Service für das ausgewählte Dokument aufrufen.
            result = answer_question(
                db=db,
                question=request.question,
                document_id=document.id,
                top_k=3,
            )

            # KI-Antwort und Quellen zurückgeben.
            return RAGResponse(**result)

        except APIError:
            raise HTTPException(
                status_code=503,
                detail="Gemini ist derzeit nicht verfügbar.",
            )

        except RuntimeError:
            raise HTTPException(
                status_code=502,
                detail="Die RAG-Antwort konnte nicht erstellt werden.",
            )


@router.post("/ask-subject", response_model=SubjectRAGResponse)
def ask_subject(
    request: SubjectRAGRequest,
    current_user=Depends(get_current_user),
):
    """Beantwortet eine Frage anhand aller fertigen PDFs eines eigenen Fachs."""

    with Session(engine) as db:
        # Fremde und nicht vorhandene Fächer werden identisch behandelt,
        # damit keine Fachinformationen anderer Benutzer offengelegt werden.
        subject = db.scalar(
            select(Subject).where(
                Subject.id == request.subject_id,
                Subject.user_id == current_user.id,
            )
        )

        if subject is None:
            raise HTTPException(
                status_code=404,
                detail="Studienfach nicht gefunden.",
            )

        try:
            result = answer_subject_question(
                db=db,
                question=request.question,
                subject_id=subject.id,
                top_k=5,
            )

            return SubjectRAGResponse(**result)

        except APIError:
            raise HTTPException(
                status_code=503,
                detail="Gemini ist derzeit nicht verfügbar.",
            )

        except RuntimeError:
            raise HTTPException(
                status_code=502,
                detail="Die RAG-Antwort konnte nicht erstellt werden.",
            )
