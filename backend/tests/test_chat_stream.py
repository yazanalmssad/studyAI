import json
import os
import socket
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread, get_ident
from unittest.mock import patch
from types import SimpleNamespace

import httpx
import uvicorn
from fastapi.testclient import TestClient
from google.genai import _api_client
from google.genai.errors import APIError
from pgvector.sqlalchemy import Vector
from sqlalchemy import create_engine, literal
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.services import chat_stream
from app.database import Base, get_db
from app.models.chat import Chat
from app.models.chat_message import ChatMessage
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.subject import Subject
from app.models.user import User
from app.routers import chats
from app.services import chat_answer_service as answer, retrieval_service, web_search_service as web
from main import app
from tests.web_chat_fixture import headers


EMBEDDING = "Embeddings stellen Texte als Vektoren dar."
WEB_QUOTE = "HNSW verwendet mehrschichtige Graphen."
QUESTION = "Was sind Embeddings und wie funktioniert HNSW?"


def assessment(context="partial", topic="HNSW", suitable=True):
    parts = []
    if context != "insufficient":
        parts.append({"question": "Was sind Embeddings?", "task": "definition", "answerable": True,
                      "pdf_answer": [{"text": EMBEDDING, "source_numbers": [1]}],
                      "web_suitable": False, "search_query": ""})
    if context != "sufficient":
        parts.append({"question": f"Wie funktioniert {topic}?", "task": "explanation", "answerable": False,
                      "pdf_answer": [], "web_suitable": suitable, "search_query": topic})
    return {"parts": parts}


def supplement(quote=WEB_QUOTE):
    return {"reliable": True, "sections": [
        {"text": WEB_QUOTE, "standalone": True, "task_id": 1,
         "evidence": [{"source_index": 1, "quote": quote}]},
    ]}


def frames(lines):
    """Liest SSE-Ereignisse beim Eintreffen der abschließenden Leerzeile."""
    event = None
    data = []
    for line in lines:
        if line.startswith(":"):
            continue
        if not line and event:
            yield event, json.loads("\n".join(data))
            event = None
            data = []
        elif line.startswith("event: "):
            event = line[7:]
        elif line.startswith("data: "):
            data.append(line[6:])
        elif line:
            raise AssertionError(f"Unerwartete SSE-Zeile {line}")


def stages(events):
    return [(e["stage"], e["status"]) for kind, e in events if kind == "status"]


