import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from google.genai import _transformers
from pgvector.sqlalchemy import Vector
from sqlalchemy import create_engine, literal, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.document_summary import DocumentSummary
from app.models.subject import Subject
from app.models.user import User
from app.routers import ai, exams, flashcards
from app.schemas.exam import ExamCreateRequest
from app.schemas.flashcard import FlashcardDeckCreate
from app.services import content_classification_service as classification
from app.services import exam_generation_service, flashcard_service, summarization_service
from app.services import rag_service, retrieval_service
from app.services.learning_content_service import (
    ClassificationUnavailableError,
    load_learning_content,
)


def classified(key, category, *ids):
    return {"chunk_index": key, "content_type": category, "section_ids": list(ids)}


def selected(key, *ids):
    return {"chunk_index": key, "section_ids": list(ids)}


def response(*items):
    return SimpleNamespace(parsed={"results": list(items)})


def question(topic, page, key="S1"):
    return {
        "type": "open", "difficulty": "medium", "max_points": 3,
        "question": f"Erklären Sie {topic}.",
        "sample_answer": f"{topic} ist ein fachliches Konzept.",
        "sources": [{"source_key": key, "pages": [page]}],
    }


class LearningContentTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine, tables=[
            model.__table__ for model in (User, Subject, Document, DocumentChunk, DocumentSummary)
        ])
        self.db = Session(self.engine, expire_on_commit=False)
        self.addCleanup(self.db.close)
        self.user = SimpleNamespace(id=1)
        self.db.add_all([Subject(id=i, name=f"Fach {i}", user_id=i) for i in (1, 2)])
        self.db.commit()
        self.generate = self.enterContext(
            patch.object(classification.client.models, "generate_content")
        )
        self.enterContext(patch.object(ai, "engine", self.engine))

    def document(self, doc_id, rows, subject_id=1, status="completed"):
        self.db.add(Document(
            id=doc_id, subject_id=subject_id, filename=f"PDF{doc_id}.pdf",
            file_path="test.pdf", file_size=10, processing_status=status,
        ))
        for page, (category, text) in enumerate(rows, 1):
            self.db.add(DocumentChunk(
                id=doc_id * 100 + page, document_id=doc_id, chunk_index=page - 1,
                page=page, text=text, content_type=category, embedding=[0.25] * 768,
            ))
        self.db.commit()

    def load(self, doc_id=1):
        return load_learning_content(self.db, self.user.id, document_id=doc_id)

    def test_reference_pdf_filters_actual_prompts_and_sources_for_all_generators(self):
        self.document(1, [
            ("organizational", "Abgabefrist 17. Mai"),
            ("educational", "Embeddings kodieren Bedeutungen als Vektoren."),
            ("organizational", "Klausurraum B420"),
            ("educational", "Vektorsuche und RAG nutzen semantische Ähnlichkeit."),
            ("mixed", "Übungstermin Dienstag.\nChunking zerlegt Dokumente in Abschnitte."),
        ])
        self.generate.side_effect = [
            response(selected(105, "105:1")),
            SimpleNamespace(parsed={"questions": [
                question("Chunking zerlegt Dokumente", 5, "S3"),
                question("Klausurraum B420", 3),
            ]}),
            SimpleNamespace(parsed={"flashcards": [
                {"question": "Was ist Chunking?", "answer": "Chunking zerlegt Dokumente.", "pages": [5]},
                {"question": "Wann ist der Übungstermin?", "answer": "Dienstag.", "pages": [5]},
            ]}),
            SimpleNamespace(text="Embeddings [Seite 2], RAG [Seite 4], Chunking [Seite 5]"),
        ]
        exam = exam_generation_service.generate_exam(self.db, 1, 1, question_types=["open"])
        cards = flashcard_service.generate_flashcards(self.db, 1, 1)
        summary = summarization_service.summarize_document(self.db, 1, 1, "PDF1.pdf")

        self.assertEqual(4, self.generate.call_count)
        selection, *generation = self.generate.call_args_list
        schema = selection.kwargs["config"].response_schema
        self.assertIs(schema, classification.SelectionBatch)
        self.assertIn("results", _transformers.t_schema(None, schema).properties)
        self.assertEqual(["105:0", "105:1"], list(json.loads(selection.kwargs["contents"])[0]["sections"]))
        for call in generation:
            prompt = call.kwargs["contents"]
            for term in ("Abgabefrist", "17. Mai", "Klausurraum", "B420", "Übungstermin", "Dienstag"):
                self.assertNotIn(term, prompt)
            for term in ("Embeddings", "Vektorsuche", "RAG", "Chunking zerlegt Dokumente"):
                self.assertIn(term, prompt)
            self.assertIn("fachliche Lerninhalte", call.kwargs["config"].system_instruction)
        self.assertEqual(1, len(exam))
        self.assertEqual({"document_id": 1, "filename": "PDF1.pdf", "pages": [5]},
                         exam[0].sources[0].model_dump())
        self.assertEqual([[5]], [card["pages"] for card in cards])
        self.assertEqual([{"page": p} for p in (2, 4, 5)], summary["sources"])

    def test_multiple_documents_filtered_before_exam_distribution(self):
        self.document(1, [("organizational", "Sprechstunde Donnerstag")])
        self.document(2, [("educational", "Lineare Algebra untersucht Vektorräume.")])
        self.document(3, [("educational", "Dynamische Speicherverwaltung nutzt Speicherblöcke.")])
        self.document(4, [("unknown", "Vertraulicher Fremdtext")], subject_id=2)
        self.document(5, [("unknown", "Unfertig")], status="processing")
        self.generate.side_effect = [
            SimpleNamespace(parsed={"questions": [question(topic, 1)]})
            for topic in ("Lineare Algebra", "Dynamische Speicherverwaltung")
        ]
        questions = exam_generation_service.generate_exam(self.db, 1, 1, question_types=["open"])
        self.assertEqual([2, 3], [q.sources[0].document_id for q in questions])
        self.assertEqual(2, self.generate.call_count)
        for call in self.generate.call_args_list:
            for term in ("Sprechstunde", "PDF1.pdf", "Fremdtext", "Unfertig"):
                self.assertNotIn(term, call.kwargs["contents"])

    def test_known_content_needs_no_classification(self):
        text = "Die Prüfung einer Eingabe ist Teil der Validierung."
        self.document(1, [("educational", text)])
        self.assertEqual([text], [c.text for c in self.load()])
        self.generate.assert_not_called()

    def test_chat_and_document_search_keep_all_categories_and_original_text(self):
        rows = [
            ("organizational", "Abgabe Freitag"),
            ("educational", "Vektoren"),
            ("mixed", "Übung Montag. Chunking zerlegt Texte."),
            ("unknown", "Ungeprüfte Folie"),
        ]
        self.document(1, rows)
        self.db.get(DocumentChunk, 103).learning_text = "Chunking zerlegt Texte."
        self.db.commit()
        self.generate.side_effect = [
            SimpleNamespace(parsed={"parts": [{
                "question": "Wann ist die Abgabe?", "answerable": True, "task": "explanation",
                "pdf_answer": [{"text": "Freitag", "source_numbers": [1, 2, 3, 4]}],
                "web_suitable": False,
                "search_query": "",
            }]}),
            SimpleNamespace(text="Freitag [Quelle 1]"),
        ]
        # Nur die pgvector-Distanz ersetzen, die SQL-Filter laufen in SQLite.
        with patch.object(Vector.comparator_factory, "cosine_distance", return_value=literal(0.1)), \
                patch.object(retrieval_service, "create_embedding", return_value=[0.1] * 768):
            for answer, scope in (
                (rag_service.answer_subject_question, {"subject_id": 1}),
                (rag_service.answer_question, {"document_id": 1}),
            ):
                result = answer(self.db, "Wann ist die Abgabe?", top_k=4, **scope)
                self.assertCountEqual([text for _, text in rows],
                                      [source["text"] for source in result["sources"]])
                self.assertIn("Abgabe Freitag", self.generate.call_args.kwargs["contents"])
        self.assertEqual(2, self.generate.call_count)

    def test_unknown_persists_across_sessions_and_keeps_originals(self):
        self.document(1, [
            ("unknown", "Ein Vektor hat Komponenten."),
            ("unknown", "Sprechstunde morgen."),
            ("unknown", "Erste Definition.\nTermin am Freitag.\nWeitere Erklärung."),
        ])
        before = self.snapshot()
        self.generate.side_effect = [
            response(classified(102, "organizational"), classified(101, "educational"),
                     classified(103, "mixed", "103:2", "103:0")),
        ]
        output = self.load()
        self.db.rollback()
        with Session(self.engine) as other:
            self.assertEqual(output, load_learning_content(other, 1, document_id=1))
            self.assertEqual(["educational", "organizational", "mixed"],
                             other.scalars(select(DocumentChunk.content_type).order_by(DocumentChunk.id)).all())
        self.generate.assert_called_once()
        self.assertEqual([101, 103], [c.chunk_id for c in output])
        self.assertEqual("Erste Definition.\nWeitere Erklärung.", output[1].text)
        self.assertEqual(before, self.snapshot())

    def snapshot(self):
        with Session(self.engine) as db:
            return [(c.id, c.document_id, c.page, c.chunk_index, c.text, list(c.embedding))
                    for c in db.scalars(select(DocumentChunk).order_by(DocumentChunk.id))]

    def test_mixed_ambiguous_or_inseparable_cached_as_empty(self):
        self.document(1, [("mixed", "Termin zur Vektorsuche"), ("mixed", "A.\nB.")])
        self.generate.return_value = response(selected(102))
        self.assertEqual([], self.load())
        self.assertEqual([], self.load())
        self.generate.assert_called_once()

    def test_foreign_duplicate_or_missing_section_ids_never_release_text(self):
        self.document(1, [("mixed", "Abgabe Freitag.\nFachbegriff.")])
        for bad in (
            response(selected(101, "111:0")),
            response(selected(101, "101:1", "101:1")),
            response(selected(101, "101:0", "101:1")),
            response(classified(101, "educational")),
            response(),
            response(selected(101, "101:1"), selected(101, "101:0")),
        ):
            with self.subTest(bad=bad):
                self.generate.return_value = bad
                with self.assertRaises(ClassificationUnavailableError):
                    self.load()
                self.assertIsNone(self.db.get(DocumentChunk, 101).learning_text)

    def test_unknown_batches_keep_document_boundaries_even_with_equal_chunk_indexes(self):
        self.document(1, [("unknown", f"Artikel {i}") for i in range(16)])
        self.document(2, [("unknown", "Verwaltungshinweis")])
        self.generate.side_effect = [
            response(*(classified(i, "educational") for i in range(101, 117))),
            response(classified(201, "organizational")),
        ]
        output = load_learning_content(self.db, 1, subject_id=1)
        self.assertEqual(16, len(output))
        self.assertEqual({1}, {c.document_id for c in output})
        self.assertEqual(2, self.generate.call_count)

    def test_partial_outage_only_uses_verified_material(self):
        self.document(1, [("educational", "Vektoren"), ("unknown", "Frist morgen")])
        self.generate.side_effect = [TimeoutError(), SimpleNamespace(text="Vektoren [Seite 1]")]
        with self.assertLogs(classification.logger, "WARNING"):
            result = summarization_service.summarize_document(self.db, 1, 1, "PDF1.pdf")
        self.assertEqual([{"page": 1}], result["sources"])
        self.assertNotIn("Frist morgen", self.generate.call_args.kwargs["contents"])
        self.assertEqual(2, self.generate.call_count)

    def requests(self):
        return (
            lambda: exams.create_exam(ExamCreateRequest(subject_id=1), self.db, self.user),
            lambda: flashcards.create_flashcard_deck(
                FlashcardDeckCreate(document_id=1), self.db, self.user
            ),
            lambda: ai.summarize_pdf_document(ai.DocumentSummaryRequest(document_id=1), self.user),
            lambda: ai.generate_document_flashcards(ai.FlashcardRequest(document_id=1), self.user),
            lambda: ai.generate_subject_exam(ai.ExamGenerationRequest(subject_id=1), self.user),
        )

    def test_only_organizational_returns_409_without_generation(self):
        self.document(1, [("organizational", "Klausur am Freitag")])
        for request in self.requests():
            with self.assertRaises(HTTPException) as raised:
                request()
            self.assertEqual(409, raised.exception.status_code)
            self.assertIn("Keine geeigneten Lerninhalte", raised.exception.detail)
        self.generate.assert_not_called()

    def test_classification_outage_returns_503_without_generation_or_retry(self):
        self.document(1, [("unknown", "Altbestand")])
        self.generate.side_effect = TimeoutError()
        with self.assertLogs(classification.logger, "WARNING"):
            for request in self.requests():
                with self.assertRaises(HTTPException) as raised:
                    request()
                self.assertEqual(503, raised.exception.status_code)
        self.assertEqual(len(self.requests()), self.generate.call_count)
        self.assertEqual("unknown", self.db.get(DocumentChunk, 101).content_type)

    def test_foreign_owner_cannot_trigger_classification(self):
        self.document(1, [("unknown", "Privat")])
        self.user.id = 2
        for request in self.requests():
            with self.assertRaises(HTTPException) as raised:
                request()
            self.assertEqual(404, raised.exception.status_code)
        self.assertEqual([], self.load())
        self.generate.assert_not_called()

    def test_summary_cache_and_explicit_regeneration(self):
        self.document(1, [("unknown", "Termin am Freitag")])
        self.db.add(DocumentSummary(document_id=1, content="Alte Fassung", sources=[{"page": 1}]))
        self.db.commit()
        request = ai.DocumentSummaryRequest(document_id=1)
        self.assertEqual("Alte Fassung", ai.summarize_pdf_document(request, self.user).summary)
        self.generate.assert_not_called()
        self.generate.return_value = response(classified(101, "organizational"))
        with self.assertRaises(HTTPException) as raised:
            ai.regenerate_pdf_document_summary(request, self.user)
        self.assertEqual(409, raised.exception.status_code)
        self.assertEqual("Alte Fassung", ai.get_pdf_document_summary(1, self.user).summary)
        self.assertEqual("organizational", self.db.get(DocumentChunk, 101).content_type)
        self.generate.assert_called_once()

    def test_regeneration_checks_unknown_and_mixed_together_and_reuses_result(self):
        self.document(1, [
            ("unknown", "Abgabefrist 17. Mai"),
            ("mixed", "Sprechstunde Montag.\nChunking zerlegt Texte."),
        ])
        self.db.add(DocumentSummary(document_id=1, content="Alte Fassung", sources=[{"page": 1}]))
        self.db.commit()
        self.generate.side_effect = [
            response(classified(101, "organizational"), selected(102, "102:1")),
            SimpleNamespace(text="Chunking zerlegt Texte [Seite 2]"),
        ]
        request = ai.DocumentSummaryRequest(document_id=1)
        result = ai.regenerate_pdf_document_summary(request, self.user)
        self.assertEqual("Chunking zerlegt Texte [Seite 2]", result.summary)
        self.assertEqual(result.summary, ai.get_pdf_document_summary(1, self.user).summary)
        self.assertEqual(["Chunking zerlegt Texte."], [chunk.text for chunk in self.load()])
        self.assertEqual(2, self.generate.call_count)
        prompt = self.generate.call_args.kwargs["contents"]
        self.assertIn("Chunking zerlegt Texte.", prompt)
        self.assertNotIn("Abgabefrist", prompt)
        self.assertNotIn("Sprechstunde", prompt)
