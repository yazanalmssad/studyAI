
import logging

from sqlalchemy.orm import Session

from app.database import engine
from app.models.document import Document
from app.services.document_processing_service import process_document

# Logger für Fehlermeldungen.
logger = logging.getLogger(__name__)


def process_document_background(document_id: int) -> None:
    """
    Verarbeitet ein hochgeladenes PDF im Hintergrund.

    Verwendet eine eigene Datenbank-Session,
    unabhängig von der ursprünglichen Upload-Anfrage.
    """

    # Eigene Datenbank-Session für den Hintergrundtask.
    with Session(engine) as db:

        # Hochgeladenes Dokument laden.
        document = db.get(Document, document_id)

        if document is None:
            logger.warning(
                "Dokument %s nicht gefunden.", document_id
            )
            return

        # Verarbeitungsstatus aktualisieren.
        document.processing_status = "processing"
        db.commit()

        try:
            # PDF verarbeiten und alle Chunks speichern.
            # max_chunks=None bedeutet: keine Testbegrenzung.
            count = process_document(
                db=db,
                document_id=document.id,
                file_path=document.file_path,
                max_chunks=None,
            )

            # Der Processing-Service committet die Chunks. Anschließend den
            # separaten Statuswechsel dauerhaft speichern.
            document.processing_status = "completed"
            db.commit()

            logger.info(
                "Dokument %s verarbeitet: %s Chunks.",
                document_id,
                count,
            )

        except Exception:
            # Eventuelle offene Transaktion zurückrollen.
            db.rollback()

            # Fehlerstatus dauerhaft speichern.
            document.processing_status = "failed"
            db.commit()

            logger.exception(
                "PDF-Verarbeitung fehlgeschlagen: %s",
                document_id,
            )
