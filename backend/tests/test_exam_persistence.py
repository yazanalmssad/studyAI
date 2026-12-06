import unittest
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import Base
from app.models.document import Document
from app.models.exam import Exam
from app.models.exam_answer import ExamAnswer
from app.models.exam_question import ExamQuestion
from app.models.subject import Subject
from app.models.user import User
from app.routers import exams
from app.schemas.exam import (
    ExamAnswerUpdate,
    ExamCreateRequest,
    ExamQuestionWithSolution,
    ExamSource,
)
from app.services.exam_generation_service import NoExamContentError


class ExamPersistenceTests(unittest.TestCase):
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
                Exam.__table__,
                ExamQuestion.__table__,
                ExamAnswer.__table__,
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
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def _generated_questions(self, first_document_id=11, second_document_id=22):
        return [
            ExamQuestionWithSolution(
                type="single_choice",
                question="Wofür steht RAG?",
                difficulty="medium",
                options=[
                    "Retrieval-Augmented Generation",
                    "Random Answer Generation",
                    "Recursive AI Graph",
                    "Retrieval Automation Gateway",
                ],
                correct_answers=[0],
                sample_answer="RAG steht für Retrieval-Augmented Generation.",
                max_points=2,
                sources=[
                    ExamSource(
                        document_id=first_document_id,
                        filename="RAG.pdf",
                        pages=[2],
                    )
                ],
            ),
            ExamQuestionWithSolution(
                type="multiple_choice",
                question=(
                    "Welche Aussagen zu Embeddings stimmen? "
                    "Mehrere Antworten sind richtig."
                ),
                difficulty="medium",
                options=[
                    "Sie bilden Inhalte als Vektoren ab.",
                    "Sie unterstützen Ähnlichkeitssuche.",
                    "Sie ersetzen jede Datenbank.",
                    "Sie bestehen immer aus Klartext.",
                ],
                correct_answers=[0, 1],
                sample_answer="Embeddings bilden Inhalte als Vektoren ab.",
                max_points=4,
                sources=[
                    ExamSource(
                        document_id=second_document_id,
                        filename="Embeddings.pdf",
                        pages=[4, 5],
                    )
                ],
            ),
            ExamQuestionWithSolution(
                type="open",
                question="Erklären Sie semantische Suche.",
                difficulty="medium",
                options=[],
                correct_answers=[],
                sample_answer="Semantische Suche vergleicht Bedeutungsvektoren.",
                max_points=6,
                sources=[
                    ExamSource(
                        document_id=second_document_id,
                        filename="Embeddings.pdf",
                        pages=[8],
                    )
                ],
            ),
        ]

    def _create_exam(self):
        with patch.object(
            exams,
            "generate_exam",
            return_value=self._generated_questions(),
        ):
            return exams.create_exam(
                data=ExamCreateRequest(
                    subject_id=self.subject.id,
                    question_count=5,
                ),
                db=self.db,
                current_user=self.user,
            )

    def test_create_saves_questions_solutions_and_multiple_pdf_sources(self):
        detail = self._create_exam()
        stored_questions = self.db.scalars(
            select(ExamQuestion).order_by(ExamQuestion.position)
        ).all()

        self.assertEqual("in_progress", detail.status)
        self.assertEqual(3, detail.question_count)
        self.assertEqual([0, 1, 2], [question.position for question in detail.questions])
        self.assertFalse(hasattr(detail.questions[0], "correct_answers"))
        self.assertFalse(hasattr(detail.questions[0], "sample_answer"))
        self.assertEqual([0], stored_questions[0].correct_answers)
        self.assertIn("Retrieval-Augmented", stored_questions[0].sample_answer)
        self.assertEqual(
            {"RAG.pdf", "Embeddings.pdf"},
            {
                source["filename"]
                for question in stored_questions
                for source in question.sources
            },
        )

    def test_list_and_load_use_database_without_gemini_or_solutions(self):
        created = self._create_exam()

        with patch.object(exams, "generate_exam") as generate_exam:
            listed = exams.list_subject_exams(
                self.subject.id,
                self.db,
                self.user,
            )
            loaded = exams.get_exam(created.id, self.db, self.user)

        generate_exam.assert_not_called()
        self.assertEqual(1, len(listed))
        self.assertEqual(3, listed[0].question_count)
        self.assertEqual(0, listed[0].answered_count)
        serialized = loaded.model_dump()
        self.assertNotIn("correct_answers", str(serialized))
        self.assertNotIn("sample_answer", str(serialized))

    def test_questions_and_source_snapshots_survive_pdf_deletion(self):
        first_document = Document(
            subject_id=self.subject.id,
            filename="RAG.pdf",
            file_path="C:/uploads/RAG.pdf",
            file_size=1024,
            processing_status="completed",
        )
        second_document = Document(
            subject_id=self.subject.id,
            filename="Embeddings.pdf",
            file_path="C:/uploads/Embeddings.pdf",
            file_size=1024,
            processing_status="completed",
        )
        self.db.add_all([first_document, second_document])
        self.db.flush()

        with patch.object(
            exams,
            "generate_exam",
            return_value=self._generated_questions(
                first_document.id,
                second_document.id,
            ),
        ):
            created = exams.create_exam(
                ExamCreateRequest(subject_id=self.subject.id),
                self.db,
                self.user,
            )

        self.db.delete(first_document)
        self.db.delete(second_document)
        self.db.commit()
        loaded = exams.get_exam(created.id, self.db, self.user)

        self.assertEqual(3, loaded.question_count)
        self.assertEqual(
            {"RAG.pdf", "Embeddings.pdf"},
            {
                source.filename
                for question in loaded.questions
                for source in question.sources
            },
        )

    def test_choice_and_open_answers_are_upserted_without_duplicates(self):
        created = self._create_exam()
        single, _multiple, open_question = created.questions
        first = exams.save_exam_answer(
            created.id,
            single.id,
            ExamAnswerUpdate(selected_answers=[1]),
            self.db,
            self.user,
        )
        updated = exams.save_exam_answer(
            created.id,
            single.id,
            ExamAnswerUpdate(selected_answers=[0]),
            self.db,
            self.user,
        )
        open_answer = exams.save_exam_answer(
            created.id,
            open_question.id,
            ExamAnswerUpdate(text_answer="Bedeutungen werden als Vektoren verglichen."),
            self.db,
            self.user,
        )

        self.assertEqual(first.id, updated.id)
        self.assertEqual([0], updated.selected_answers)
        self.assertIn("Vektoren", open_answer.text_answer)
        self.assertEqual(
            2,
            self.db.scalar(select(func.count(ExamAnswer.id))),
        )
        loaded = exams.get_exam(created.id, self.db, self.user)
        self.assertEqual(2, loaded.answered_count)

    def test_empty_answers_are_allowed_and_not_counted_as_answered(self):
        created = self._create_exam()
        single = created.questions[0]
        response = exams.save_exam_answer(
            created.id,
            single.id,
            ExamAnswerUpdate(),
            self.db,
            self.user,
        )

        self.assertEqual([], response.selected_answers)
        self.assertEqual(
            0,
            exams.get_exam(created.id, self.db, self.user).answered_count,
        )

    def test_invalid_answer_shapes_and_indexes_are_rejected(self):
        created = self._create_exam()
        single, multiple, open_question = created.questions
        cases = (
            (single.id, ExamAnswerUpdate(selected_answers=[0, 1])),
            (multiple.id, ExamAnswerUpdate(selected_answers=[4])),
            (open_question.id, ExamAnswerUpdate(selected_answers=[0])),
            (single.id, ExamAnswerUpdate(text_answer="Freitext")),
        )

        for question_id, data in cases:
            with self.subTest(question_id=question_id), self.assertRaises(
                HTTPException
            ) as raised:
                exams.save_exam_answer(
                    created.id,
                    question_id,
                    data,
                    self.db,
                    self.user,
                )

            self.assertEqual(422, raised.exception.status_code)

        self.assertEqual(
            0,
            self.db.scalar(select(func.count(ExamAnswer.id))),
        )

    def test_foreign_exams_and_questions_are_hidden(self):
        created = self._create_exam()
        foreign_exam = Exam(
            subject_id=self.other_subject.id,
            title="Fremde Klausur",
            difficulty="medium",
            status="in_progress",
        )
        self.db.add(foreign_exam)
        self.db.flush()
        foreign_question = ExamQuestion(
            exam_id=foreign_exam.id,
            position=0,
            type="open",
            question="Fremde Frage",
            difficulty="medium",
            options=[],
            correct_answers=[],
            sample_answer="Fremde Lösung",
            max_points=2,
            sources=[{"document_id": 9, "filename": "Fremd.pdf", "pages": [1]}],
        )
        self.db.add(foreign_question)
        self.db.commit()

        calls = (
            lambda: exams.get_exam(foreign_exam.id, self.db, self.user),
            lambda: exams.delete_exam(foreign_exam.id, self.db, self.user),
            lambda: exams.save_exam_answer(
                created.id,
                foreign_question.id,
                ExamAnswerUpdate(text_answer="Versuch"),
                self.db,
                self.user,
            ),
        )

        for call in calls:
            with self.subTest(call=call), self.assertRaises(HTTPException) as raised:
                call()
            self.assertEqual(404, raised.exception.status_code)

    def test_submit_is_idempotent_and_blocks_later_changes(self):
        created = self._create_exam()
        first = exams.submit_exam(created.id, self.db, self.user)
        second = exams.submit_exam(created.id, self.db, self.user)

        self.assertEqual("submitted", first.status)
        self.assertEqual(first.submitted_at, second.submitted_at)

        with self.assertRaises(HTTPException) as raised:
            exams.save_exam_answer(
                created.id,
                created.questions[0].id,
                ExamAnswerUpdate(selected_answers=[0]),
                self.db,
                self.user,
            )

        self.assertEqual(409, raised.exception.status_code)

    def test_delete_and_subject_delete_cascade_questions_and_answers(self):
        created = self._create_exam()
        exams.save_exam_answer(
            created.id,
            created.questions[0].id,
            ExamAnswerUpdate(selected_answers=[0]),
            self.db,
            self.user,
        )
        exams.delete_exam(created.id, self.db, self.user)

        self.assertEqual(0, self.db.scalar(select(func.count(Exam.id))))
        self.assertEqual(0, self.db.scalar(select(func.count(ExamQuestion.id))))
        self.assertEqual(0, self.db.scalar(select(func.count(ExamAnswer.id))))

        second = self._create_exam()
        self.db.delete(self.subject)
        self.db.commit()
        self.assertIsNotNone(second.id)
        self.assertEqual(0, self.db.scalar(select(func.count(Exam.id))))

    def test_generation_and_database_errors_roll_back(self):
        with patch.object(
            exams,
            "generate_exam",
            side_effect=NoExamContentError(),
        ), patch.object(
            self.db,
            "rollback",
            wraps=self.db.rollback,
        ) as rollback:
            with self.assertRaises(HTTPException) as raised:
                exams.create_exam(
                    ExamCreateRequest(subject_id=self.subject.id),
                    self.db,
                    self.user,
                )

        self.assertEqual(409, raised.exception.status_code)
        rollback.assert_called_once()

        with patch.object(
            exams,
            "generate_exam",
            return_value=self._generated_questions(),
        ), patch.object(
            self.db,
            "commit",
            side_effect=SQLAlchemyError("Speichern fehlgeschlagen"),
        ), patch.object(
            self.db,
            "rollback",
            wraps=self.db.rollback,
        ) as rollback:
            with self.assertRaises(SQLAlchemyError):
                exams.create_exam(
                    ExamCreateRequest(subject_id=self.subject.id),
                    self.db,
                    self.user,
                )

        rollback.assert_called_once()
        self.assertEqual(0, self.db.scalar(select(func.count(Exam.id))))

    def test_answer_database_error_rolls_back(self):
        created = self._create_exam()

        with patch.object(
            self.db,
            "commit",
            side_effect=SQLAlchemyError("Speichern fehlgeschlagen"),
        ), patch.object(
            self.db,
            "rollback",
            wraps=self.db.rollback,
        ) as rollback:
            with self.assertRaises(SQLAlchemyError):
                exams.save_exam_answer(
                    created.id,
                    created.questions[0].id,
                    ExamAnswerUpdate(selected_answers=[0]),
                    self.db,
                    self.user,
                )

        rollback.assert_called_once()
        self.assertEqual(0, self.db.scalar(select(func.count(ExamAnswer.id))))


if __name__ == "__main__":
    unittest.main()
