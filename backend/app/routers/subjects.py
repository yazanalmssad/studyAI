
from typing import Annotated
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database import get_db
from app.models.user import User
from app.models.subject import Subject
from app.models.document import Document
from app.schemas.subject import SubjectCreate, SubjectResponse


# Alle Endpunkte benötigen einen gültigen JWT.
router = APIRouter(
    prefix="/api/subjects",
    tags=["Subjects"],
    dependencies=[Depends(get_current_user)]
)

# Wiederverwendbare Abhängigkeiten für Datenbank und Benutzer.
DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.post("/", response_model=SubjectResponse, status_code=201)
def create_subject(data: SubjectCreate, db: DbSession, current_user: CurrentUser):
    """Erstellt ein Studienfach für den angemeldeten Benutzer."""

    # Benutzer-ID aus dem überprüften JWT verwenden.
    subject = Subject(name=data.name, user_id=current_user.id)

    db.add(subject)
    db.commit()
    db.refresh(subject)

    return subject


@router.get("/", response_model=list[SubjectResponse])
def get_subjects(db: DbSession, current_user: CurrentUser):
    """Lädt ausschließlich die Fächer des angemeldeten Benutzers."""

    # Benutzerfilter verhindert Zugriff auf fremde Fächer.
    statement = (
        select(Subject)
        .where(Subject.user_id == current_user.id)
        .order_by(Subject.id)
    )

    return db.scalars(statement).all()


@router.put("/{subject_id}", response_model=SubjectResponse)
def update_subject(
    subject_id: int,
    data: SubjectCreate,
    db: DbSession,
    current_user: CurrentUser
):
    """Benennt ein eigenes Studienfach um."""

    subject = db.get(Subject, subject_id)

    # Fremde und nicht vorhandene Fächer gleich behandeln.
    if subject is None or subject.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Studienfach nicht gefunden")

    subject.name = data.name

    db.commit()
    db.refresh(subject)

    return subject


@router.delete("/{subject_id}", status_code=204)
def delete_subject(subject_id: int, db: DbSession, current_user: CurrentUser):
    """Löscht ein eigenes Fach inklusive zugehöriger PDF-Dokumente."""

    subject = db.get(Subject, subject_id)

    # Nur der Eigentümer darf das Studienfach löschen.
    if subject is None or subject.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Studienfach nicht gefunden")

    # Alle zugehörigen Dokumente aus PostgreSQL abrufen.
    documents = db.scalars(
        select(Document).where(Document.subject_id == subject_id)
    ).all()

    # Zugehörige Dateipfade vor dem Löschen merken.
    file_paths = [Path(document.file_path) for document in documents]

    try:
        # Dokumenteinträge zuerst löschen, da sie
        # über einen Fremdschlüssel mit dem Fach verbunden sind.
        for document in documents:
            db.delete(document)

        # Anschließend das Studienfach löschen.
        db.delete(subject)

        # Änderungen gemeinsam in PostgreSQL speichern.
        db.commit()

    except Exception:
        # Bei Datenbankfehlern die Transaktion zurücksetzen.
        db.rollback()
        raise

    # PDF-Dateien nach erfolgreichem Datenbank-Commit entfernen.
    for file_path in file_paths:
        file_path.unlink(missing_ok=True)

    return None
