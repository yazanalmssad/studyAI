from collections import Counter
import re
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from google.genai.errors import APIError
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.routers import ai
from app.schemas.exam import (
    ExamGenerationRequest,
    ExamQuestionWithSolution,
    ExamSource,
)
from app.services import exam_generation_service


class FakeExamSession:
    def __init__(self, rows):
        self.rows = rows
        self.statement = None

    def execute(self, statement):
        self.statement = statement
        return SimpleNamespace(all=lambda: self.rows)


class FakeRouteSession:
    def __init__(self, subject):
        self.subject = subject
        self.statement = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def scalar(self, statement):
        self.statement = statement
        return self.subject


def make_row(
    chunk_id,
    document_id,
    filename,
    page,
    chunk_index,
    text,
):
    return SimpleNamespace(
        id=chunk_id, document_id=document_id, page=page,
        chunk_index=chunk_index, text=text, content_type="educational",
    ), filename


def candidate(
    question_type,
    label,
    page,
    *,
    difficulty="medium",
    source_key="S1",
):
    common = {
        "type": question_type,
        "difficulty": difficulty,
        "sample_answer": (
            f"{label} beschreibt ein zentrales Konzept und dessen Anwendung."
        ),
        "max_points": 3,
        "sources": [{"source_key": source_key, "pages": [page]}],
    }

    if question_type == "single_choice":
        return {
            **common,
            "question": f"Welche Aussage beschreibt {label}?",
            "options": [
                f"{label} beschreibt ein zentrales Konzept.",
                "Eine unabhängige Aussage ohne Bezug.",
                "Das Konzept ersetzt sämtliche Datenbanken.",
                "Es handelt sich ausschließlich um Übersetzung.",
            ],
            "correct_answers": [0],
        }

    if question_type == "multiple_choice":
        return {
            **common,
            "question": (
                f"Welche Aussagen zu {label} treffen zu? "
                "Mehrere Antworten sind richtig."
            ),
            "options": [
                f"{label} beschreibt ein Konzept.",
                f"{label} besitzt eine Anwendung.",
                "Alle Datenbanken werden ersetzt.",
                "Es wird kein Fachwissen benötigt.",
            ],
            "correct_answers": [0, 1],
        }

    return {
        **common,
        "question": f"Erklären Sie Konzept und Anwendung von {label}.",
        "options": [],
        "correct_answers": [],
    }


def gemini_response(questions):
    return SimpleNamespace(
        parsed={"questions": questions},
        text="structured-json",
    )


def stored_question():
    return ExamQuestionWithSolution(
        type="open",
        question="Erklären Sie Retrieval Augmented Generation.",
        difficulty="medium",
        options=[],
        correct_answers=[],
        sample_answer="Retrieval Augmented Generation verbindet Suche und Generierung.",
        max_points=5,
        sources=[
            ExamSource(document_id=11, filename="RAG.pdf", pages=[2])
        ],
    )


class ExamGenerationSchemaTests(unittest.TestCase):
    def test_request_defaults_and_validation(self):
        request = ExamGenerationRequest(subject_id=7)

        self.assertEqual(10, request.question_count)
        self.assertEqual("medium", request.difficulty)
        self.assertEqual(
            ["single_choice", "multiple_choice", "open"],
            request.question_types,
        )

        invalid_requests = (
            {"subject_id": 7, "question_count": 4},
            {"subject_id": 7, "question_count": 21},
            {"subject_id": 7, "difficulty": "impossible"},
            {"subject_id": 7, "question_types": []},
            {"subject_id": 7, "question_types": ["open", "open"]},
            {"subject_id": 7, "question_types": ["essay"]},
        )

        for data in invalid_requests:
            with self.subTest(data=data), self.assertRaises(ValidationError):
                ExamGenerationRequest(**data)


