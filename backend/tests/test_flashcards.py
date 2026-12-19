import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from google.genai.errors import APIError
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.routers import ai
from app.services import flashcard_service


class FakeScalarResult:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class FakeFlashcardSession:
    def __init__(self, chunks):
        self.chunks = chunks
        self.statement = None

    def execute(self, statement):
        self.statement = statement
        return FakeScalarResult([(chunk, "RAG.pdf") for chunk in self.chunks])


class FakeRouteSession:
    def __init__(self, document):
        self.document = document
        self.statement = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def scalar(self, statement):
        self.statement = statement
        return self.document


def make_chunk(chunk_index, page, text):
    return SimpleNamespace(
        id=chunk_index + 1,
        document_id=17,
        content_type="educational",
        chunk_index=chunk_index,
        page=page,
        text=text,
    )


def gemini_response(flashcards):
    return SimpleNamespace(
        parsed={"flashcards": flashcards},
        text="structured-json",
    )


class FlashcardServiceTests(unittest.TestCase):
    def test_short_document_uses_structured_output_and_chunk_order(self):
        db = FakeFlashcardSession([
            make_chunk(
                0,
                2,
                "Retrieval Augmented Generation verbindet Retrieval und Generation.",
            ),
            make_chunk(
                1,
                3,
                "Externe Wissensquellen verbessern die Nachvollziehbarkeit.",
            ),
        ])
        response = gemini_response([
            {
                "question": "Wofür steht Retrieval Augmented Generation?",
                "answer": "Retrieval Augmented Generation verbindet Retrieval und Generation.",
                "pages": [2],
            }
        ])

        with patch.object(
            flashcard_service.client.models,
            "generate_content",
            return_value=response,
        ) as generate_content:
            result = flashcard_service.generate_flashcards(
                db=db,
                user_id=3,
                document_id=17,
                requested_count=5,
            )

        self.assertEqual(1, len(result))
        self.assertEqual([2], result[0]["pages"])
        prompt = generate_content.call_args.kwargs["contents"]
        self.assertLess(prompt.index("Retrieval Augmented"), prompt.index("Externe"))
        config = generate_content.call_args.kwargs["config"]
        self.assertEqual("application/json", config.response_mime_type)
        self.assertIs(flashcard_service.FlashcardBatch, config.response_schema)

        compiled = db.statement.compile(dialect=postgresql.dialect())
        self.assertIn("ORDER BY document_chunks.chunk_index", str(compiled))
        self.assertIn(17, compiled.params.values())

    def test_long_document_uses_sections_from_start_middle_and_end(self):
        chunks = [
            make_chunk(
                index,
                index + 1,
                f"Abschnitt{index} Definition{index} Zusammenhang{index} " * 3,
            )
            for index in range(7)
        ]
        db = FakeFlashcardSession(chunks)
        responses = [
            gemini_response([
                {
                    "question": f"Was erklärt Abschnitt{index}?",
                    "answer": f"Abschnitt{index} erklärt Definition{index} und Zusammenhang{index}.",
                    "pages": [index + 1],
                }
            ])
            for index in (0, 3, 6)
        ]

        with patch.object(
            flashcard_service,
            "MAX_GROUP_CHARS",
            90,
        ), patch.object(
            flashcard_service,
            "MAX_GENERATION_CALLS",
            3,
        ), patch.object(
            flashcard_service.client.models,
            "generate_content",
            side_effect=responses,
        ) as generate_content:
            result = flashcard_service.generate_flashcards(
                db=db,
                user_id=3,
                document_id=17,
                requested_count=5,
            )

        self.assertEqual(3, generate_content.call_count)
        self.assertEqual([[1], [4], [7]], [card["pages"] for card in result])
        prompts = [call.kwargs["contents"] for call in generate_content.call_args_list]
        self.assertIn("Abschnitt0", prompts[0])
        self.assertIn("Abschnitt3", prompts[1])
        self.assertIn("Abschnitt6", prompts[2])

    def test_requested_count_limits_returned_cards(self):
        labels = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta"]
        source = " ".join(
            f"{label} beschreibt Konzept Grundlage Anwendung."
            for label in labels
        )
        db = FakeFlashcardSession([make_chunk(0, 1, source)])
        candidates = [
            {
                "question": f"Wie funktioniert {label}?",
                "answer": f"{label} beschreibt Konzept Grundlage und Anwendung.",
                "pages": [1],
            }
            for label in labels
        ]

        with patch.object(
            flashcard_service.client.models,
            "generate_content",
            return_value=gemini_response(candidates),
        ):
            result = flashcard_service.generate_flashcards(
                db=db,
                user_id=3,
                document_id=17,
                requested_count=5,
            )

        self.assertEqual(5, len(result))

    def test_duplicate_and_nearly_identical_questions_are_removed(self):
        source = (
            "Retrieval Augmented Generation kombiniert externe Wissensquellen "
            "mit der Antwortgenerierung."
        )
        db = FakeFlashcardSession([make_chunk(0, 2, source)])
        candidates = [
            {
                "question": "Was ist Retrieval Augmented Generation?",
                "answer": "Retrieval Augmented Generation kombiniert Wissensquellen und Antwortgenerierung.",
                "pages": [2],
            },
            {
                "question": "Was ist Retrieval-Augmented Generation?",
                "answer": "Retrieval Augmented Generation kombiniert externe Wissensquellen.",
                "pages": [2],
            },
        ]

        with patch.object(
            flashcard_service.client.models,
            "generate_content",
            return_value=gemini_response(candidates),
        ):
            result = flashcard_service.generate_flashcards(
                db=db,
                user_id=3,
                document_id=17,
                requested_count=5,
            )

        self.assertEqual(1, len(result))

    def test_invalid_page_and_unsubstantiated_card_are_removed(self):
        source = "Vektorsuche vergleicht Embeddings anhand ihrer Ähnlichkeit."
        db = FakeFlashcardSession([make_chunk(0, 4, source)])
        candidates = [
            {
                "question": "Wie arbeitet die Vektorsuche?",
                "answer": "Vektorsuche vergleicht Embeddings anhand ihrer Ähnlichkeit.",
                "pages": [4],
            },
            {
                "question": "Was ist Quantenphysik?",
                "answer": "Quantenphysik beschreibt Elementarteilchen.",
                "pages": [4],
            },
            {
                "question": "Wie arbeitet die Vektorsuche mit Embeddings?",
                "answer": "Vektorsuche vergleicht Embeddings.",
                "pages": [99],
            },
        ]

        with patch.object(
            flashcard_service.client.models,
            "generate_content",
            return_value=gemini_response(candidates),
        ):
            result = flashcard_service.generate_flashcards(
                db=db,
                user_id=3,
                document_id=17,
                requested_count=5,
            )

        self.assertEqual(1, len(result))
        self.assertEqual([4], result[0]["pages"])

    def test_empty_and_invalid_json_responses_are_rejected(self):
        db = FakeFlashcardSession([
            make_chunk(0, 1, "REST beschreibt Ressourcen und Schnittstellen."),
        ])
        responses = (
            SimpleNamespace(parsed=None, text="  "),
            SimpleNamespace(parsed=None, text="kein json"),
            SimpleNamespace(
                parsed={
                    "flashcards": [{
                        "question": "Was ist REST?",
                        "answer": "REST beschreibt Ressourcen.",
                        "pages": ["1"],
                    }]
                },
                text="structured-json",
            ),
        )

        for response in responses:
            with self.subTest(response=response), patch.object(
                flashcard_service.client.models,
                "generate_content",
                return_value=response,
            ):
                with self.assertRaises(
                    flashcard_service.InvalidFlashcardResponseError
                ):
                    flashcard_service.generate_flashcards(
                        db=db,
                        user_id=3,
                        document_id=17,
                        requested_count=5,
                    )

    def test_no_chunks_does_not_call_gemini(self):
        db = FakeFlashcardSession([])

        with patch.object(
            flashcard_service.client.models,
            "generate_content",
        ) as generate_content:
            with self.assertRaises(
                flashcard_service.NoFlashcardContentError
            ):
                flashcard_service.generate_flashcards(
                    db=db,
                    user_id=3,
                    document_id=17,
                )

        generate_content.assert_not_called()


