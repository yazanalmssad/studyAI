import unittest
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import BackgroundTasks, UploadFile
from sqlalchemy import inspect

from app.models.document import Document
from app.models.subject import Subject
from app.routers import documents as documents_router
from app.schemas.document import DocumentResponse
from app.services import document_background_service


class FakeBackgroundSession:
    """Minimale Session, die die committeten Statuswerte protokolliert."""

    def __init__(self, document):
        self.document = document
        self.committed_statuses = []
        self.rollback_count = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def get(self, model, document_id):
        if model is Document and document_id == self.document.id:
            return self.document
        return None

    def commit(self):
        self.committed_statuses.append(self.document.processing_status)

    def rollback(self):
        self.rollback_count += 1


class FakeUploadSession:
    def __init__(self, user_id):
        self.subject = SimpleNamespace(user_id=user_id)
        self.added_document = None

    def get(self, model, subject_id):
        if model is Subject and subject_id == 7:
            return self.subject
        return None

    def add(self, document):
        self.added_document = document

    def commit(self):
        return None

    def refresh(self, document):
        # Simuliert die von PostgreSQL gelieferten Server-Defaults.
        document.id = 41
        document.processing_status = "pending"
        document.uploaded_at = datetime.now(timezone.utc)

    def rollback(self):
        return None


class DocumentBackgroundStatusTests(unittest.TestCase):
    def test_document_response_includes_processing_status(self):
        response = DocumentResponse.model_validate(
            SimpleNamespace(
                id=21,
                filename="vorlesung.pdf",
                subject_id=7,
                file_size=1024,
                uploaded_at=datetime.now(timezone.utc),
                processing_status="completed",
            )
        )

        self.assertEqual("completed", response.processing_status)
        self.assertIn("processing_status", response.model_dump())

    def test_processing_status_is_mapped(self):
        """Verhindert, dass die Statusspalte erneut außerhalb der Klasse landet."""

        self.assertIn("processing_status", inspect(Document).attrs.keys())

    def test_upload_registers_background_task_after_pending_document(self):
        db = FakeUploadSession(user_id=3)
        tasks = BackgroundTasks()
        user = SimpleNamespace(id=3)
        upload = UploadFile(
            filename="vorlesung.pdf",
            file=BytesIO(b"%PDF-1.4\n%%EOF"),
        )

        with TemporaryDirectory() as upload_dir, patch.object(
            documents_router,
            "UPLOAD_DIR",
            Path(upload_dir),
        ):
            document = documents_router.upload_document(
                subject_id=7,
                background_tasks=tasks,
                file=upload,
                db=db,
                current_user=user,
            )

        self.assertEqual("pending", document.processing_status)
        self.assertEqual(1, len(tasks.tasks))
        self.assertIs(
            document_background_service.process_document_background,
            tasks.tasks[0].func,
        )
        self.assertEqual((41,), tasks.tasks[0].args)

    def test_pending_changes_to_processing_and_completed(self):
        document = SimpleNamespace(
            id=12,
            file_path="test.pdf",
            processing_status="pending",
        )
        db = FakeBackgroundSession(document)

        with patch.object(
            document_background_service,
            "Session",
            return_value=db,
        ), patch.object(
            document_background_service,
            "process_document",
            return_value=8,
        ) as process_document:
            document_background_service.process_document_background(document.id)

        self.assertEqual(
            ["pending", "processing", "completed"],
            ["pending", *db.committed_statuses],
        )
        process_document.assert_called_once_with(
            db=db,
            document_id=12,
            file_path="test.pdf",
            max_chunks=None,
        )
        self.assertEqual(0, db.rollback_count)

    def test_pending_changes_to_processing_and_failed_on_error(self):
        document = SimpleNamespace(
            id=13,
            file_path="defekt.pdf",
            processing_status="pending",
        )
        db = FakeBackgroundSession(document)

        with patch.object(
            document_background_service,
            "Session",
            return_value=db,
        ), patch.object(
            document_background_service,
            "process_document",
            side_effect=RuntimeError("Verarbeitung fehlgeschlagen"),
        ), patch.object(document_background_service.logger, "exception"):
            document_background_service.process_document_background(document.id)

        self.assertEqual(
            ["pending", "processing", "failed"],
            ["pending", *db.committed_statuses],
        )
        self.assertEqual(1, db.rollback_count)


if __name__ == "__main__":
    unittest.main()