class ExamGenerationServiceTests(unittest.TestCase):
    def test_one_pdf_generates_all_three_question_types(self):
        db = FakeExamSession([
            make_row(
                1,
                101,
                "RAG.pdf",
                2,
                0,
                "RAG beschreibt ein zentrales Konzept und dessen Anwendung.",
            )
        ])
        response = gemini_response([
            candidate("single_choice", "RAG", 2),
            candidate("multiple_choice", "RAG", 2),
            candidate("open", "RAG", 2),
        ])

        with patch.object(
            exam_generation_service.client.models,
            "generate_content",
            return_value=response,
        ) as generate_content:
            questions = exam_generation_service.generate_exam(
                db=db,
                user_id=3,
                subject_id=7,
                requested_count=5,
            )

        self.assertEqual(
            {"single_choice", "multiple_choice", "open"},
            {question.type for question in questions},
        )
        self.assertEqual(101, questions[0].sources[0].document_id)
        self.assertEqual("RAG.pdf", questions[0].sources[0].filename)
        self.assertEqual([2], questions[0].sources[0].pages)

        config = generate_content.call_args.kwargs["config"]
        self.assertEqual("application/json", config.response_mime_type)
        self.assertIs(
            exam_generation_service.ExamCandidateBatch,
            config.response_schema,
        )
        prompt = generate_content.call_args.kwargs["contents"]
        self.assertIn("single_choice", prompt)
        self.assertIn("multiple_choice", prompt)
        self.assertIn("open", prompt)

        compiled = db.statement.compile(dialect=postgresql.dialect())
        sql = str(compiled)
        self.assertIn("JOIN documents", sql)
        self.assertIn("documents.subject_id", sql)
        self.assertIn("documents.processing_status", sql)
        self.assertIn("ORDER BY documents.id", sql)
        self.assertIn(7, compiled.params.values())
        self.assertIn("completed", compiled.params.values())

    def test_multiple_pdfs_use_distributed_document_sections(self):
        rows = []

        for document_id, filename, prefix in (
            (101, "A.pdf", "Alpha"),
            (202, "B.pdf", "Beta"),
        ):
            for index in range(3):
                label = f"{prefix}{index}"
                rows.append(make_row(
                    document_id + index,
                    document_id,
                    filename,
                    index + 1,
                    index,
                    f"{label} beschreibt Konzept Grundlage und Anwendung.",
                ))

        db = FakeExamSession(rows)

        def response_for_prompt(**kwargs):
            prompt = kwargs["contents"]
            label = re.search(r"(Alpha|Beta)[0-9]", prompt).group(0)
            page = int(re.search(r"Seite: ([0-9]+)", prompt).group(1))
            return gemini_response([candidate("open", label, page)])

        with patch.object(
            exam_generation_service,
            "MAX_GROUP_CHARS",
            140,
        ), patch.object(
            exam_generation_service,
            "MAX_GENERATION_CALLS",
            4,
        ), patch.object(
            exam_generation_service.client.models,
            "generate_content",
            side_effect=response_for_prompt,
        ) as generate_content:
            questions = exam_generation_service.generate_exam(
                db=db,
                user_id=3,
                subject_id=7,
                requested_count=5,
                question_types=["open"],
            )

        prompts = [call.kwargs["contents"] for call in generate_content.call_args_list]
        combined_prompts = "\n".join(prompts)

        self.assertEqual(4, generate_content.call_count)
        self.assertIn("Alpha0", combined_prompts)
        self.assertIn("Alpha2", combined_prompts)
        self.assertIn("Beta0", combined_prompts)
        self.assertIn("Beta2", combined_prompts)
        self.assertNotIn("Alpha1", combined_prompts)
        self.assertNotIn("Beta1", combined_prompts)
        self.assertEqual(
            {101, 202},
            {question.sources[0].document_id for question in questions},
        )

    def test_only_selected_type_and_difficulty_are_returned(self):
        db = FakeExamSession([
            make_row(
                1,
                101,
                "Analyse.pdf",
                4,
                0,
                "Analyse beschreibt Konzept Grundlage und Anwendung.",
            )
        ])
        response = gemini_response([
            candidate("open", "Analyse", 4, difficulty="hard"),
            candidate("single_choice", "Analyse", 4, difficulty="hard"),
            candidate("open", "Analyse", 4, difficulty="easy"),
        ])

        with patch.object(
            exam_generation_service.client.models,
            "generate_content",
            return_value=response,
        ) as generate_content:
            questions = exam_generation_service.generate_exam(
                db=db,
                user_id=3,
                subject_id=7,
                requested_count=5,
                difficulty="hard",
                question_types=["open"],
            )

        self.assertEqual(1, len(questions))
        self.assertEqual("open", questions[0].type)
        self.assertEqual("hard", questions[0].difficulty)
        self.assertIn("Anwendung, Analyse", generate_content.call_args.kwargs["contents"])

    def test_available_question_types_are_selected_evenly(self):
        labels = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Eta"]
        db = FakeExamSession([
            make_row(
                1,
                101,
                "Themen.pdf",
                2,
                0,
                " ".join(
                    f"{label} beschreibt Konzept Grundlage und Anwendung."
                    for label in labels
                ),
            )
        ])
        response = gemini_response([
            candidate("single_choice", "Alpha", 2),
            candidate("single_choice", "Beta", 2),
            candidate("single_choice", "Gamma", 2),
            candidate("multiple_choice", "Delta", 2),
            candidate("multiple_choice", "Epsilon", 2),
            candidate("open", "Zeta", 2),
            candidate("open", "Eta", 2),
        ])

        with patch.object(
            exam_generation_service.client.models,
            "generate_content",
            return_value=response,
        ):
            questions = exam_generation_service.generate_exam(
                db=db,
                user_id=3,
                subject_id=7,
                requested_count=5,
            )

        self.assertEqual(
            {"single_choice": 2, "multiple_choice": 2, "open": 1},
            dict(Counter(question.type for question in questions)),
        )

    def test_invalid_options_indexes_sources_and_pages_are_discarded(self):
        db = FakeExamSession([
            make_row(
                1,
                101,
                "REST.pdf",
                8,
                0,
                "REST beschreibt ein zentrales Konzept und dessen Anwendung.",
            )
        ])
        duplicate_options = candidate("single_choice", "REST", 8)
        duplicate_options["options"][1] = duplicate_options["options"][0]
        invalid_index = candidate("single_choice", "REST", 8)
        invalid_index["correct_answers"] = [4]
        missing_multiple_choice_notice = candidate(
            "multiple_choice",
            "REST",
            8,
        )
        missing_multiple_choice_notice["question"] = "Welche Aussagen gelten für REST?"
        too_few_multiple_answers = candidate("multiple_choice", "REST", 8)
        too_few_multiple_answers["correct_answers"] = [0]
        all_multiple_answers = candidate("multiple_choice", "REST", 8)
        all_multiple_answers["correct_answers"] = [0, 1, 2, 3]
        unsubstantiated = candidate("open", "Quantenphysik", 8)
        unknown_source = candidate(
            "open",
            "REST",
            8,
            source_key="S99",
        )
        invalid_page = candidate("open", "REST", 9)
        valid = candidate("open", "REST", 8)

        with patch.object(
            exam_generation_service.client.models,
            "generate_content",
            return_value=gemini_response([
                duplicate_options,
                invalid_index,
                missing_multiple_choice_notice,
                too_few_multiple_answers,
                all_multiple_answers,
                unsubstantiated,
                unknown_source,
                invalid_page,
                valid,
            ]),
        ):
            questions = exam_generation_service.generate_exam(
                db=db,
                user_id=3,
                subject_id=7,
                requested_count=5,
            )

        self.assertEqual(1, len(questions))
        self.assertEqual("open", questions[0].type)
        self.assertEqual([8], questions[0].sources[0].pages)

    def test_duplicate_and_nearly_identical_questions_are_removed(self):
        db = FakeExamSession([
            make_row(
                1,
                101,
                "RAG.pdf",
                2,
                0,
                "RAG beschreibt ein zentrales Konzept und dessen Anwendung.",
            )
        ])
        first = candidate("open", "RAG", 2)
        second = candidate("open", "RAG", 2)
        second["question"] = first["question"].replace("RAG", "RAG-")

        with patch.object(
            exam_generation_service.client.models,
            "generate_content",
            return_value=gemini_response([first, second]),
        ):
            questions = exam_generation_service.generate_exam(
                db=db,
                user_id=3,
                subject_id=7,
                requested_count=5,
            )

        self.assertEqual(1, len(questions))

    def test_no_completed_content_skips_gemini(self):
        db = FakeExamSession([])

        with patch.object(
            exam_generation_service.client.models,
            "generate_content",
        ) as generate_content:
            with self.assertRaises(exam_generation_service.NoExamContentError):
                exam_generation_service.generate_exam(
                    db=db,
                    user_id=3,
                    subject_id=7,
                )

        generate_content.assert_not_called()

    def test_empty_or_invalid_gemini_data_is_rejected(self):
        db = FakeExamSession([
            make_row(
                1,
                101,
                "RAG.pdf",
                2,
                0,
                "RAG beschreibt Konzept Grundlage und Anwendung.",
            )
        ])
        responses = (
            SimpleNamespace(parsed=None, text="  "),
            SimpleNamespace(parsed=None, text="kein json"),
            gemini_response([]),
        )

        for response in responses:
            with self.subTest(response=response), patch.object(
                exam_generation_service.client.models,
                "generate_content",
                return_value=response,
            ):
                with self.assertRaises(
                    exam_generation_service.InvalidExamResponseError
                ):
                    exam_generation_service.generate_exam(
                        db=db,
                        user_id=3,
                        subject_id=7,
                    )


