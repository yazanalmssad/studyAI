
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DocumentResponse(BaseModel):
    # Erlaubt Pydantic, Daten aus SQLAlchemy-Objekten auszulesen.
    model_config = ConfigDict(from_attributes=True)

    # Eindeutige Dokument-ID aus PostgreSQL.
    id: int

    # Ursprünglicher Dateiname der hochgeladenen PDF.
    filename: str

    # ID des Studienfachs, zu dem das Dokument gehört.
    subject_id: int

    # Dateigröße in Bytes.
    file_size: int

    # Zeitpunkt, zu dem das Dokument hochgeladen wurde.
    uploaded_at: datetime

    # Aktueller Stand der automatischen RAG-Verarbeitung.
    processing_status: str
