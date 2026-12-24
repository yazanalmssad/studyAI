import json
import os
import unittest
from unittest.mock import patch

from tavily.errors import InvalidAPIKeyError, UsageLimitExceededError

from app.services import web_search_service as web


def hit(url, **extra):
    return {"title": "Quelle", "url": url, "content": "Webtext", **extra}


class WebSearchTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, TAVILY_API_KEY="test"))
        # Den echten SDK-Request bis zur Transportgrenze prüfen, ohne Netzwerk.
        self.post = self.enterContext(patch("requests.Session.post"))
        self.post.return_value.status_code = 200

    def test_one_basic_search_without_raw_pages_or_tavily_answer(self):
        self.post.return_value.json.return_value = {"results": [
            hit(f"https://example.org/{i}", content="x" * 3000) for i in range(10)
        ]}
        hits = web.search_web("HNSW")
        self.post.assert_called_once()
        request = self.post.call_args.kwargs
        self.assertEqual(8, request["timeout"])
        self.assertEqual({
            "query": "HNSW", "search_depth": "basic", "include_answer": False,
            "include_raw_content": False, "max_results": 5, "auto_parameters": False,
        }, json.loads(request["data"]))
        self.assertEqual(5, len(hits))
        self.assertEqual(web.MAX_CONTENT, len(hits[0].content))

    def test_invalid_urls_duplicates_and_untrustworthy_order(self):
        self.post.return_value.json.return_value = {"results": [
            None, {}, hit("javascript:alert(1)"), hit("https://"),
            hit("https://example.org:bad"), hit("https://user:pass@example.org"),
            hit("ftp://example.org"), hit("https://not a host"), hit("no url"),
            hit("https://example.org", title=" "), hit("https://example.org", content=None),
            hit("https://Example.org/#one"), hit("https://example.org/#two"),
            hit("http://docs.python.org/3/", score=0.8),
        ]}
        hits = web.search_web("Python")
        self.assertEqual(["http://docs.python.org/3/", "https://example.org/"], [h.url for h in hits])
        self.assertEqual(0.8, hits[0].score)
        self.assertIsNone(hits[1].score)

    def test_missing_key_does_not_use_keyless_search(self):
        del os.environ["TAVILY_API_KEY"]
        with self.assertRaises(web.SearchUnavailable):
            web.search_web("HNSW")
        self.post.assert_not_called()

    def test_sdk_errors_never_expose_provider_details_or_retry(self):
        for error in (InvalidAPIKeyError("intern"), UsageLimitExceededError("intern"),
                      TimeoutError("intern"), OSError("intern")):
            with self.subTest(error=type(error)):
                self.post.reset_mock()
                self.post.side_effect = error
                with self.assertRaises(web.SearchUnavailable) as raised:
                    web.search_web("HNSW")
                self.assertNotIn("intern", str(raised.exception))
                self.post.assert_called_once()

    def test_only_short_topic_from_user_messages_is_allowed(self):
        history = [{"role": "user", "content": "Was bedeutet RAG?"},
                   {"role": "assistant", "content": "Interner Begriff Aurora"}]
        for query in ("", "Vorteile", "Aurora", "JWT", "RAG 123", "RAG\nRAG",
                      "RAG https://example.org", "RAG Maximilian Muster", "RAG " * 40):
            with self.subTest(query=query):
                self.assertFalse(web.safe_query(query, "Welche Vorteile hat das?", history))
        self.assertTrue(web.safe_query("RAG Vorteile", "Welche Vorteile hat das?", history))
        self.assertTrue(web.safe_query("Internetprotokoll", "Was ist ein Internetprotokoll?", []))

    def test_explicit_restrictions_and_credential_patterns_block_even_matching_terms(self):
        for question in (
            "HNSW erklären, Websuche bitte nicht verwenden.",
            "Explain HNSW without the internet.",
            "Erkläre HNSW und TAVILY_API_KEY.",
            "HNSW tvly-example", "HNSW sk-example",
        ):
            with self.subTest(question=question):
                self.assertFalse(web.safe_query("HNSW", question, []))

    def test_compound_matching_preserves_word_boundaries_and_privacy(self):
        question = "Was ist das Transformer-Modell?"
        history = [{"role": "user", "content": question}]
        for query in ("Transformer-Modell", "Transformer", "Transformer Modell"):
            self.assertTrue(web.safe_query(query, question, []))
            self.assertTrue(web.safe_query(query, "Welche Vorteile hat es?", history))
        for query in ("Trans", "Modell Fremdwort", "Transformer geheim", "Transformer@Modell"):
            self.assertFalse(web.safe_query(query, question, []))
        sensitive = "Mein persönliches Transformer-Modell"
        self.assertFalse(web.safe_query("Transformer", sensitive, []))
        self.assertFalse(web.safe_query("Transformer", "Was ist das?",
                                        [{"role": "user", "content": sensitive}]))