class ExamGenerationRouterTests(unittest.TestCase):
    def test_success_uses_owned_subject_and_returns_counts(self):
        subject = SimpleNamespace(id=7)
        db = FakeRouteSession(subject)

        with patch.object(
            ai,
            "Session",
            return_value=db,
        ), patch.object(
            ai,
            "generate_exam",
            return_value=[stored_question()],
        ) as generate_exam:
            response = ai.generate_subject_exam(
                request=ExamGenerationRequest(
                    subject_id=7,
                    question_count=10,
                    difficulty="hard",
                    question_types=["open"],
                ),
                current_user=SimpleNamespace(id=3),
            )

        compiled = db.statement.compile(dialect=postgresql.dialect())
        self.assertIn("subjects.id", str(compiled))
        self.assertIn("subjects.user_id", str(compiled))
        self.assertIn(7, compiled.params.values())
        self.assertIn(3, compiled.params.values())
        self.assertEqual(10, response.requested_count)
        self.assertEqual(1, response.generated_count)
        self.assertEqual("open", response.questions[0].type)
        self.assertFalse(hasattr(response.questions[0], "correct_answers"))
        self.assertFalse(hasattr(response.questions[0], "sample_answer"))
        generate_exam.assert_called_once_with(
            db=db,
            user_id=3,
            subject_id=7,
            requested_count=10,
            difficulty="hard",
            question_types=["open"],
        )

    def test_foreign_or_missing_subject_returns_404(self):
        with patch.object(
            ai,
            "Session",
            return_value=FakeRouteSession(None),
        ), patch.object(ai, "generate_exam") as generate_exam:
            with self.assertRaises(HTTPException) as raised:
                ai.generate_subject_exam(
                    request=ExamGenerationRequest(subject_id=7),
                    current_user=SimpleNamespace(id=3),
                )

        self.assertEqual(404, raised.exception.status_code)
        generate_exam.assert_not_called()

    def test_service_errors_are_mapped(self):
        cases = (
            (exam_generation_service.NoExamContentError(), 409),
            (exam_generation_service.InvalidExamResponseError(), 502),
            (APIError(503, {"error": {"message": "offline"}}), 503),
        )

        for error, expected_status in cases:
            with self.subTest(expected_status=expected_status), patch.object(
                ai,
                "Session",
                return_value=FakeRouteSession(SimpleNamespace(id=7)),
            ), patch.object(
                ai,
                "generate_exam",
                side_effect=error,
            ):
                with self.assertRaises(HTTPException) as raised:
                    ai.generate_subject_exam(
                        request=ExamGenerationRequest(subject_id=7),
                        current_user=SimpleNamespace(id=3),
                    )

                self.assertEqual(expected_status, raised.exception.status_code)


if __name__ == "__main__":
    unittest.main()
