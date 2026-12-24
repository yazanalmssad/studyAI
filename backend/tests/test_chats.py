import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from google.genai.errors import APIError
from pydantic import ValidationError
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import Base
from app.models.chat import Chat
from app.models.chat_message import ChatMessage
from app.models.subject import Subject
from app.models.user import User
from app.routers import chats
from app.schemas.chat import ChatCreate, ChatMessageCreate, ChatRename


class ChatRouterTests(unittest.TestCase):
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
                Chat.__table__,
                ChatMessage.__table__,
            ],
        )
        self.db = Session(self.engine, expire_on_commit=False)

        self.user = User(email="student@example.com", password_hash="hash")
        self.other_user = User(email="other@example.com", password_hash="hash")
        self.db.add_all([self.user, self.other_user])
        self.db.flush()

        self.subject = Subject(name="Software Engineering 2", user_id=self.user.id)
        self.other_subject = Subject(name="Fremdes Fach", user_id=self.other_user.id)
        self.db.add_all([self.subject, self.other_subject])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def create_chat(self, title="Klausurvorbereitung"):
        return chats.create_chat(
            data=ChatCreate(subject_id=self.subject.id, title=title),
            db=self.db,
            current_user=self.user,
        )

    def test_create_multiple_list_and_rename_chats(self):
        first = self.create_chat("Klausurvorbereitung")
        second = self.create_chat("REST API verstehen")

        listed = chats.list_subject_chats(
            subject_id=self.subject.id,
            db=self.db,
            current_user=self.user,
        )

        self.assertEqual({first.id, second.id}, {chat.id for chat in listed})

        renamed = chats.rename_chat(
            chat_id=first.id,
            data=ChatRename(title="Prüfungsfragen"),
            db=self.db,
            current_user=self.user,
        )

        self.assertEqual("Prüfungsfragen", renamed.title)
        self.assertEqual(
            "Prüfungsfragen",
            self.db.get(Chat, first.id).title,
        )

    def test_foreign_subject_and_chat_are_hidden(self):
        with self.assertRaises(HTTPException) as subject_error:
            chats.create_chat(
                data=ChatCreate(
                    subject_id=self.other_subject.id,
                    title="Nicht erlaubt",
                ),
                db=self.db,
                current_user=self.user,
            )

        self.assertEqual(404, subject_error.exception.status_code)

        own_chat = self.create_chat()

        with self.assertRaises(HTTPException) as chat_error:
            chats.get_chat(
                chat_id=own_chat.id,
                db=self.db,
                current_user=self.other_user,
            )

        self.assertEqual(404, chat_error.exception.status_code)

    def test_messages_are_saved_loaded_and_sources_persisted(self):
        chat = self.create_chat()
        previous_updated_at = chat.updated_at
        rag_result = {
            "answer": "REST ist ein Architekturstil [Quelle 1].",
            "sources": [
                {
                    "chunk_id": 12,
                    "document_id": 3,
                    "filename": "VL-04-REST.pdf",
                    "page": 8,
                    "text": "REST ist ein Architekturstil.",
                }
            ],
        }

        with patch.object(
            chats,
            "answer_subject_question",
            return_value=rag_result,
        ):
            exchange = chats.send_message(
                chat_id=chat.id,
                data=ChatMessageCreate(content="Was ist REST?"),
                db=self.db,
                current_user=self.user,
            )

        self.assertEqual("user", exchange.user_message.role)
        self.assertEqual("assistant", exchange.assistant_message.role)
        self.assertEqual(
            "VL-04-REST.pdf",
            exchange.assistant_message.sources[0].filename,
        )

        loaded = chats.get_chat(
            chat_id=chat.id,
            db=self.db,
            current_user=self.user,
        )

        self.assertEqual(["user", "assistant"], [m.role for m in loaded.messages])
        # Die gespeicherte Quelle aus älteren Chats besitzt noch kein type.
        self.assertEqual("pdf", loaded.messages[1].sources[0].type)
        self.assertEqual(
            "VL-04-REST.pdf",
            loaded.messages[1].sources[0].filename,
        )
        self.assertLessEqual(
            loaded.messages[0].created_at,
            loaded.messages[1].created_at,
        )
        loaded_updated_at = loaded.updated_at
        if loaded_updated_at.tzinfo is None:
            loaded_updated_at = loaded_updated_at.replace(tzinfo=timezone.utc)
        if previous_updated_at.tzinfo is None:
            previous_updated_at = previous_updated_at.replace(
                tzinfo=timezone.utc
            )
        self.assertGreaterEqual(loaded_updated_at, previous_updated_at)

    def test_opt_in_and_mixed_sources_survive_reload(self):
        chat = self.create_chat()
        sources = [
            {"type": "pdf", "chunk_id": 1, "document_id": 2, "filename": "VL.pdf",
             "page": 7, "text": "Vektoren"},
            {"type": "web", "title": "HNSW", "url": "https://example.org/hnsw",
             "text": "Graphen"},
        ]
        result = {"answer": "Vektoren [PDF 1] und Graphen [Web 1]", "sources": sources}
        with patch.object(chats, "answer_subject_question", return_value=result) as answer:
            chats.send_message(
                chat.id, ChatMessageCreate(content="HNSW?", allow_web_search=True),
                self.db, self.user,
            )
        self.assertIs(answer.call_args.kwargs["allow_web_search"], True)
        with Session(self.engine) as db:
            loaded = chats.get_chat(chat.id, db, self.user)
            self.assertEqual(2, len(loaded.messages))
            self.assertEqual(sources, [s.model_dump() for s in loaded.messages[1].sources])
            self.assertEqual(result["answer"], loaded.messages[1].content)

    def test_foreign_chat_cannot_trigger_web_search(self):
        chat = self.create_chat()
        with patch.object(chats, "answer_subject_question") as answer:
            with self.assertRaises(HTTPException) as raised:
                chats.send_message(
                    chat.id, ChatMessageCreate(content="HNSW?", allow_web_search=True),
                    self.db, self.other_user,
                )
        self.assertEqual(404, raised.exception.status_code)
        answer.assert_not_called()
        self.assertEqual(0, self.db.scalar(select(func.count(ChatMessage.id))))

    def test_only_last_eight_messages_are_passed_as_history(self):
        chat = self.create_chat()
        start = datetime.now(timezone.utc) - timedelta(minutes=10)

        for index in range(10):
            self.db.add(
                ChatMessage(
                    chat_id=chat.id,
                    role="user" if index % 2 == 0 else "assistant",
                    content=f"Nachricht {index}",
                    sources=[],
                    created_at=start + timedelta(seconds=index),
                )
            )
        self.db.commit()

        with patch.object(
            chats,
            "answer_subject_question",
            return_value={"answer": "Folgeantwort", "sources": []},
        ) as answer_subject_question:
            chats.send_message(
                chat_id=chat.id,
                data=ChatMessageCreate(content="Welche Vorteile hat das?"),
                db=self.db,
                current_user=self.user,
            )

        history = answer_subject_question.call_args.kwargs[
            "conversation_history"
        ]
        self.assertIs(answer_subject_question.call_args.kwargs["allow_web_search"], False)
        self.assertEqual(8, len(history))
        self.assertEqual("Nachricht 2", history[0]["content"])
        self.assertEqual("Nachricht 9", history[-1]["content"])

    def test_rag_errors_roll_back_without_messages(self):
        chat = self.create_chat()

        cases = (
            (
                APIError(503, {"error": {"message": "offline"}}),
                503,
            ),
            (RuntimeError("Keine Textantwort"), 502),
        )

        for error, expected_status in cases:
            with self.subTest(expected_status=expected_status), patch.object(
                chats,
                "answer_subject_question",
                side_effect=error,
            ), patch.object(
                self.db,
                "rollback",
                wraps=self.db.rollback,
            ) as rollback:
                with self.assertRaises(HTTPException) as raised:
                    chats.send_message(
                        chat_id=chat.id,
                        data=ChatMessageCreate(content="Was ist REST?"),
                        db=self.db,
                        current_user=self.user,
                    )

            self.assertEqual(expected_status, raised.exception.status_code)
            rollback.assert_called_once()
            count = self.db.scalar(
                select(func.count(ChatMessage.id)).where(
                    ChatMessage.chat_id == chat.id
                )
            )
            self.assertEqual(0, count)

    def test_assessment_errors_are_safe_and_leave_no_partial_messages(self):
        chat = self.create_chat()
        chunk = {"chunk_id": 1, "document_id": 2, "filename": "VL.pdf",
                 "page": 7, "text": "Privater Inhalt"}
        cases = (
            (APIError(429, {"message": "provider-detail"}), 503, "Anfragelimit"),
            (APIError(400, {"message": "provider-detail"}), 502, "abgelehnt"),
            (TimeoutError("provider-detail"), 504, "nicht rechtzeitig"),
        )
        for error, code, hint in cases:
            with self.subTest(code=code), patch(
                "app.services.rag_service.search_subject_chunks", return_value=[chunk]
            ), patch(
                "app.services.chat_answer_service.client.models.generate_content", side_effect=error
            ) as generate, patch("app.services.web_search_service.search_web") as search:
                with self.assertRaises(HTTPException) as raised:
                    chats.send_message(
                        chat.id, ChatMessageCreate(content="Was ist RAG?", allow_web_search=True),
                        self.db, self.user,
                    )
                self.assertEqual(code, raised.exception.status_code)
                self.assertIn(hint, raised.exception.detail)
                self.assertNotIn("provider-detail", raised.exception.detail)
                self.assertEqual(0, self.db.scalar(select(func.count(ChatMessage.id))))
                generate.assert_called_once()
                search.assert_not_called()

    def test_database_error_rolls_back_both_messages(self):
        chat = self.create_chat()

        with patch.object(
            chats,
            "answer_subject_question",
            return_value={"answer": "Antwort", "sources": []},
        ), patch.object(
            self.db,
            "commit",
            side_effect=SQLAlchemyError("Commit fehlgeschlagen"),
        ), patch.object(self.db, "rollback", wraps=self.db.rollback) as rollback:
            with self.assertRaises(SQLAlchemyError):
                chats.send_message(
                    chat_id=chat.id,
                    data=ChatMessageCreate(content="Frage"),
                    db=self.db,
                    current_user=self.user,
                )

        rollback.assert_called_once()
        count = self.db.scalar(
            select(func.count(ChatMessage.id)).where(
                ChatMessage.chat_id == chat.id
            )
        )
        self.assertEqual(0, count)

    def test_delete_chat_and_subject_cascade_messages(self):
        chat = self.create_chat()
        message = ChatMessage(
            chat_id=chat.id,
            role="user",
            content="Test",
            sources=[],
        )
        self.db.add(message)
        self.db.commit()
        message_id = message.id

        chats.delete_chat(
            chat_id=chat.id,
            db=self.db,
            current_user=self.user,
        )

        with Session(self.engine) as verification_db:
            self.assertIsNone(verification_db.get(Chat, chat.id))
            self.assertIsNone(
                verification_db.get(ChatMessage, message_id)
            )

        # SQLite kann gelöschte IDs wiederverwenden. Das durch den DB-Cascade
        # gelöschte Objekt deshalb aus der Test-Identity-Map entfernen.
        self.db.expunge(message)

        second_chat = self.create_chat("Zweiter Chat")
        second_message = ChatMessage(
            chat_id=second_chat.id,
            role="assistant",
            content="Antwort",
            sources=[],
        )
        self.db.add(second_message)
        self.db.commit()
        second_message_id = second_message.id

        self.db.delete(self.subject)
        self.db.commit()

        with Session(self.engine) as verification_db:
            self.assertIsNone(verification_db.get(Chat, second_chat.id))
            self.assertIsNone(
                verification_db.get(ChatMessage, second_message_id)
            )

    def test_blank_title_and_message_are_rejected(self):
        with self.assertRaises(ValidationError):
            ChatCreate(subject_id=self.subject.id, title="   ")

        with self.assertRaises(ValidationError):
            ChatMessageCreate(content="   ")


if __name__ == "__main__":
    unittest.main()
