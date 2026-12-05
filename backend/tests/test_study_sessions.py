import unittest
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import Base
from app.models.document import Document
from app.models.flashcard import Flashcard
from app.models.flashcard_deck import FlashcardDeck
from app.models.flashcard_study_answer import FlashcardStudyAnswer
from app.models.flashcard_study_session import FlashcardStudySession
from app.models.subject import Subject
from app.models.user import User
from app.routers import flashcards
from app.schemas.flashcard import StudyAnswerCreate, StudySessionStart


class StudySessionTests(unittest.TestCase):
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
                FlashcardDeck.__table__,
                Flashcard.__table__,
                FlashcardStudySession.__table__,
                FlashcardStudyAnswer.__table__,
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
        self.document = self._document(self.subject.id, "RAG.pdf")
        self.other_document = self._document(self.other_subject.id, "Fremd.pdf")
        self.deck, self.cards = self._deck(self.document.id, "RAG-Karten", 3)
        self.second_deck, self.second_cards = self._deck(
            self.document.id,
            "Zweiter Satz",
            1,
        )
        self.other_deck, self.other_cards = self._deck(
            self.other_document.id,
            "Fremder Satz",
            1,
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def _document(self, subject_id, filename):
        document = Document(
            filename=filename,
            file_path=f"C:/uploads/{filename}",
            subject_id=subject_id,
            file_size=1024,
            processing_status="completed",
        )
        self.db.add(document)
        self.db.flush()
        return document

    def _deck(self, document_id, title, count):
        deck = FlashcardDeck(document_id=document_id, title=title)
        self.db.add(deck)
        self.db.flush()
        cards = [
            Flashcard(
                deck_id=deck.id,
                question=f"Frage {title} {position}",
                answer=f"Antwort {position}",
                pages=[position + 1],
                position=position,
            )
            for position in range(count)
        ]
        self.db.add_all(cards)
        self.db.flush()
        return deck, cards

    def _start(self, restart=False):
        return flashcards.start_study_session(
            deck_id=self.deck.id,
            data=StudySessionStart(restart_active=restart),
            db=self.db,
            current_user=self.user,
        )

    def _answer(self, session_id, card_id, known):
        return flashcards.answer_study_card(
            session_id=session_id,
            data=StudyAnswerCreate(flashcard_id=card_id, known=known),
            db=self.db,
            current_user=self.user,
        )

    def _complete_all(self, study_session, known_values):
        current = study_session
        for card, known in zip(study_session.cards, known_values):
            current = self._answer(study_session.id, card.id, known)
        return flashcards.complete_study_session(
            session_id=current.id,
            db=self.db,
            current_user=self.user,
        )

    def test_start_and_resume_returns_same_active_session(self):
        self.assertIsNone(
            flashcards.get_active_study_session(
                self.deck.id,
                self.db,
                self.user,
            )
        )

        first = self._start()
        resumed = self._start()
        active = flashcards.get_active_study_session(
            self.deck.id,
            self.db,
            self.user,
        )

        self.assertEqual(first.id, resumed.id)
        self.assertEqual(first.id, active.id)
        self.assertEqual([card.id for card in self.cards], [card.id for card in first.cards])
        self.assertEqual(0, first.answered_count)
        self.assertIsNone(first.success_rate)

    def test_known_and_unknown_answers_update_progress_and_success(self):
        study_session = self._start()
        after_known = self._answer(study_session.id, self.cards[0].id, True)
        after_unknown = self._answer(study_session.id, self.cards[1].id, False)

        self.assertEqual(1, after_known.known_count)
        self.assertEqual(1, after_unknown.known_count)
        self.assertEqual(1, after_unknown.unknown_count)
        self.assertEqual(2, after_unknown.answered_count)
        self.assertAlmostEqual(66.7, after_unknown.progress_percent)
        self.assertEqual(50.0, after_unknown.success_rate)

    def test_partial_progress_is_restored_with_answered_cards(self):
        study_session = self._start()
        self._answer(study_session.id, self.cards[0].id, False)
        self.db.expire_all()

        restored = flashcards.get_active_study_session(
            self.deck.id,
            self.db,
            self.user,
        )
        result = flashcards.get_study_session(
            study_session.id,
            self.db,
            self.user,
        )

        self.assertEqual(1, restored.answered_count)
        self.assertFalse(restored.cards[0].known)
        self.assertIsNone(restored.cards[1].known)
        self.assertEqual(restored, result)

    def test_duplicate_answer_and_foreign_deck_card_are_rejected(self):
        study_session = self._start()
        self._answer(study_session.id, self.cards[0].id, True)

        with self.assertRaises(HTTPException) as duplicate:
            self._answer(study_session.id, self.cards[0].id, False)
        self.assertEqual(409, duplicate.exception.status_code)

        with self.assertRaises(HTTPException) as foreign_card:
            self._answer(
                study_session.id,
                self.second_cards[0].id,
                True,
            )
        self.assertEqual(404, foreign_card.exception.status_code)

    def test_foreign_session_is_hidden(self):
        foreign_session = FlashcardStudySession(
            deck_id=self.other_deck.id,
            card_ids=[self.other_cards[0].id],
            mode="full",
            status="active",
        )
        self.db.add(foreign_session)
        self.db.commit()

        with self.assertRaises(HTTPException) as raised:
            flashcards.get_study_session(
                foreign_session.id,
                self.db,
                self.user,
            )
        self.assertEqual(404, raised.exception.status_code)

    def test_complete_requires_all_cards_and_blocks_later_answers(self):
        study_session = self._start()
        self._answer(study_session.id, self.cards[0].id, True)

        with self.assertRaises(HTTPException) as incomplete:
            flashcards.complete_study_session(
                study_session.id,
                self.db,
                self.user,
            )
        self.assertEqual(409, incomplete.exception.status_code)

        self._answer(study_session.id, self.cards[1].id, False)
        self._answer(study_session.id, self.cards[2].id, True)
        completed = flashcards.complete_study_session(
            study_session.id,
            self.db,
            self.user,
        )
        self.assertEqual("completed", completed.status)
        self.assertEqual(100.0, completed.progress_percent)

        with self.assertRaises(HTTPException) as after_completion:
            self._answer(study_session.id, self.cards[2].id, True)
        self.assertEqual(409, after_completion.exception.status_code)

    def test_review_session_contains_only_unknown_cards(self):
        completed = self._complete_all(self._start(), [True, False, False])
        review = flashcards.repeat_unknown_cards(
            completed.id,
            self.db,
            self.user,
        )

        self.assertEqual("review", review.mode)
        self.assertEqual(completed.id, review.source_session_id)
        self.assertEqual(
            [self.cards[1].id, self.cards[2].id],
            [card.id for card in review.cards],
        )

    def test_review_without_unknown_cards_is_rejected(self):
        completed = self._complete_all(self._start(), [True, True, True])

        with self.assertRaises(HTTPException) as raised:
            flashcards.repeat_unknown_cards(
                completed.id,
                self.db,
                self.user,
            )
        self.assertEqual(409, raised.exception.status_code)

    def test_new_full_round_preserves_completed_history(self):
        first = self._complete_all(self._start(), [True, True, False])
        second = self._start()
        history = flashcards.list_study_sessions(
            self.deck.id,
            self.db,
            self.user,
        )

        self.assertNotEqual(first.id, second.id)
        self.assertEqual(2, len(history))
        self.assertEqual({"completed", "active"}, {item.status for item in history})

    def test_explicit_restart_marks_old_active_round_abandoned(self):
        first = self._start()
        second = self._start(restart=True)
        self.db.expire_all()

        self.assertNotEqual(first.id, second.id)
        self.assertEqual(
            "abandoned",
            self.db.get(FlashcardStudySession, first.id).status,
        )

    def test_database_error_rolls_back_answer(self):
        study_session = self._start()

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
                self._answer(study_session.id, self.cards[0].id, True)

        rollback.assert_called_once()
        self.assertEqual(
            0,
            self.db.scalar(select(func.count(FlashcardStudyAnswer.id))),
        )

    def test_deck_and_document_deletion_cascade_study_data(self):
        first = self._start()
        self._answer(first.id, self.cards[0].id, False)
        self.db.delete(self.deck)
        self.db.commit()

        self.assertEqual(
            0,
            self.db.scalar(select(func.count(FlashcardStudySession.id))),
        )
        self.assertEqual(
            0,
            self.db.scalar(select(func.count(FlashcardStudyAnswer.id))),
        )

        deck, cards = self._deck(self.document.id, "Neu", 1)
        self.db.commit()
        session = FlashcardStudySession(
            deck_id=deck.id,
            card_ids=[cards[0].id],
            mode="full",
            status="active",
        )
        self.db.add(session)
        self.db.commit()
        self.db.delete(self.document)
        self.db.commit()

        self.assertEqual(
            0,
            self.db.scalar(select(func.count(FlashcardStudySession.id))),
        )


if __name__ == "__main__":
    unittest.main()
