import unittest
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from google.genai.errors import APIError
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import Base
from app.models.exam import Exam
from app.models.exam_answer import ExamAnswer
from app.models.exam_grade import ExamGrade
from app.models.exam_question import ExamQuestion
from app.models.exam_question_grade import ExamQuestionGrade
from app.models.subject import Subject
from app.models.user import User
from app.routers import exams
from app.services import exam_grading_service


class ExamGradePersistenceTests(unittest.TestCase):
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
                Exam.__table__,
                ExamQuestion.__table__,
                ExamAnswer.__table__,
                ExamGrade.__table__,
                ExamQuestionGrade.__table__,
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

    def _create_exam(self, subject=None, status="submitted", with_open=True):
        exam = Exam(
            subject_id=(subject or self.subject).id,
            title="Übungsklausur – KI",
            difficulty="medium",
            status=status,
            submitted_at=(
                datetime.now(timezone.utc)
                if status == "submitted"
                else None
            ),
        )
        self.db.add(exam)
        self.db.flush()
        questions = [
            ExamQuestion(
                exam_id=exam.id,
                position=0,
                type="single_choice",
                question="Wofür steht RAG?",
                difficulty="medium",
                options=["Retrieval-Augmented Generation", "Random Answer"],
                correct_answers=[0],
                sample_answer="RAG steht für Retrieval-Augmented Generation.",
                max_points=2,
                sources=[{"document_id": 1, "filename": "RAG.pdf", "pages": [2]}],
            ),
            ExamQuestion(
                exam_id=exam.id,
                position=1,
                type="multiple_choice",
                question="Welche Aussagen stimmen?",
                difficulty="medium",
                options=["Vektoren", "Suche", "Nur Klartext"],
                correct_answers=[0, 1],
                sample_answer="Embeddings unterstützen Vektoren und Suche.",
                max_points=4,
                sources=[{"document_id": 1, "filename": "RAG.pdf", "pages": [3]}],
            ),
        ]

        if with_open:
            questions.append(
                ExamQuestion(
                    exam_id=exam.id,
                    position=2,
                    type="open",
                    question="Erkläre semantische Suche.",
                    difficulty="medium",
                    options=[],
                    correct_answers=[],
                    sample_answer="Bedeutungsvektoren werden verglichen.",
                    max_points=6,
                    sources=[{"document_id": 1, "filename": "RAG.pdf", "pages": [4]}],
                )
            )

        self.db.add_all(questions)
        self.db.flush()
        answers = [
            ExamAnswer(exam_question_id=questions[0].id, selected_answers=[0]),
            # Eine von zwei richtigen Antworten ergibt 2 von 4 Punkten.
            ExamAnswer(exam_question_id=questions[1].id, selected_answers=[0]),
        ]

        if with_open:
            answers.append(
                ExamAnswer(
                    exam_question_id=questions[2].id,
                    text_answer="Semantische Suche vergleicht Bedeutungen.",
                )
            )

        self.db.add_all(answers)
        self.db.commit()
        return exam, questions

    @staticmethod
    def _gemini_grade(points=3.5, maximum=6):
        return SimpleNamespace(
            parsed={
                "awarded_points": points,
                "max_points": maximum,
                "feedback": "Die Grundidee ist korrekt erklärt.",
                "strengths": ["Bedeutungsvergleich erkannt"],
                "improvements": ["Vektoren genauer erläutern"],
            },
            text="structured-json",
        )

    def test_first_grade_is_complete_and_reused_by_post_and_get(self):
        exam, questions = self._create_exam()

        with patch.object(
            exam_grading_service.client.models,
            "generate_content",
            return_value=self._gemini_grade(),
        ) as generate_content:
            created = exams.create_exam_grade(exam.id, self.db, self.user)

        self.assertEqual(1, generate_content.call_count)
        self.assertEqual(7.5, created.awarded_points)
        self.assertEqual(12, created.max_points)
        self.assertEqual(62.5, created.percentage)
        self.assertEqual(3, created.graded_question_count)
        self.assertEqual(2, created.questions[0].awarded_points)
        self.assertEqual(2, created.questions[1].awarded_points)
        self.assertEqual(3.5, created.questions[2].awarded_points)
        self.assertEqual(
            "Die Grundidee ist korrekt erklärt.",
            created.questions[2].feedback,
        )
        self.assertEqual([0], created.questions[0].correct_answers)
        self.assertIn("Bedeutungsvektoren", created.questions[2].sample_answer)
        self.assertEqual(1, self.db.scalar(select(func.count(ExamGrade.id))))
        self.assertEqual(
            3,
            self.db.scalar(select(func.count(ExamQuestionGrade.id))),
        )

        with patch.object(
            exam_grading_service.client.models,
            "generate_content",
        ) as generate_content:
            repeated = exams.create_exam_grade(exam.id, self.db, self.user)
            loaded = exams.get_exam_grade(exam.id, self.db, self.user)

        generate_content.assert_not_called()
        self.assertEqual(created.grade_id, repeated.grade_id)
        self.assertEqual(created.awarded_points, repeated.awarded_points)
        self.assertEqual(created.questions, repeated.questions)
        self.assertEqual(repeated.model_dump(), loaded.model_dump())
        self.assertEqual(
            {question.id for question in questions},
            {result.question_id for result in loaded.questions},
        )

    def test_missing_foreign_and_running_grades_are_protected(self):
        submitted, _ = self._create_exam()
        running, _ = self._create_exam(status="in_progress", with_open=False)
        foreign, _ = self._create_exam(subject=self.other_subject, with_open=False)

        with patch.object(
            exam_grading_service.client.models,
            "generate_content",
        ) as generate_content:
            with self.assertRaises(HTTPException) as missing:
                exams.get_exam_grade(submitted.id, self.db, self.user)
            with self.assertRaises(HTTPException) as running_error:
                exams.create_exam_grade(running.id, self.db, self.user)
            with self.assertRaises(HTTPException) as foreign_error:
                exams.create_exam_grade(foreign.id, self.db, self.user)

        self.assertEqual(404, missing.exception.status_code)
        self.assertIn("noch keine Bewertung", missing.exception.detail)
        self.assertEqual(409, running_error.exception.status_code)
        self.assertEqual(404, foreign_error.exception.status_code)
        generate_content.assert_not_called()

    def test_gemini_and_database_errors_leave_no_partial_grade(self):
        gemini_exam, _ = self._create_exam()

        with patch.object(
            exam_grading_service.client.models,
            "generate_content",
            side_effect=APIError(503, {"error": {"message": "offline"}}),
        ):
            with self.assertRaises(HTTPException) as raised:
                exams.create_exam_grade(gemini_exam.id, self.db, self.user)

        self.assertEqual(503, raised.exception.status_code)
        self.assertEqual(0, self.db.scalar(select(func.count(ExamGrade.id))))
        self.assertEqual(
            0,
            self.db.scalar(select(func.count(ExamQuestionGrade.id))),
        )

        database_exam, _ = self._create_exam(with_open=False)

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
                exams.create_exam_grade(database_exam.id, self.db, self.user)

        rollback.assert_called_once()
        self.assertIsNone(
            self.db.scalar(
                select(ExamGrade).where(ExamGrade.exam_id == database_exam.id)
            )
        )

    def test_unique_constraints_and_exam_delete_cascade(self):
        exam, questions = self._create_exam(with_open=False)
        created = exams.create_exam_grade(exam.id, self.db, self.user)

        duplicate_grade = ExamGrade(
            exam_id=exam.id,
            total_points=Decimal("4.00"),
            max_points=6,
            percentage=Decimal("66.67"),
        )
        self.db.add(duplicate_grade)

        with self.assertRaises(IntegrityError):
            self.db.commit()

        self.db.rollback()
        duplicate_question_grade = ExamQuestionGrade(
            exam_grade_id=created.grade_id,
            exam_question_id=questions[0].id,
            awarded_points=Decimal("2.00"),
            max_points=2,
            feedback="Doppelter Datensatz",
            strengths=[],
            improvements=[],
        )
        self.db.add(duplicate_question_grade)

        with self.assertRaises(IntegrityError):
            self.db.commit()

        self.db.rollback()
        exams.delete_exam(exam.id, self.db, self.user)
        self.assertEqual(0, self.db.scalar(select(func.count(ExamGrade.id))))
        self.assertEqual(
            0,
            self.db.scalar(select(func.count(ExamQuestionGrade.id))),
        )


if __name__ == "__main__":
    unittest.main()
