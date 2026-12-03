
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, BackgroundTasks
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.document import Document
from app.models.subject import Subject
from app.schemas.document import DocumentResponse
from sqlalchemy import select
from app.core.dependencies import get_current_user
from app.models.user import User

from app.services.document_background_service import (
    process_document_background,
)

# Alle Dokumenten-Endpunkte benötigen einen gültigen JWT.
router = APIRouter(
    prefix="/api/documents",
    tags=["Documents"],
    dependencies=[Depends(get_current_user)]
)

# Upload-Ordner unabhängig vom aktuellen Terminalverzeichnis bestimmen.
UPLOAD_DIR = Path(__file__).resolve().parents[2] / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Maximale Dateigröße: 20 MB.
MAX_FILE_SIZE = 20 * 1024 * 1024


@router.post("/{subject_id}", response_model=DocumentResponse, status_code=201)
def upload_document(
    subject_id: int,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)

):
    # Prüfen, ob das ausgewählte Studienfach existiert
    # und unserem vorläufigen Testbenutzer gehört.
    subject = db.get(Subject, subject_id)

    if subject is None or subject.user_id != current_user.id:
        raise HTTPException(
            status_code=404,
            detail="Studienfach nicht gefunden"
        )

    # Prüfen, ob die hochgeladene Datei eine PDF ist.
    filename = Path(file.filename or "").name

    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Nur PDF-Dateien sind erlaubt"
        )

    # Datei einlesen und maximale Dateigröße prüfen.
    content = file.file.read(MAX_FILE_SIZE + 1)

    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Die PDF darf maximal 20 MB groß sein"
        )

    # Prüfen, ob die Datei mit der PDF-Kennung beginnt.
    # Eine vollständige PDF-Validierung erfolgt später.
    if not content.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400,
            detail="Die Datei ist keine gültige PDF"
        )

    # Eindeutigen Dateinamen erzeugen, damit sich
    # hochgeladene Dateien nicht gegenseitig überschreiben.
    stored_filename = f"{uuid4().hex}.pdf"
    file_path = UPLOAD_DIR / stored_filename

    try:
        # PDF-Datei im lokalen Upload-Ordner speichern.
        file_path.write_bytes(content)

        # Dokumentinformationen für PostgreSQL erstellen.
        document = Document(
            filename=filename,
            file_path=str(file_path),
            subject_id=subject_id,
            file_size=len(content)
        )

        # Metadaten dauerhaft in der Datenbank speichern.
        db.add(document)
        db.commit()
        db.refresh(document)

        # Hintergrundtask zur PDF-Verarbeitung starten.
        background_tasks.add_task(process_document_background, document.id)

        return document

    except Exception:
        # Bei einem Fehler die Datenbanktransaktion zurücksetzen.
        db.rollback()

        # Bereits gespeicherte Datei wieder entfernen.
        file_path.unlink(missing_ok=True)

        # Fehler an FastAPI weitergeben.
        raise


@router.get(
    "/subject/{subject_id}",
    response_model=list[DocumentResponse]
)
def get_documents(
    subject_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Prüfen, ob das Studienfach existiert und
    # unserem vorläufigen Testbenutzer gehört.
    subject = db.get(Subject, subject_id)

    if subject is None or subject.user_id != current_user.id:
        raise HTTPException(
            status_code=404,
            detail="Studienfach nicht gefunden"
        )

    # Alle Dokumente des Studienfachs aus PostgreSQL laden.
    statement = (
        select(Document)
        .where(Document.subject_id == subject_id)
        .order_by(Document.uploaded_at.desc())
    )

    documents = db.scalars(statement).all()

    # Die Dokumentliste als JSON zurückgeben.
    # Ist das Fach leer, wird eine leere Liste [] zurückgegeben.
    return documents


@router.delete("/{document_id}", status_code=204)
def delete_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Das Dokument anhand seiner ID aus PostgreSQL laden.
    document = db.get(Document, document_id)

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Dokument nicht gefunden"
        )

    # Prüfen, ob das zugehörige Fach unserem Testbenutzer gehört.
    # Später ersetzen wir die feste Benutzer-ID durch den Login.
    subject = db.get(Subject, document.subject_id)

    if subject is None or subject.user_id != current_user.id:
        raise HTTPException(
            status_code=404,
            detail="Dokument nicht gefunden"
        )

    # Internen Speicherpfad der hochgeladenen PDF ermitteln.
    file_path = Path(document.file_path)

    # Zuerst den Datenbankeintrag löschen.
    # Falls die Datenbank einen Fehler meldet, bleibt die PDF erhalten.
    db.delete(document)
    db.commit()

    # Anschließend die zugehörige Datei lokal entfernen.
    file_path.unlink(missing_ok=True)

    # Erfolgreich gelöscht: HTTP 204 ohne Antwortinhalt.
    return None

