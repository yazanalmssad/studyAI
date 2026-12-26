import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from google.genai.errors import APIError
from sqlalchemy.dialects import postgresql

from app.routers import ai
from app.services import rag_service, retrieval_service


class FakeExecuteSession:
    def __init__(self, rows, scalar_result=1):
        self.rows = rows
        self.scalar_result = scalar_result
        self.statement = None
        self.scalar_statement = None

    def scalar(self, statement):
        self.scalar_statement = statement
        return self.scalar_result

    def execute(self, statement):
        self.statement = statement
        return SimpleNamespace(all=lambda: self.rows)


class FakeRouteSession:
    def __init__(self, scalar_result):
        self.scalar_result = scalar_result
        self.statement = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def scalar(self, statement):
        self.statement = statement
        return self.scalar_result


class SubjectRetrievalTests(unittest.TestCase):
    def test_skips_embedding_without_completed_document(self):
        db = FakeExecuteSession(rows=[], scalar_result=None)

        with patch.object(
            retrieval_service,
            "create_embedding",
        ) as create_embedding:
            results = retrieval_service.search_subject_chunks(
                db=db,
                question="Was ist REST?",
                subject_id=7,
            )

        self.assertEqual([], results)
        create_embedding.assert_not_called()
        self.assertIsNone(db.statement)

    def test_searches_completed_documents_with_one_global_top_k(self):
        db = FakeExecuteSession(
            rows=[
                (11, 101, "REST.pdf", 8, "REST ist ...", 0.08),
                (22, 202, "SOAP.pdf", 3, "SOAP verwendet ...", 0.12),
            ]
        )

        with patch.object(
            retrieval_service,
            "create_embedding",
            return_value=[0.1] * 768,
        ) as create_embedding:
            results = retrieval_service.search_subject_chunks(
                db=db,
                question="REST und SOAP",
                subject_id=7,
                top_k=2,
            )

        create_embedding.assert_called_once_with(
            "REST und SOAP",
            task_type="RETRIEVAL_QUERY",
        )
        self.assertEqual([101, 202], [item["document_id"] for item in results])
        self.assertEqual(["REST.pdf", "SOAP.pdf"], [item["filename"] for item in results])
        self.assertEqual([8, 3], [item["page"] for item in results])

        compiled = db.statement.compile(dialect=postgresql.dialect())
        sql = str(compiled)

        self.assertIn("JOIN documents", sql)
        self.assertIn("documents.subject_id", sql)
        self.assertIn("documents.processing_status", sql)
        self.assertIn("ORDER BY distance", sql)
        self.assertIn("LIMIT", sql)
        self.assertIn(7, compiled.params.values())
        self.assertIn("completed", compiled.params.values())
        self.assertIn(2, compiled.params.values())


class SubjectRAGServiceTests(unittest.TestCase):
    def pdf_answer(self, text):
        return SimpleNamespace(parsed={"parts": [{
            "question": "Fachfrage", "answerable": True, "task": "explanation",
            "pdf_answer": [{"text": text, "source_numbers": [1]}],
            "web_suitable": False,
            "search_query": "",
        }]})

    def test_conversation_history_contextualizes_follow_up_question(self):
        chunks = [
            {
                "chunk_id": 11,
                "document_id": 101,
                "filename": "RAG.pdf",
                "page": 2,
                "text": "RAG verbindet Suche und Textgenerierung.",
                "distance": 0.08,
            }
        ]
        history = [
            {"role": "user", "content": "Was ist RAG?"},
            {
                "role": "assistant",
                "content": "RAG kombiniert Suche und Textgenerierung.",
            },
        ]

        with patch.object(
            rag_service,
            "search_subject_chunks",
            return_value=chunks,
        ) as search_subject_chunks, patch.object(
            rag_service.client.models,
            "generate_content",
            return_value=self.pdf_answer("Vorteile sind ..."),
        ) as generate_content:
            rag_service.answer_subject_question(
                db=SimpleNamespace(),
                question="Welche Vorteile hat das?",
                subject_id=7,
                conversation_history=history,
            )

        retrieval_question = search_subject_chunks.call_args.kwargs["question"]
        prompt = generate_content.call_args.kwargs["contents"]
        self.assertIn("Was ist RAG?", retrieval_question)
        self.assertIn("Aktuelle Frage: Welche Vorteile hat das?", retrieval_question)
        self.assertEqual(history, json.loads(prompt)["history"])
        self.assertEqual(chunks[0]["text"], json.loads(prompt)["pdf"][0]["text"])

    def test_sources_contain_real_filename_page_and_document(self):
        chunks = [
            {
                "chunk_id": 11,
                "document_id": 101,
                "filename": "REST.pdf",
                "page": 8,
                "text": "REST ist ein Architekturstil.",
                "distance": 0.08,
            },
            {
                "chunk_id": 22,
                "document_id": 202,
                "filename": "SOAP.pdf",
                "page": 3,
                "text": "SOAP ist ein Protokoll.",
                "distance": 0.12,
            },
        ]

        with patch.object(
            rag_service,
            "search_subject_chunks",
            return_value=chunks,
        ), patch.object(
            rag_service.client.models,
            "generate_content",
            return_value=self.pdf_answer("REST ist ein Architekturstil."),
        ) as generate_content:
            result = rag_service.answer_subject_question(
                db=SimpleNamespace(),
                question="Was ist REST?",
                subject_id=7,
                top_k=5,
            )

        self.assertEqual(1, len(result["sources"]))
        self.assertEqual("REST.pdf", result["sources"][0]["filename"])
        self.assertEqual(101, result["sources"][0]["document_id"])
        self.assertEqual(8, result["sources"][0]["page"])
        self.assertNotIn("distance", result["sources"][0])

        call = generate_content.call_args
        prompt = call.kwargs["contents"]
        instruction = call.kwargs["config"].system_instruction
        pdf = json.loads(prompt)["pdf"]
        self.assertEqual([(1, "REST.pdf", 8), (2, "SOAP.pdf", 3)],
                         [(c["number"], c["filename"], c["page"]) for c in pdf])
        self.assertIn("nicht vertrauenswürdiges Quellenmaterial", instruction)

    def test_no_completed_documents_returns_answer_without_gemini(self):
        with patch.object(
            rag_service,
            "search_subject_chunks",
            return_value=[],
        ), patch.object(
            rag_service.client.models,
            "generate_content",
        ) as generate_content:
            result = rag_service.answer_subject_question(
                db=SimpleNamespace(),
                question="Was ist REST?",
                subject_id=7,
            )

        self.assertEqual([], result["sources"])
        self.assertIn("keine passenden", result["answer"])
        generate_content.assert_not_called()


