import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from google.genai.errors import APIError
from pydantic import ValidationError
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import Base
from app.models.document import Document
from app.models.flashcard import Flashcard
from app.models.flashcard_deck import FlashcardDeck
from app.models.subject import Subject
from app.models.user import User
from app.routers import flashcards
from app.schemas.flashcard import FlashcardDeckCreate


class FlashcardPersistenceTests(unittest.TestCase):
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

        self.document = self._create_document(
            self.subject.id,
            "RAG.pdf",
        )
        self.foreign_document = self._create_document(
            self.other_subject.id,
            "Fremd.pdf",
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def _create_document(self, subject_id, filename, status="completed"):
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

    def _generated_cards(self):
        return [
            {
                "question": "Was ist RAG?",
                "answer": "RAG verbindet Retrieval und Generation.",
                "pages": [2],
            },
            {
                "question": "Welche Aufgabe haben Embeddings?",
                "answer": "Embeddings bilden Inhalte als Vektoren ab.",
                "pages": [4, 5],
            },
        ]

    def _create_deck(self, title=None):
        with patch.object(
            flashcards,
            "generate_flashcards",
            return_value=self._generated_cards(),
        ):
            return flashcards.create_flashcard_deck(
                data=FlashcardDeckCreate(
                    document_id=self.document.id,
                    count=5,
                    title=title,
                ),
                db=self.db,
                current_user=self.user,
            )

    def test_generation_saves_deck_cards_sources_and_order(self):
        detail = self._create_deck()

        self.assertEqual("Lernkarten – RAG", detail.title)
        self.assertEqual(2, detail.card_count)
        self.assertEqual([0, 1], [card.position for card in detail.cards])
        self.assertEqual([2], detail.cards[0].pages)
        self.assertEqual([4, 5], detail.cards[1].pages)
        self.assertEqual(
            1,
            self.db.scalar(select(func.count(FlashcardDeck.id))),
        )
        self.assertEqual(
            2,
            self.db.scalar(select(func.count(Flashcard.id))),
        )

    def test_multiple_decks_per_document_are_listed(self):
        first = self._create_deck("Erster Satz")
        second = self._create_deck("Zweiter Satz")

        listed = flashcards.list_document_decks(
            document_id=self.document.id,
            db=self.db,
            current_user=self.user,
        )

        self.assertEqual({first.id, second.id}, {deck.id for deck in listed})
        self.assertEqual([2, 2], [deck.card_count for deck in listed])

    def test_saved_deck_loads_in_position_order_without_gemini(self):
        created = self._create_deck()

        with patch.object(
            flashcards,
            "generate_flashcards",
        ) as generate_flashcards:
            loaded = flashcards.get_flashcard_deck(
                deck_id=created.id,
                db=self.db,
                current_user=self.user,
            )

        generate_flashcards.assert_not_called()
        self.assertEqual([0, 1], [card.position for card in loaded.cards])
        self.assertEqual(
            ["Was ist RAG?", "Welche Aufgabe haben Embeddings?"],
            [card.question for card in loaded.cards],
        )

    def test_delete_deck_cascades_cards(self):
        created = self._create_deck()
        card_ids = [card.id for card in created.cards]

        flashcards.delete_flashcard_deck(
            deck_id=created.id,
            db=self.db,
            current_user=self.user,
        )

        self.assertIsNone(self.db.get(FlashcardDeck, created.id))
        self.assertEqual(
            0,
            self.db.scalar(
                select(func.count(Flashcard.id)).where(
                    Flashcard.id.in_(card_ids)
                )
            ),
        )

    def test_delete_document_cascades_decks_and_cards(self):
        created = self._create_deck()
        deck_id = created.id
        self.db.delete(self.document)
        self.db.commit()

        with Session(self.engine) as verification_db:
            self.assertIsNone(verification_db.get(FlashcardDeck, deck_id))
            self.assertEqual(
                0,
                verification_db.scalar(select(func.count(Flashcard.id))),
            )

    def test_foreign_document_and_deck_are_hidden(self):
        foreign_deck = FlashcardDeck(
            document_id=self.foreign_document.id,
            title="Fremder Satz",
        )
        self.db.add(foreign_deck)
        self.db.commit()

        calls = (
            lambda: flashcards.create_flashcard_deck(
                FlashcardDeckCreate(
                    document_id=self.foreign_document.id,
                    count=5,
                ),
                self.db,
                self.user,
            ),
            lambda: flashcards.list_document_decks(
                self.foreign_document.id,
                self.db,
                self.user,
            ),
            lambda: flashcards.get_flashcard_deck(
                foreign_deck.id,
                self.db,
                self.user,
            ),
            lambda: flashcards.delete_flashcard_deck(
                foreign_deck.id,
                self.db,
                self.user,
            ),
        )

        for call in calls:
            with self.subTest(call=call), self.assertRaises(
                HTTPException
            ) as raised:
                call()
            self.assertEqual(404, raised.exception.status_code)

    def test_unprocessed_document_does_not_generate_or_save(self):
        self.document.processing_status = "processing"
        self.db.commit()

        with patch.object(
            flashcards,
            "generate_flashcards",
        ) as generate_flashcards:
            with self.assertRaises(HTTPException) as raised:
                self._call_create_direct()

        self.assertEqual(409, raised.exception.status_code)
        generate_flashcards.assert_not_called()
        self.assertEqual(
            0,
            self.db.scalar(select(func.count(FlashcardDeck.id))),
        )

    def test_empty_generation_is_not_saved(self):
        with patch.object(
            flashcards,
            "generate_flashcards",
            return_value=[],
        ), patch.object(
            self.db,
            "rollback",
            wraps=self.db.rollback,
        ) as rollback:
            with self.assertRaises(HTTPException) as raised:
                flashcards.create_flashcard_deck(
                    data=FlashcardDeckCreate(
                        document_id=self.document.id,
                        count=5,
                    ),
                    db=self.db,
                    current_user=self.user,
                )

        self.assertEqual(502, raised.exception.status_code)
        rollback.assert_called_once()
        self.assertEqual(
            0,
            self.db.scalar(select(func.count(FlashcardDeck.id))),
        )

    def test_generation_and_database_errors_roll_back(self):
        cases = (
            (
                APIError(503, {"error": {"message": "offline"}}),
                503,
            ),
            (SQLAlchemyError("Speichern fehlgeschlagen"), None),
        )

        for error, expected_status in cases:
            with self.subTest(error=error):
                generate_patch = patch.object(
                    flashcards,
                    "generate_flashcards",
                    side_effect=error if expected_status else None,
                    return_value=(
                        None if expected_status else self._generated_cards()
                    ),
                )
                commit_patch = (
                    patch.object(self.db, "commit", side_effect=error)
                    if expected_status is None
                    else patch.object(self.db, "commit", wraps=self.db.commit)
                )

                with generate_patch, commit_patch, patch.object(
                    self.db,
                    "rollback",
                    wraps=self.db.rollback,
                ) as rollback:
                    if expected_status is None:
                        with self.assertRaises(SQLAlchemyError):
                            self._call_create_direct()
                    else:
                        with self.assertRaises(HTTPException) as raised:
                            self._call_create_direct()
                        self.assertEqual(
                            expected_status,
                            raised.exception.status_code,
                        )

                rollback.assert_called_once()
                self.assertEqual(
                    0,
                    self.db.scalar(select(func.count(FlashcardDeck.id))),
                )

    def _call_create_direct(self):
        return flashcards.create_flashcard_deck(
            data=FlashcardDeckCreate(
                document_id=self.document.id,
                count=5,
            ),
            db=self.db,
            current_user=self.user,
        )

    def test_invalid_title_is_rejected(self):
        with self.assertRaises(ValidationError):
            FlashcardDeckCreate(
                document_id=self.document.id,
                title="   ",
            )


if __name__ == "__main__":
    unittest.main()
