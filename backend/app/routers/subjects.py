
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pathlib import Path
from sqlalchemy import select
from app.models.document import Document
from app.database import get_db
from app.models.subject import Subject
from app.models.user import User
from app.schemas.subject import SubjectCreate, SubjectResponse

router = APIRouter(prefix="/api/subjects", tags=["Subjects"])


@router.post("/", response_model=SubjectResponse, status_code=201)
def create_subject(
    data: SubjectCreate,
    db: Session = Depends(get_db)
):
    # Vorübergehend verwenden wir Benutzer-ID 1.
    # Später kommt diese aus der Anmeldung.
    user = db.get(User, 1)

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="Testbenutzer mit ID 1 existiert noch nicht"
        )

    subject = Subject(
        name=data.name,
        user_id=user.id
    )

    db.add(subject)
    db.commit()
    db.refresh(subject)

    return subject

@router.get("/", response_model=list[SubjectResponse])
def get_subjects(db: Session = Depends(get_db)):
    # Vorübergehend Benutzer-ID 1 verwenden
    subjects = (
        db.query(Subject)
        .filter(Subject.user_id == 1)
        .all()
    )

    return subjects



@router.delete("/{subject_id}", status_code=204)
def delete_subject(
    subject_id: int,
    db: Session = Depends(get_db)
):
    # Studienfach anhand seiner ID suchen.
    subject = db.get(Subject, subject_id)

    # Prüfen, ob das Fach unserem Testbenutzer gehört.
    # Später ersetzen wir die feste ID durch die Anmeldung.
    if subject is None or subject.user_id != 1:
        raise HTTPException(
            status_code=404,
            detail="Studienfach nicht gefunden"
        )

    # Alle PDF-Dokumente des Studienfachs abrufen.
    documents = db.scalars(
        select(Document).where(
            Document.subject_id == subject_id
        )
    ).all()

    # Speicherorte der PDFs merken.
    file_paths = [
        Path(document.file_path)
        for document in documents
    ]

    try:
        # Zuerst alle zugehörigen Dokumenteinträge löschen.
        for document in documents:
            db.delete(document)

        # Anschließend das Studienfach löschen.
        db.delete(subject)

        # Alle Datenbankänderungen gemeinsam speichern.
        db.commit()

    except Exception:
        # Bei einem Datenbankfehler Änderungen zurücksetzen.
        db.rollback()
        raise

    # Nach erfolgreicher Datenbankänderung
    # die PDF-Dateien aus dem lokalen Speicher entfernen.
    for file_path in file_paths:
        file_path.unlink(missing_ok=True)

    # Erfolgreich gelöscht: HTTP 204.
    return None



@router.put("/{subject_id}", response_model=SubjectResponse)
def update_subject(
    subject_id: int,
    data: SubjectCreate,
    db: Session = Depends(get_db)
):
    # Das Studienfach anhand seiner ID suchen.
    subject = db.get(Subject, subject_id)

    # Prüfen, ob das Fach existiert und dem Testbenutzer gehört.
    # Später ersetzen wir die feste ID durch den angemeldeten Benutzer.
    if subject is None or subject.user_id != 1:
        raise HTTPException(
            status_code=404,
            detail="Studienfach nicht gefunden"
        )

    # Den bisherigen Fachnamen durch den neuen Namen ersetzen.
    subject.name = data.name

    # Die Änderung dauerhaft in PostgreSQL speichern.
    db.commit()

    # Die aktualisierten Daten erneut aus der Datenbank laden.
    db.refresh(subject)

    # Das aktualisierte Fach als JSON zurückgeben.
    return subject