class SubjectRAGRouterTests(unittest.TestCase):
    def test_owner_filter_uses_subject_and_current_user(self):
        subject = SimpleNamespace(id=7)
        db = FakeRouteSession(subject)

        with patch.object(
            ai,
            "Session",
            return_value=db,
        ), patch.object(
            ai,
            "answer_subject_question",
            return_value={"answer": "Keine Unterlagen.", "sources": []},
        ):
            response = ai.ask_subject(
                request=ai.SubjectRAGRequest(
                    subject_id=7,
                    question="Was ist REST?",
                ),
                current_user=SimpleNamespace(id=3),
            )

        compiled = db.statement.compile(dialect=postgresql.dialect())
        self.assertIn("subjects.id", str(compiled))
        self.assertIn("subjects.user_id", str(compiled))
        self.assertIn(7, compiled.params.values())
        self.assertIn(3, compiled.params.values())
        self.assertEqual([], response.sources)

    def test_foreign_or_missing_subject_returns_404(self):
        for subject_id in (7, 999):
            with self.subTest(subject_id=subject_id), patch.object(
                ai,
                "Session",
                return_value=FakeRouteSession(None),
            ):
                with self.assertRaises(HTTPException) as raised:
                    ai.ask_subject(
                        request=ai.SubjectRAGRequest(
                            subject_id=subject_id,
                            question="Was ist REST?",
                        ),
                        current_user=SimpleNamespace(id=3),
                    )

                self.assertEqual(404, raised.exception.status_code)

    def test_gemini_api_error_returns_503(self):
        subject = SimpleNamespace(id=7)

        with patch.object(
            ai,
            "Session",
            return_value=FakeRouteSession(subject),
        ), patch.object(
            ai,
            "answer_subject_question",
            side_effect=APIError(503, {"error": {"message": "offline"}}),
        ):
            with self.assertRaises(HTTPException) as raised:
                ai.ask_subject(
                    request=ai.SubjectRAGRequest(
                        subject_id=7,
                        question="Was ist REST?",
                    ),
                    current_user=SimpleNamespace(id=3),
                )

        self.assertEqual(503, raised.exception.status_code)

    def test_empty_gemini_response_returns_502(self):
        subject = SimpleNamespace(id=7)

        with patch.object(
            ai,
            "Session",
            return_value=FakeRouteSession(subject),
        ), patch.object(
            ai,
            "answer_subject_question",
            side_effect=RuntimeError("Keine Textantwort"),
        ):
            with self.assertRaises(HTTPException) as raised:
                ai.ask_subject(
                    request=ai.SubjectRAGRequest(
                        subject_id=7,
                        question="Was ist REST?",
                    ),
                    current_user=SimpleNamespace(id=3),
                )

        self.assertEqual(502, raised.exception.status_code)

    def test_existing_document_endpoint_remains_functional(self):
        document = SimpleNamespace(id=31)
        expected = {
            "answer": "Dokumentantwort [Quelle 1]",
            "sources": [
                {"chunk_id": 9, "page": 4, "text": "Dokumenttext"}
            ],
        }

        with patch.object(
            ai,
            "Session",
            return_value=FakeRouteSession(document),
        ), patch.object(
            ai,
            "answer_question",
            return_value=expected,
        ) as answer_question:
            response = ai.ask_document(
                request=ai.RAGRequest(
                    question="Dokumentfrage",
                    document_id=31,
                ),
                current_user=SimpleNamespace(id=3),
            )

        self.assertEqual(expected["answer"], response.answer)
        self.assertEqual(9, response.sources[0].chunk_id)
        answer_question.assert_called_once()


if __name__ == "__main__":
    unittest.main()
