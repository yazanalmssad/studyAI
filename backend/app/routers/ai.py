
from fastapi import APIRouter, Depends, HTTPException
from google.genai.errors import APIError
from pydantic import BaseModel, Field, field_validator

from app.core.dependencies import get_current_user
from app.services.gemini_service import generate_text

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import engine
from app.models.document import Document
from app.models.document_summary import DocumentSummary
from app.models.subject import Subject
from app.schemas.exam import (
    ExamGenerationRequest,
    ExamGenerationResponse,
    ExamQuestionPublic,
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
from app.services.chat_generation_errors import GeminiFailure
from app.services.rag_service import answer_question, answer_subject_question
from app.services.flashcard_service import (
    InvalidFlashcardResponseError,
    NoFlashcardContentError,
    generate_flashcards,
)
from app.services.summarization_service import (
    NoDocumentChunksError,
    summarize_document,
)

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


class DocumentSummaryRequest(BaseModel):
    document_id: int = Field(gt=0)


class DocumentSummarySource(BaseModel):
    page: int = Field(gt=0)


class DocumentSummaryResponse(BaseModel):
    document_id: int
    filename: str
    summary: str = Field(min_length=1)
    sources: list[DocumentSummarySource]


class FlashcardRequest(BaseModel):
    document_id: int = Field(gt=0)
    count: int = Field(default=10, ge=5, le=20)


class FlashcardResponseItem(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    answer: str = Field(min_length=3, max_length=2_000)
    pages: list[int] = Field(min_length=1, max_length=5)

    @field_validator("pages")
    @classmethod
    def flashcard_pages_must_be_positive(cls, pages: list[int]) -> list[int]:
        if any(page < 1 for page in pages):
            raise ValueError("Seitenzahlen müssen positiv sein.")

        return pages


class FlashcardResponse(BaseModel):
    document_id: int
    filename: str
    requested_count: int
    generated_count: int
    flashcards: list[FlashcardResponseItem]


@router.post(
    "/generate-exam",
    response_model=ExamGenerationResponse,
)
def generate_subject_exam(
    request: ExamGenerationRequest,
    current_user=Depends(get_current_user),
):
    """Generiert eine nicht gespeicherte Übungsklausur für ein eigenes Fach."""

    with Session(engine) as db:
        subject = db.scalar(
            select(Subject).where(
                Subject.id == request.subject_id,
                Subject.user_id == current_user.id,
            )
        )

        # Fremde und nicht vorhandene Fächer werden bewusst gleich behandelt.
        if subject is None:
            raise HTTPException(
                status_code=404,
                detail="Studienfach nicht gefunden.",
            )

        try:
            questions = generate_exam(
                db=db,
                user_id=current_user.id,
                subject_id=subject.id,
                requested_count=request.question_count,
                difficulty=request.difficulty,
                question_types=request.question_types,
            )

            return ExamGenerationResponse(
                subject_id=subject.id,
                requested_count=request.question_count,
                generated_count=len(questions),
                questions=[
                    ExamQuestionPublic.model_validate(
                        question.model_dump(
                            exclude={"correct_answers", "sample_answer"}
                        )
                    )
                    for question in questions
                ],
            )

        except NoExamContentError as error:
            raise HTTPException(status_code=409, detail=NO_LEARNING_CONTENT) from error
        except ClassificationUnavailableError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

        except APIError:
            raise HTTPException(
                status_code=503,
                detail="Gemini ist derzeit nicht verfügbar.",
            )

        except InvalidExamResponseError:
            raise HTTPException(
                status_code=502,
                detail="Gemini konnte keine gültigen Klausurfragen erzeugen.",
            )


def _get_owned_document(
    db: Session,
    document_id: int,
    user_id: int,
    for_update: bool = False,
):
    statement = (
        select(Document)
        .join(Subject, Document.subject_id == Subject.id)
        .where(
            Document.id == document_id,
            Subject.user_id == user_id,
        )
    )

    if for_update:
        # Serialisiert Generierungen desselben Dokuments in PostgreSQL.
        statement = statement.with_for_update(of=Document)

    return db.scalar(statement)


def _get_stored_summary(db: Session, document_id: int):
    return db.scalar(
        select(DocumentSummary).where(
            DocumentSummary.document_id == document_id
        )
    )


def _summary_response(document: Document, summary: DocumentSummary):
    return DocumentSummaryResponse(
        document_id=document.id,
        filename=document.filename,
        summary=summary.content,
        sources=summary.sources,
    )


def _generate_document_summary(db: Session, document: Document, user_id: int) -> dict:
    try:
        return summarize_document(
            db=db,
            user_id=user_id,
            document_id=document.id,
            filename=document.filename,
        )

    except NoDocumentChunksError as error:
        raise HTTPException(status_code=409, detail=NO_LEARNING_CONTENT) from error
    except ClassificationUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error

    except APIError:
        raise HTTPException(
            status_code=503,
            detail="Gemini ist derzeit nicht verfügbar.",
        )

    except RuntimeError:
        raise HTTPException(
            status_code=502,
            detail=(
                "Die Dokumentzusammenfassung konnte nicht erstellt werden."
            ),
        )


def _commit_summary(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Die Zusammenfassung konnte nicht gespeichert werden.",
        )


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


@router.post(
    "/generate-flashcards",
    response_model=FlashcardResponse,
)
def generate_document_flashcards(
    request: FlashcardRequest,
    current_user=Depends(get_current_user),
):
    """Generiert Lernkarten aus einem eigenen, fertig verarbeiteten PDF."""

    with Session(engine) as db:
        document = _get_owned_document(
            db=db,
            document_id=request.document_id,
            user_id=current_user.id,
        )

        if document is None:
            raise HTTPException(
                status_code=404,
                detail="Dokument nicht gefunden.",
            )

        if document.processing_status != "completed":
            raise HTTPException(
                status_code=409,
                detail=(
                    "Das Dokument ist noch nicht vollständig verarbeitet."
                ),
            )

        try:
            flashcards = generate_flashcards(
                db=db,
                user_id=current_user.id,
                document_id=document.id,
                requested_count=request.count,
            )

            return FlashcardResponse(
                document_id=document.id,
                filename=document.filename,
                requested_count=request.count,
                generated_count=len(flashcards),
                flashcards=flashcards,
            )

        except NoFlashcardContentError as error:
            raise HTTPException(status_code=409, detail=NO_LEARNING_CONTENT) from error
        except ClassificationUnavailableError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

        except APIError:
            raise HTTPException(
                status_code=503,
                detail="Gemini ist derzeit nicht verfügbar.",
            )

        except InvalidFlashcardResponseError:
            raise HTTPException(
                status_code=502,
                detail="Gemini konnte keine gültigen Lernkarten erzeugen.",
            )


@router.post(
    "/summarize-document",
    response_model=DocumentSummaryResponse,
)
def summarize_pdf_document(
    request: DocumentSummaryRequest,
    current_user=Depends(get_current_user),
):
    """Erstellt eine Lernzusammenfassung eines eigenen, fertigen PDFs."""

    with Session(engine) as db:
        document = _get_owned_document(
            db=db,
            document_id=request.document_id,
            user_id=current_user.id,
            for_update=True,
        )

        # Nicht vorhandene und fremde Dokumente bewusst gleich behandeln.
        if document is None:
            raise HTTPException(
                status_code=404,
                detail="Dokument nicht gefunden.",
            )

        stored_summary = _get_stored_summary(db, document.id)

        # Ein Cache-Treffer benötigt weder einen fertigen Verarbeitungsstatus
        # noch eine verfügbare Gemini-API.
        if stored_summary is not None:
            return _summary_response(document, stored_summary)

        if document.processing_status != "completed":
            raise HTTPException(
                status_code=409,
                detail=(
                    "Das Dokument ist noch nicht vollständig verarbeitet."
                ),
            )

        result = _generate_document_summary(db, document, current_user.id)
        stored_summary = DocumentSummary(
            document_id=document.id,
            content=result["summary"],
            sources=result["sources"],
        )
        db.add(stored_summary)

        try:
            _commit_summary(db)
        except IntegrityError:
            # Zusätzliche Absicherung neben der Dokumentzeilensperre: Sollte
            # parallel bereits gespeichert worden sein, den Cache verwenden.
            concurrent_summary = _get_stored_summary(db, document.id)

            if concurrent_summary is None:
                raise HTTPException(
                    status_code=500,
                    detail="Die Zusammenfassung konnte nicht gespeichert werden.",
                )

            return _summary_response(document, concurrent_summary)

        return _summary_response(document, stored_summary)


@router.get(
    "/document-summary/{document_id}",
    response_model=DocumentSummaryResponse,
)
def get_pdf_document_summary(
    document_id: int,
    current_user=Depends(get_current_user),
):
    """Lädt eine gespeicherte Zusammenfassung ohne Gemini-Aufruf."""

    with Session(engine) as db:
        document = _get_owned_document(
            db=db,
            document_id=document_id,
            user_id=current_user.id,
        )

        if document is None:
            raise HTTPException(
                status_code=404,
                detail="Dokument nicht gefunden.",
            )

        stored_summary = _get_stored_summary(db, document.id)

        if stored_summary is None:
            raise HTTPException(
                status_code=404,
                detail="Für dieses Dokument gibt es noch keine Zusammenfassung.",
            )

        return _summary_response(document, stored_summary)


@router.post(
    "/regenerate-document-summary",
    response_model=DocumentSummaryResponse,
)
def regenerate_pdf_document_summary(
    request: DocumentSummaryRequest,
    current_user=Depends(get_current_user),
):
    """Ersetzt eine Zusammenfassung erst nach erfolgreicher Neuerstellung."""

    with Session(engine) as db:
        document = _get_owned_document(
            db=db,
            document_id=request.document_id,
            user_id=current_user.id,
            for_update=True,
        )

        if document is None:
            raise HTTPException(
                status_code=404,
                detail="Dokument nicht gefunden.",
            )

        if document.processing_status != "completed":
            raise HTTPException(
                status_code=409,
                detail=(
                    "Das Dokument ist noch nicht vollständig verarbeitet."
                ),
            )

        stored_summary = _get_stored_summary(db, document.id)
        result = _generate_document_summary(db, document, current_user.id)

        if stored_summary is None:
            stored_summary = DocumentSummary(document_id=document.id)
            db.add(stored_summary)

        # Erst nach einer vollständigen Gemini-Antwort den bisherigen Inhalt
        # im Sessionzustand ersetzen.
        stored_summary.content = result["summary"]
        stored_summary.sources = result["sources"]

        try:
            _commit_summary(db)
        except IntegrityError:
            raise HTTPException(
                status_code=500,
                detail="Die Zusammenfassung konnte nicht gespeichert werden.",
            )

        return _summary_response(document, stored_summary)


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

        except GeminiFailure as error:
            raise HTTPException(status_code=error.http_status, detail=str(error)) from error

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