class FlashcardRouterTests(unittest.TestCase):
    def test_count_defaults_and_boundaries_are_validated(self):
        self.assertEqual(10, ai.FlashcardRequest(document_id=1).count)
        self.assertEqual(5, ai.FlashcardRequest(document_id=1, count=5).count)
        self.assertEqual(20, ai.FlashcardRequest(document_id=1, count=20).count)
        self.assertEqual([20], flashcard_service._candidate_counts(20, 1))

        for invalid_count in (4, 21):
            with self.subTest(invalid_count=invalid_count), self.assertRaises(
                ValidationError
            ):
                ai.FlashcardRequest(document_id=1, count=invalid_count)

            with self.assertRaises(ValueError):
                flashcard_service.generate_flashcards(
                    db=FakeFlashcardSession([]),
                    user_id=3,
                    document_id=1,
                    requested_count=invalid_count,
                )

        with self.assertRaises(ValidationError):
            ai.FlashcardResponseItem(
                question="Was ist REST?",
                answer="REST beschreibt Ressourcen.",
                pages=[0],
            )

    def test_success_returns_requested_and_generated_count(self):
        document = SimpleNamespace(
            id=17,
            filename="RAG.pdf",
            processing_status="completed",
        )
        flashcards = [
            {
                "question": "Was ist RAG?",
                "answer": "RAG verbindet Retrieval und Generation.",
                "pages": [2],
            }
        ]

        with patch.object(
            ai,
            "Session",
            return_value=FakeRouteSession(document),
        ), patch.object(
            ai,
            "generate_flashcards",
            return_value=flashcards,
        ) as generate_flashcards:
            response = ai.generate_document_flashcards(
                request=ai.FlashcardRequest(document_id=17, count=10),
                current_user=SimpleNamespace(id=3),
            )

        self.assertEqual(10, response.requested_count)
        self.assertEqual(1, response.generated_count)
        self.assertEqual([2], response.flashcards[0].pages)
        generate_flashcards.assert_called_once()

    def test_foreign_or_missing_document_returns_404(self):
        with patch.object(
            ai,
            "Session",
            return_value=FakeRouteSession(None),
        ), patch.object(ai, "generate_flashcards") as generate_flashcards:
            with self.assertRaises(HTTPException) as raised:
                ai.generate_document_flashcards(
                    request=ai.FlashcardRequest(document_id=17),
                    current_user=SimpleNamespace(id=3),
                )

        self.assertEqual(404, raised.exception.status_code)
        generate_flashcards.assert_not_called()

    def test_unprocessed_document_returns_409(self):
        for status in ("pending", "processing", "failed"):
            document = SimpleNamespace(
                id=17,
                filename="RAG.pdf",
                processing_status=status,
            )

            with self.subTest(status=status), patch.object(
                ai,
                "Session",
                return_value=FakeRouteSession(document),
            ), patch.object(
                ai,
                "generate_flashcards",
            ) as generate_flashcards:
                with self.assertRaises(HTTPException) as raised:
                    ai.generate_document_flashcards(
                        request=ai.FlashcardRequest(document_id=17),
                        current_user=SimpleNamespace(id=3),
                    )

                self.assertEqual(409, raised.exception.status_code)
                generate_flashcards.assert_not_called()

    def test_service_errors_are_mapped(self):
        document = SimpleNamespace(
            id=17,
            filename="RAG.pdf",
            processing_status="completed",
        )
        cases = (
            (flashcard_service.NoFlashcardContentError(), 409),
            (APIError(503, {"error": {"message": "offline"}}), 503),
            (flashcard_service.InvalidFlashcardResponseError(), 502),
        )

        for error, expected_status in cases:
            with self.subTest(expected_status=expected_status), patch.object(
                ai,
                "Session",
                return_value=FakeRouteSession(document),
            ), patch.object(
                ai,
                "generate_flashcards",
                side_effect=error,
            ):
                with self.assertRaises(HTTPException) as raised:
                    ai.generate_document_flashcards(
                        request=ai.FlashcardRequest(document_id=17),
                        current_user=SimpleNamespace(id=3),
                    )

                self.assertEqual(expected_status, raised.exception.status_code)


if __name__ == "__main__":
    unittest.main()
