import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from google.genai.errors import APIError
from pydantic import ValidationError
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.database import Base
from app.models.document import Document
from app.models.document_summary import DocumentSummary
from app.models.subject import Subject
from app.models.user import User
from app.routers import ai
from app.services import summarization_service


class FakeScalarResult:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class FakeSummarySession:
    def __init__(self, chunks):
        self.chunks = chunks
        self.statement = None

    def execute(self, statement):
        self.statement = statement
        return FakeScalarResult([(chunk, "RAG.pdf") for chunk in self.chunks])


def make_chunk(chunk_index, page, text):
    return SimpleNamespace(
        id=chunk_index + 1,
        document_id=17,
        content_type="educational",
        chunk_index=chunk_index,
        page=page,
        text=text,
    )


class SummarizationServiceTests(unittest.TestCase):
    def test_short_document_uses_all_chunks_in_database_order(self):
        db = FakeSummarySession([
            make_chunk(0, 2, "Erster Inhalt"),
            make_chunk(1, 3, "Zweiter Inhalt"),
        ])

        with patch.object(
            summarization_service.client.models,
            "generate_content",
            return_value=SimpleNamespace(
                text="# Vorlesung\n\n## Überblick\nInhalt [Seite 2]"
            ),
        ) as generate_content:
            result = summarization_service.summarize_document(
                db=db,
                user_id=3,
                document_id=17,
                filename="Vorlesung.pdf",
            )

        prompt = generate_content.call_args.kwargs["contents"]
        self.assertLess(prompt.index("Erster Inhalt"), prompt.index("Zweiter Inhalt"))
        self.assertEqual([{"page": 2}, {"page": 3}], result["sources"])
        self.assertIn("[Seite 2]", result["summary"])

        compiled = db.statement.compile(dialect=postgresql.dialect())
        self.assertIn("document_chunks.document_id", str(compiled))
        self.assertIn("ORDER BY document_chunks.chunk_index", str(compiled))
        self.assertIn(17, compiled.params.values())

    def test_long_document_processes_every_source_group(self):
        chunks = [
            make_chunk(0, 1, "MARKER_EINS_" * 5),
            make_chunk(1, 2, "MARKER_ZWEI_" * 5),
            make_chunk(2, 3, "MARKER_DREI_" * 5),
        ]
        db = FakeSummarySession(chunks)
        responses = [
            SimpleNamespace(text="Teil A [Seite 1]"),
            SimpleNamespace(text="Teil B [Seite 2]"),
            SimpleNamespace(text="Teil C [Seite 3]"),
            SimpleNamespace(
                text="# Gesamt\n\n## Überblick\nAlle Teile [Seite 1] [Seite 2] [Seite 3]"
            ),
        ]

        with patch.object(
            summarization_service,
            "MAX_SOURCE_GROUP_CHARS",
            90,
        ), patch.object(
            summarization_service.client.models,
            "generate_content",
            side_effect=responses,
        ) as generate_content:
            result = summarization_service.summarize_document(
                db=db,
                user_id=3,
                document_id=17,
                filename="Lang.pdf",
            )

        self.assertEqual(4, generate_content.call_count)
        source_prompts = [
            call.kwargs["contents"]
            for call in generate_content.call_args_list[:3]
        ]
        combined_source_prompts = "\n".join(source_prompts)
        self.assertEqual(5, combined_source_prompts.count("MARKER_EINS_"))
        self.assertEqual(5, combined_source_prompts.count("MARKER_ZWEI_"))
        self.assertEqual(5, combined_source_prompts.count("MARKER_DREI_"))
        self.assertEqual(
            [{"page": 1}, {"page": 2}, {"page": 3}],
            result["sources"],
        )

    def test_exact_chunk_overlap_is_not_sent_twice(self):
        overlap = "dieser Text ist eine exakte Chunk-Ueberlappung mit Inhalt"
        db = FakeSummarySession([
            make_chunk(0, 4, f"Anfang {overlap}"),
            make_chunk(1, 4, f"{overlap} Ende"),
        ])

        with patch.object(
            summarization_service.client.models,
            "generate_content",
            return_value=SimpleNamespace(text="# Thema\n\nText [Seite 4]"),
        ) as generate_content:
            summarization_service.summarize_document(
                db=db,
                user_id=3,
                document_id=17,
                filename="Overlap.pdf",
            )

        prompt = generate_content.call_args.kwargs["contents"]
        self.assertEqual(1, prompt.count(overlap))
        self.assertIn("Anfang", prompt)
        self.assertIn("Ende", prompt)

    def test_no_chunks_does_not_call_gemini(self):
        db = FakeSummarySession([])

        with patch.object(
            summarization_service.client.models,
            "generate_content",
        ) as generate_content:
            with self.assertRaises(
                summarization_service.NoDocumentChunksError
            ):
                summarization_service.summarize_document(
                    db=db,
                    user_id=3,
                    document_id=17,
                    filename="Leer.pdf",
                )

        generate_content.assert_not_called()

    def test_empty_gemini_response_is_rejected(self):
        db = FakeSummarySession([make_chunk(0, 1, "Inhalt")])

        with patch.object(
            summarization_service.client.models,
            "generate_content",
            return_value=SimpleNamespace(text="  "),
        ):
            with self.assertRaises(RuntimeError):
                summarization_service.summarize_document(
                    db=db,
                    user_id=3,
                    document_id=17,
                    filename="Leer.pdf",
                )

    def test_invented_page_reference_is_rejected(self):
        db = FakeSummarySession([make_chunk(0, 1, "Inhalt")])

        with patch.object(
            summarization_service.client.models,
            "generate_content",
            return_value=SimpleNamespace(text="Inhalt [Seite 99]"),
        ):
            with self.assertRaises(RuntimeError):
                summarization_service.summarize_document(
                    db=db,
                    user_id=3,
                    document_id=17,
                    filename="Quelle.pdf",
                )


class SummarizationRouterTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(
            self.engine,
            tables=[
                User.__table__,
                Subject.__table__,
                Document.__table__,
                DocumentSummary.__table__,
            ],
        )
        self.db = Session(self.engine, expire_on_commit=False)
        self.user = User(email="student@example.com", password_hash="hash")
        self.other_user = User(email="other@example.com", password_hash="hash")
        self.db.add_all([self.user, self.other_user])
        self.db.flush()

        self.subject = Subject(name="KI", user_id=self.user.id)
        self.other_subject = Subject(name="Fremd", user_id=self.other_user.id)
        self.db.add_all([self.subject, self.other_subject])
        self.db.flush()

        self.document = self._new_document(self.subject.id, "Vorlesung.pdf")
        self.foreign_document = self._new_document(
            self.other_subject.id,
            "Fremd.pdf",
        )
        self.db.commit()

        self.session_patch = patch.object(
            ai,
            "Session",
            side_effect=lambda _engine: Session(
                self.engine,
                expire_on_commit=False,
            ),
        )
        self.session_patch.start()

    def tearDown(self):
        self.session_patch.stop()
        self.db.close()
        self.engine.dispose()

    def _new_document(self, subject_id, filename, status="completed"):
        document = Document(
            filename=filename,
            file_path=f"C:/uploads/{filename}",
            subject_id=subject_id,
            file_size=1024,
            processing_status=status,
        )
        self.db.add(document)
        self.db.flush()
        return document

    def _stored_summary(self):
        self.db.expire_all()
        return self.db.scalar(
            select(DocumentSummary).where(
                DocumentSummary.document_id == self.document.id
            )
        )

    def _create_summary(self, content="# Vorlesung\n\nInhalt [Seite 2]"):
        return DocumentSummary(
            document_id=self.document.id,
            content=content,
            sources=[{"page": 2}],
        )

    def test_first_generation_is_saved_and_reused_without_gemini(self):
        generated = {
            "summary": "# Vorlesung\n\nInhalt [Seite 2]",
            "sources": [{"page": 2}],
        }

        with patch.object(
            ai,
            "summarize_document",
            return_value=generated,
        ) as summarize_document:
            first = ai.summarize_pdf_document(
                request=ai.DocumentSummaryRequest(document_id=self.document.id),
                current_user=self.user,
            )
            second = ai.summarize_pdf_document(
                request=ai.DocumentSummaryRequest(document_id=self.document.id),
                current_user=self.user,
            )

        self.assertEqual(generated["summary"], first.summary)
        self.assertEqual(first.summary, second.summary)
        self.assertEqual(2, first.sources[0].page)
        summarize_document.assert_called_once()
        self.assertEqual(
            1,
            self.db.scalar(select(func.count(DocumentSummary.id))),
        )
        self.assertEqual(generated["summary"], self._stored_summary().content)

    def test_get_loads_stored_summary_without_gemini(self):
        stored = self._create_summary()
        self.db.add(stored)
        self.db.commit()

        with patch.object(ai, "summarize_document") as summarize_document:
            response = ai.get_pdf_document_summary(
                document_id=self.document.id,
                current_user=self.user,
            )

        summarize_document.assert_not_called()
        self.assertEqual(stored.content, response.summary)
        self.assertEqual(self.document.filename, response.filename)

    def test_get_without_stored_summary_returns_404(self):
        with self.assertRaises(HTTPException) as raised:
            ai.get_pdf_document_summary(
                document_id=self.document.id,
                current_user=self.user,
            )

        self.assertEqual(404, raised.exception.status_code)

    def test_regeneration_replaces_existing_summary(self):
        old_summary = self._create_summary("# Alt\n\nAlt [Seite 2]")
        self.db.add(old_summary)
        self.db.commit()
        generated = {
            "summary": "# Neu\n\nNeu [Seite 3]",
            "sources": [{"page": 3}],
        }

        with patch.object(
            ai,
            "summarize_document",
            return_value=generated,
        ) as summarize_document:
            response = ai.regenerate_pdf_document_summary(
                request=ai.DocumentSummaryRequest(document_id=self.document.id),
                current_user=self.user,
            )

        self.assertEqual(generated["summary"], response.summary)
        self.assertEqual(generated["summary"], self._stored_summary().content)
        self.assertEqual([{"page": 3}], self._stored_summary().sources)
        self.assertEqual(1, summarize_document.call_count)

    def test_regeneration_error_preserves_existing_summary(self):
        old_content = "# Alt\n\nBleibt erhalten [Seite 2]"
        self.db.add(self._create_summary(old_content))
        self.db.commit()

        with patch.object(
            ai,
            "summarize_document",
            side_effect=APIError(503, {"error": {"message": "offline"}}),
        ):
            with self.assertRaises(HTTPException) as raised:
                ai.regenerate_pdf_document_summary(
                    request=ai.DocumentSummaryRequest(
                        document_id=self.document.id
                    ),
                    current_user=self.user,
                )

        self.assertEqual(503, raised.exception.status_code)
        self.assertEqual(old_content, self._stored_summary().content)

    def test_unprocessed_document_is_rejected_but_cache_stays_readable(self):
        self.document.processing_status = "processing"
        self.db.commit()

        with patch.object(ai, "summarize_document") as summarize_document:
            with self.assertRaises(HTTPException) as raised:
                ai.summarize_pdf_document(
                    request=ai.DocumentSummaryRequest(
                        document_id=self.document.id
                    ),
                    current_user=self.user,
                )

        self.assertEqual(409, raised.exception.status_code)
        summarize_document.assert_not_called()

        self.db.add(self._create_summary())
        self.db.commit()

        with patch.object(ai, "summarize_document") as summarize_document:
            cached = ai.summarize_pdf_document(
                request=ai.DocumentSummaryRequest(document_id=self.document.id),
                current_user=self.user,
            )

        self.assertIn("Inhalt", cached.summary)
        summarize_document.assert_not_called()

    def test_foreign_document_is_hidden_from_all_summary_endpoints(self):
        calls = (
            lambda: ai.summarize_pdf_document(
                request=ai.DocumentSummaryRequest(
                    document_id=self.foreign_document.id
                ),
                current_user=self.user,
            ),
            lambda: ai.get_pdf_document_summary(
                document_id=self.foreign_document.id,
                current_user=self.user,
            ),
            lambda: ai.regenerate_pdf_document_summary(
                request=ai.DocumentSummaryRequest(
                    document_id=self.foreign_document.id
                ),
                current_user=self.user,
            ),
        )

        with patch.object(ai, "summarize_document") as summarize_document:
            for call in calls:
                with self.subTest(call=call), self.assertRaises(
                    HTTPException
                ) as raised:
                    call()
                self.assertEqual(404, raised.exception.status_code)

        summarize_document.assert_not_called()

    def test_deleting_document_cascades_to_summary(self):
        self.db.add(self._create_summary())
        self.db.commit()
        self.db.delete(self.document)
        self.db.commit()

        count = self.db.scalar(select(func.count(DocumentSummary.id)))
        self.assertEqual(0, count)

    def _assert_summary_after_delete_and_reupload(self, new_filename):
        old_document_id = self.document.id
        self.db.add(self._create_summary())
        self.db.commit()
        self.db.delete(self.document)
        self.db.commit()

        new_document = self._new_document(self.subject.id, new_filename)
        self.db.commit()
        self.assertNotEqual(old_document_id, new_document.id)

        # Der GET-404 ist für ein neues Dokument ohne Zusammenfassung korrekt.
        with self.assertRaises(HTTPException) as missing_summary:
            ai.get_pdf_document_summary(
                document_id=new_document.id,
                current_user=self.user,
            )
        self.assertEqual(404, missing_summary.exception.status_code)
        self.assertIn("noch keine Zusammenfassung", missing_summary.exception.detail)

        generated = {
            "summary": f"# {new_filename}\n\nNeuer Inhalt [Seite 1]",
            "sources": [{"page": 1}],
        }

        with patch.object(
            ai,
            "summarize_document",
            return_value=generated,
        ) as summarize_document:
            response = ai.summarize_pdf_document(
                request=ai.DocumentSummaryRequest(
                    document_id=new_document.id
                ),
                current_user=self.user,
            )

        self.assertEqual(new_document.id, response.document_id)
        self.assertEqual(new_filename, response.filename)
        summarize_document.assert_called_once()
        self.assertEqual(
            new_document.id,
            self.db.scalar(select(DocumentSummary.document_id)),
        )

    def test_same_pdf_can_be_summarized_after_delete_and_reupload(self):
        self._assert_summary_after_delete_and_reupload("Vorlesung.pdf")

    def test_different_pdf_can_be_summarized_after_previous_delete(self):
        self._assert_summary_after_delete_and_reupload("Andere-Vorlesung.pdf")

    def test_generation_errors_are_mapped(self):
        cases = (
            (summarization_service.NoDocumentChunksError(), 409),
            (APIError(503, {"error": {"message": "offline"}}), 503),
            (RuntimeError("Keine Textantwort"), 502),
        )

        for error, expected_status in cases:
            with self.subTest(expected_status=expected_status), patch.object(
                ai,
                "summarize_document",
                side_effect=error,
            ):
                with self.assertRaises(HTTPException) as raised:
                    ai.summarize_pdf_document(
                        request=ai.DocumentSummaryRequest(
                            document_id=self.document.id
                        ),
                        current_user=self.user,
                    )

                self.assertEqual(expected_status, raised.exception.status_code)

    def test_response_rejects_blank_content_and_invalid_pages(self):
        for summary, sources in (("", [{"page": 1}]), ("Inhalt", [{"page": 0}])):
            with self.subTest(summary=summary, sources=sources):
                with self.assertRaises(ValidationError):
                    ai.DocumentSummaryResponse(
                        document_id=self.document.id,
                        filename=self.document.filename,
                        summary=summary,
                        sources=sources,
                    )


if __name__ == "__main__":
    unittest.main()