class Fixture(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        engine = create_engine(f"sqlite:///{Path(directory, 'chats.sqlite').as_posix()}")
        self.addCleanup(engine.dispose)
        models = (User, Subject, Document, DocumentChunk, Chat, ChatMessage)
        Base.metadata.create_all(engine, tables=[m.__table__ for m in models])
        self.worker_closed = Event()
        self.session_records = []
        test = self

        class TrackedSession(Session):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                self.thread = get_ident()
                self.worker = False

            def close(self):
                # Sowohl Vorprüfung als auch Worker müssen die Session im
                # selben Thread wieder schließen, in dem sie geöffnet wurde.
                test.session_records.append((self.thread, get_ident(), self.worker))
                super().close()
                if self.worker:
                    test.worker_closed.set()

        self.session_factory = sessionmaker(bind=engine, class_=TrackedSession)
        with self.session_factory() as db:
            db.add_all([User(id=i, email=f"user{i}@example.test", password_hash="fixture") for i in (1, 2)])
            db.add_all([Subject(id=i, user_id=user, name=f"Fach {i}") for i, user in ((1, 1), (2, 2), (3, 1))])
            db.add_all([Chat(id=i, subject_id=subject, title=f"Chat {i}")
                        for i, subject in ((1, 1), (2, 2), (3, 3), (4, 1))])
            db.add(Document(id=1, subject_id=1, filename="Skript.pdf", file_path="synthetic",
                            file_size=1, processing_status="completed"))
            db.add(DocumentChunk(id=1, document_id=1, page=2, chunk_index=1,
                                 text=EMBEDDING, embedding=[0.1] * 768))
            db.commit()
        self.session_records.clear()

        def db_dependency():
            with self.session_factory() as db:
                yield db

        self.enterContext(patch.dict(app.dependency_overrides, {
            get_db: db_dependency,
            chats.get_chat_session_factory: lambda: self.session_factory,
        }))
        self.enterContext(patch.dict(os.environ, TAVILY_API_KEY="test-key"))
        self.enterContext(patch.object(Vector.comparator_factory, "cosine_distance", return_value=literal(0.1)))

        self.embed = self.enterContext(patch.object(retrieval_service, "create_embedding", return_value=[0.1] * 768))
        self.search = self.enterContext(patch.object(web.TavilyClient, "search", return_value={"results": [
            {"title": "HNSW", "url": "https://example.org/hnsw", "content": WEB_QUOTE},
        ]}))

        original = chats._process_message

        def process(db, *args, **kwargs):
            self.assertEqual(db.thread, get_ident())
            db.worker = True
            return original(db, *args, **kwargs)

        self.enterContext(patch.object(chats, "_process_message", side_effect=process))

    def set_replies(self, *replies):
        return patch.object(answer.client.models, "generate_content", side_effect=[
            item if isinstance(item, Exception) else SimpleNamespace(parsed=item) for item in replies
        ])

    def get_messages(self, client, chat=1):
        response = client.get(f"/api/chats/{chat}", headers=headers())
        self.assertEqual(200, response.status_code)
        return response.json()["messages"]

    def assert_terminal(self, events, kind="result"):
        terminal = [(e, data) for e, data in events if e in {"result", "error"}]
        self.assertEqual([kind], [e for e, _ in terminal])
        self.assertEqual(terminal[0], events[-1])
        return terminal[0][1]


class StreamTests(Fixture):
    def setUp(self):
        super().setUp()
        self.http = self.enterContext(TestClient(app))

    def post(self, content=QUESTION, allow=True, chat=1):
        response = self.http.post(f"/api/chats/{chat}/messages/stream", headers=headers(),
                                  json={"content": content, "allow_web_search": allow})
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual("text/event-stream; charset=utf-8", response.headers["Content-Type"])
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual("no", response.headers["X-Accel-Buffering"])
        self.assertTrue(response.text.endswith("\n\n"))
        return list(frames(response.text.splitlines()))

    def test_jwt_ownership_and_validation_fail_as_http_before_start(self):
        path = "/api/chats/1/messages/stream"
        for auth, body, expected in (
            ({}, {"content": QUESTION}, 401),
            ({"Authorization": "Bearer invalid"}, {"content": QUESTION}, 401),
            (headers(2), {"content": QUESTION}, 404),
            (headers(), {"content": "   "}, 422),
            (headers(), {"content": QUESTION, "allow_web_search": "true"}, 422),
        ):
            with self.subTest(expected=expected):
                response = self.http.post(path, headers=auth, json=body)
                self.assertEqual(expected, response.status_code)
                self.assertTrue(response.headers["Content-Type"].startswith("application/json"))
        self.embed.assert_not_called()
        self.search.assert_not_called()

    def test_streams_pdf_only_with_existing_response_contract(self):
        with self.set_replies(assessment("sufficient"), assessment("sufficient")) as generate:
            events = self.post()
            old = self.http.post("/api/chats/4/messages", headers=headers(), json={
                "content": QUESTION, "allow_web_search": True,
            })
        self.assertEqual(201, old.status_code)
        self.assertEqual(stages(events), [
            ("preparation", "running"), ("preparation", "completed"),
            ("pdf_retrieval", "running"), ("pdf_retrieval", "completed"),
            ("context_evaluation", "running"), ("context_evaluation", "completed"),
            ("source_validation", "running"), ("source_validation", "completed"),
            ("persistence", "running"), ("persistence", "completed"),
        ])
        self.assertEqual({"chunk_count": 1}, events[3][1]["metadata"])
        self.assertEqual("sufficient", events[5][1]["metadata"]["context_status"])
        result = self.assert_terminal(events)
        self.assertEqual(list(result.values()), self.get_messages(self.http))
        for key in result:
            self.assertEqual(result[key]["content"], old.json()[key]["content"])
            self.assertEqual(result[key]["sources"], old.json()[key]["sources"])
        self.assertEqual(2, generate.call_count)
        self.assertEqual(2, self.embed.call_count)
        self.search.assert_not_called()

    def test_mixed_and_web_only_progress_and_call_budget(self):
        for context, expected in (("partial", ["pdf", "web"]), ("insufficient", ["web"])):
            with self.subTest(context=context):
                self.embed.reset_mock()
                self.search.reset_mock()
                with self.set_replies(assessment(context), supplement()) as generate:
                    events = self.post()
                result = self.assert_terminal(events)
                self.assertEqual(expected, [source["type"] for source in result["assistant_message"]["sources"]])
                self.assertEqual(context, events[5][1]["metadata"]["context_status"])
                self.assertEqual(stages(events)[-10:], [
                    ("web_search", "running"), ("web_search", "completed"),
                    ("web_ranking", "running"), ("web_ranking", "completed"),
                    ("answer_generation", "running"), ("answer_generation", "completed"),
                    ("source_validation", "running"), ("source_validation", "completed"),
                    ("persistence", "running"), ("persistence", "completed"),
                ])
                for kind, data in events[:-1]:
                    self.assertEqual("status", kind)
                    for private in (QUESTION, WEB_QUOTE, EMBEDDING, "example.org", "test-key", "HNSW"):
                        self.assertNotIn(private, json.dumps(data))
                self.assertEqual(2, generate.call_count)
                self.embed.assert_called_once()
                self.search.assert_called_once()

    def test_disabled_and_unsuitable_search_are_skipped(self):
        for allow, suitable, question, reason in (
            (False, True, QUESTION, "disabled"),
            (True, False, QUESTION, "unsuitable"),
            (True, True, "Wie funktioniert HNSW? Meine Matrikelnummer ist 99999999.", "unsuitable"),
        ):
            with self.subTest(reason=reason, suitable=suitable):
                with self.set_replies(assessment(suitable=suitable)) as generate:
                    events = self.post(question, allow)
                decisions = [e for _, e in events[:-1] if e.get("stage") == "web_decision"]
                self.assertEqual([reason], [e["metadata"]["reason"] for e in decisions])
                self.assertNotIn(("web_search", "running"), stages(events))
                self.assertNotIn("99999999", json.dumps(events[:-1]))
                self.assert_terminal(events)
                generate.assert_called_once()
        self.search.assert_not_called()

    def test_empty_web_search_preserves_pdf_without_false_ranking_or_generation(self):
        self.search.return_value = {"results": []}
        with self.set_replies(assessment()) as generate:
            events = self.post()
        self.assertIn(("web_search", "warning"), stages(events))
        self.assertFalse(any(stage in {"web_ranking", "answer_generation"} for stage, _ in stages(events)))
        self.assertEqual(["pdf"], [s["type"] for s in self.assert_terminal(events)["assistant_message"]["sources"]])
        generate.assert_called_once()
        self.search.assert_called_once()

    def test_missing_tavily_key_does_not_claim_a_search_was_started(self):
        with patch.dict(os.environ, TAVILY_API_KEY=""), self.set_replies(assessment()):
            events = self.post()
        self.assertIn(("web_decision", "warning"), stages(events))
        self.assertFalse(any(stage == "web_search" for stage, _ in stages(events)))
        self.assert_terminal(events)
        self.search.assert_not_called()

    def test_no_ready_pdf_returns_existing_message_without_provider_calls(self):
        with self.set_replies() as generate:
            events = self.post(chat=3)
        self.assertIn(("pdf_retrieval", "warning"), stages(events))
        self.assertIn("fertig verarbeiteten Unterlagen", self.assert_terminal(events)["assistant_message"]["content"])
        generate.assert_not_called()
        self.embed.assert_not_called()
        self.search.assert_not_called()

    def test_web_validation_and_provider_errors_yield_warning_and_save_pdf(self):
        for failure, expected_stage in (
            ("quote", "source_validation"), ("gemini", "answer_generation"), ("tavily", "web_search"),
        ):
            with self.subTest(failure=failure):
                self.search.side_effect = TimeoutError("secretTavily") if failure == "tavily" else None
                reply = APIError(429, {"message": "secretGemini"}) if failure == "gemini" else supplement("Erfundenes Zitat")
                with self.set_replies(assessment(), reply):
                    events = self.post()
                self.assertIn((expected_stage, "warning"), stages(events))
                self.assertEqual(["pdf"], [s["type"] for s in self.assert_terminal(events)["assistant_message"]["sources"]])
                self.assertNotIn("secret", json.dumps(events))
        self.assertEqual(6, len(self.get_messages(self.http)))

    def test_fatal_error_and_commit_failure_roll_back(self):
        with self.set_replies(APIError(429, {"message": "secretGemini"})) as generate:
            events = self.post()
        self.assertEqual("generation_unavailable", self.assert_terminal(events, "error")["code"])
        self.assertIn(("context_evaluation", "failed"), stages(events))
        self.assertNotIn("secret", json.dumps(events))
        generate.assert_called_once()
        self.search.assert_not_called()
        self.assertEqual([], self.get_messages(self.http))
        with self.set_replies(assessment("sufficient")), patch.object(
            self.session_factory.class_, "commit", side_effect=SQLAlchemyError("secretDb")
        ):
            events = self.post()
        self.assertEqual("storage_error", self.assert_terminal(events, "error")["code"])
        self.assertIn(("persistence", "failed"), stages(events))
        self.assertNotIn(("persistence", "completed"), stages(events))
        self.assertNotIn("secretDb", json.dumps(events))
        self.assertEqual([], self.get_messages(self.http))

    def test_sdk_retry_is_observable_and_has_exactly_two_transport_attempts(self):
        payload = {"candidates": [{"content": {"role": "model", "parts": [
            {"text": json.dumps(assessment("sufficient"))},
        ]}, "finishReason": "STOP"}]}
        reply = _api_client.HttpResponse({}, [json.dumps(payload)])
        with patch.object(_api_client.BaseApiClient, "_request_once", side_effect=[
            APIError(503, {"message": "secretGemini"}), reply,
        ]) as transport:
            events = self.post()
        retries = [e for kind, e in events if kind == "status" and e.get("metadata", {}).get("reason") == "retry"]
        self.assertEqual(["context_evaluation"], [r["stage"] for r in retries])
        self.assertEqual(2, transport.call_count)
        self.embed.assert_called_once()
        self.search.assert_not_called()
        self.assert_terminal(events)
        self.assertEqual(2, len(self.get_messages(self.http)))

    def test_sdk_final_503_does_not_retry_tavily_or_persist_twice(self):
        payload = {"candidates": [{"content": {"role": "model", "parts": [
            {"text": json.dumps(assessment())},
        ]}, "finishReason": "STOP"}]}
        unavailable = APIError(503, {"message": "secretGemini"})
        with patch.object(_api_client.BaseApiClient, "_request_once", side_effect=[
            _api_client.HttpResponse({}, [json.dumps(payload)]), unavailable, unavailable,
        ]) as transport:
            events = self.post()
        self.assertEqual(3, transport.call_count)
        self.assertIn(("answer_generation", "warning"), stages(events))
        self.assertEqual(["pdf"], [s["type"] for s in self.assert_terminal(events)["assistant_message"]["sources"]])
        self.search.assert_called_once()
        self.embed.assert_called_once()
        self.assertEqual(2, len(self.get_messages(self.http)))


class RealHttpTests(Fixture):
    def setUp(self):
        super().setUp()
        listener = self.enterContext(socket.socket())
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        started = Event()

        class Server(uvicorn.Server):
            async def startup(self, sockets=None):
                await super().startup(sockets=sockets)
                started.set()

        self.server = Server(uvicorn.Config(app, lifespan="off", log_level="critical", access_log=False))
        worker = Thread(target=self.server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()

        def shutdown():
            self.server.should_exit = True
            worker.join(timeout=8)
            self.assertFalse(worker.is_alive(), "Uvicorn hat den Testserver nicht beendet.")

        self.addCleanup(shutdown)
        self.assertTrue(started.wait(timeout=5), "Uvicorn konnte nicht gestartet werden.")
        address = f"http://127.0.0.1:{listener.getsockname()[1]}"
        self.http = self.enterContext(httpx.Client(base_url=address, timeout=8, trust_env=False))

    def stream(self, chat=1):
        return self.http.stream("POST", f"/api/chats/{chat}/messages/stream", headers=headers(), json={
            "content": QUESTION, "allow_web_search": True,
        })

    def test_receives_running_event_while_provider_waits_and_result_after_commit(self):
        started = Event()
        release = Event()
        committing = Event()
        allow_commit = Event()
        commit = self.session_factory.class_.commit

        def generate(**kwargs):
            started.set()
            if not release.wait(5):
                raise TimeoutError("Der Client hat den Provider-Aufruf nicht freigegeben.")
            return SimpleNamespace(parsed=assessment("sufficient"))

        def wait_and_commit(db):
            committing.set()
            if not allow_commit.wait(5):
                raise TimeoutError("Der Client hat den Commit nicht freigegeben.")
            commit(db)

        with patch.object(answer.client.models, "generate_content", side_effect=generate), patch.object(
            self.session_factory.class_, "commit", wait_and_commit,
        ):
            with self.stream() as response:
                self.assertEqual(200, response.status_code)
                events = frames(response.iter_lines())
                try:
                    for kind, data in events:
                        if kind == "status" and (data["stage"], data["status"]) == ("context_evaluation", "running"):
                            break
                    else:
                        self.fail("Kein Live-Status empfangen.")
                    self.assertTrue(started.wait(2))
                    self.assertFalse(release.is_set())
                    self.assertEqual([], self.get_messages(self.http))
                finally:
                    release.set()
                try:
                    for kind, data in events:
                        self.assertEqual("status", kind, "Der Stream endete vor dem Commit.")
                        if (data["stage"], data["status"]) == ("persistence", "running"):
                            break
                    else:
                        self.fail("Kein Live-Status zur Speicherung empfangen.")
                    self.assertTrue(committing.wait(2))
                    self.assertEqual([], self.get_messages(self.http))
                finally:
                    allow_commit.set()
                result = self.assert_terminal(list(events))
                self.assertEqual(list(result.values()), self.get_messages(self.http))
        self.assertTrue(self.worker_closed.is_set())
        self.assertTrue(all(created == closed for created, closed, _ in self.session_records))

    def test_disconnect_completes_once_and_releases_worker_session(self):
        started = Event()
        release = Event()
        stream_closed = Event()
        original_stream = chats.stream_events

        def generate(**kwargs):
            started.set()
            if not release.wait(5):
                raise TimeoutError("Testfreigabe fehlte.")
            return SimpleNamespace(parsed=assessment("sufficient"))

        async def watch_stream(work):
            events = original_stream(work)
            try:
                async for event in events:
                    yield event
            finally:
                await events.aclose()
                stream_closed.set()

        self.enterContext(patch.object(answer.client.models, "generate_content", side_effect=generate))
        self.enterContext(patch.object(chats, "stream_events", watch_stream))
        try:
            with self.stream() as response:
                for kind, data in frames(response.iter_lines()):
                    if kind == "status" and data["stage"] == "context_evaluation":
                        break
                self.assertTrue(started.wait(2))
            self.assertTrue(stream_closed.wait(2))
            self.assertFalse(self.worker_closed.is_set())
        finally:
            release.set()
        self.assertTrue(self.worker_closed.wait(5))
        self.assertEqual(["user", "assistant"], [m["role"] for m in self.get_messages(self.http)])
        self.embed.assert_called_once()
        self.search.assert_not_called()
        answer.client.models.generate_content.assert_called_once()
        self.assertEqual(1, sum(worker for _, _, worker in self.session_records))
        self.assertTrue(all(created == closed for created, closed, _ in self.session_records))

    def test_idle_heartbeat_is_an_http_comment(self):
        release = Event()

        def generate(**kwargs):
            if not release.wait(5):
                raise TimeoutError("Der Client hat den Provider-Aufruf nicht freigegeben.")
            return SimpleNamespace(parsed=assessment("sufficient"))

        with patch.object(chat_stream, "HEARTBEAT_SECONDS", 0.05), patch.object(
            answer.client.models, "generate_content", side_effect=generate,
        ):
            with self.stream() as response:
                lines = response.iter_lines()
                try:
                    for line in lines:
                        if line == ": heartbeat":
                            self.assertEqual("", next(lines))
                            break
                    else:
                        self.fail("Kein Heartbeat während der offenen Verbindung empfangen.")
                finally:
                    release.set()
                self.assert_terminal(list(frames(lines)))

    def test_concurrent_requests_have_independent_events_and_sessions(self):
        both_started = Event()
        started = []
        release = Event()

        def generate(**kwargs):
            started.append(get_ident())
            if len(started) == 2:
                both_started.set()
            if not release.wait(5):
                raise TimeoutError("Der zweite Chat hat nicht parallel begonnen.")
            return SimpleNamespace(parsed=assessment("sufficient"))

        with patch.object(answer.client.models, "generate_content", side_effect=generate):
            with self.stream(1) as first, self.stream(4) as second:
                try:
                    self.assertTrue(both_started.wait(3))
                finally:
                    release.set()
                for response, chat in ((first, 1), (second, 4)):
                    result = self.assert_terminal(list(frames(response.iter_lines())))
                    self.assertEqual({chat}, {m["chat_id"] for m in result.values()})
                    self.assertEqual(list(result.values()), self.get_messages(self.http, chat))
        self.assertEqual(2, len(set(started)))
        self.assertEqual(2, self.embed.call_count)
        self.search.assert_not_called()
