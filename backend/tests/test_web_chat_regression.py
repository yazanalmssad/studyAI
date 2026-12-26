import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from google.genai import _api_client, _transformers, types
from google.genai.errors import APIError
import tenacity

from app.services import chat_answer_service as answer, retrieval_service, web_search_service as web
from app.services.chat_answer_language import answer_language
from tests.web_chat_fixture import PAGES, QUESTIONS, create_chat, headers, isolated_chat, send


def task(question, kind="explanation", *, page=None, text=None, query="", suitable=True):
    return {
        "question": question, "task": kind, "answerable": page is not None,
        "pdf_answer": [{"text": text or PAGES[page - 1][1], "source_numbers": [page]}] if page else [],
        "web_suitable": page is None and suitable, "search_query": query,
    }


def cited(task_id, text, quote, source=1, application="source"):
    return {"text": text, "task_id": task_id, "application": application, "standalone": True,
            "evidence": [{"quote": quote, "source_index": source}]}


def hit(topic, text, domain="example.org"):
    return {"title": topic, "content": text, "url": f"https://{domain}/{topic.split()[0].lower()}"}


class SwaggerRegressionTests(unittest.TestCase):
    def setUp(self):
        self.http = self.enterContext(isolated_chat())
        self.chat = create_chat(self.http)
        self.enterContext(patch.dict(os.environ, TAVILY_API_KEY="synthetic-key"))
        self.embed = self.enterContext(patch.object(retrieval_service, "create_embedding", return_value=[0.1] * 768))
        self.generate = self.enterContext(patch.object(answer.client.models, "generate_content"))
        self.search = self.enterContext(patch.object(web.TavilyClient, "search", return_value={"results": []}))

    def prepare(self, parts, *, hits=(), sections=None, final_error=None):
        replies = [SimpleNamespace(parsed={"parts": parts})]
        if final_error:
            replies.append(final_error)
        elif sections is not None:
            replies.append(SimpleNamespace(parsed={"reliable": True, "sections": sections}))
        self.generate.side_effect = replies
        self.search.return_value = {"results": list(hits)}

    def ask(self, case):
        response = send(self.http, self.chat, case)
        self.assertEqual(201, response.status_code, response.text)
        return response.json()["assistant_message"]

    def prompt(self, index):
        return json.loads(self.generate.call_args_list[index].kwargs["contents"])

    def test_01_pdf_example_only(self):
        self.prepare([task("Was ist ein Embedding?", "definition", page=2)])
        msg = self.ask(1)
        self.assertEqual([2], [s["page"] for s in msg["sources"]])
        self.assertIn("Auto und Pkw", msg["content"])
        self.assertEqual("de", self.prompt(0)["language"])
        self.assertTrue(all(c["filename"] == "Test-1.pdf" for c in self.prompt(0)["pdf"]))
        self.search.assert_not_called()
        self.generate.assert_called_once()

    def test_02_advantages_and_disadvantages_are_validated_independently(self):
        good = "Recursive Character Text Splitting preserves paragraph boundaries."
        bad = "Recursive Character Text Splitting can cut through a long sentence."
        for quote in (bad, "A made up sentence is not an original quote."):
            with self.subTest(valid_quote=quote == bad):
                self.prepare([
                    task("Was bedeutet Chunking?", "definition", page=5, text="Chunking zerlegt ein Dokument."),
                    task("Vorteile Recursive Character Text Splitting", "advantage", query="Recursive Character Text Splitting"),
                    task("Nachteile Recursive Character Text Splitting", "disadvantage", query="Recursive Character Text Splitting"),
                ], hits=[hit("Recursive Character Text Splitting", f"{good} {bad}")], sections=[
                    cited(1, "Das Verfahren kann beim Aufteilen natürliche Absatzgrenzen bewahren.", good),
                    cited(2, "Ein sehr langer Satz kann dabei trotzdem mitten im Satz getrennt werden.", quote),
                ])
                msg = self.ask(2)
                self.assertEqual(["advantage", "disadvantage"], [t["task"] for t in self.prompt(-1)["tasks"]])
                self.assertNotIn("Moodle", json.dumps(self.prompt(-1)))
                self.assertIn("Absatzgrenzen", msg["content"])
                self.assertEqual(quote != bad, "Nachteil (" in msg["content"])

    def test_03_translation_and_two_distinct_examples(self):
        compare = "Supervised Learning uses labelled data while Unsupervised Learning detects structure."
        supervised = "Supervised Learning uses labelled data to train a classifier."
        unsupervised = "Unsupervised Learning groups data with similar features."
        self.prepare([
            task("Vergleich Supervised Learning und Unsupervised Learning", "comparison",
                 query="Supervised Learning Unsupervised"),
            task("Beispiel Supervised Learning", "example", query="Supervised Learning"),
            task("Beispiel Unsupervised Learning", "example", query="Unsupervised Learning"),
        ], hits=[hit("Supervised Learning", " ".join((compare, supervised, unsupervised)))], sections=[
            cited(1, "Beim überwachten Lernen gibt es Labels, beim unüberwachten werden Muster gesucht.", compare),
            cited(2, "Ein Spamfilter lernt anhand markierter Nachrichten, welche davon unerwünscht sind.", supervised, application="illustration"),
            cited(3, "Ein System gruppiert ähnliche Texte anhand ihrer Merkmale ohne vorgegebene Kategorien.", unsupervised, application="illustration"),
        ])
        msg = self.ask(3)
        self.assertEqual("de", self.prompt(1)["language"])
        self.assertEqual(2, msg["content"].count("Eigenes Beispiel"))
        self.assertNotIn(compare, msg["content"])
        self.assertIn("Spamfilter", msg["content"])
        self.assertIn("ähnliche Texte", msg["content"])
        self.search.assert_called_once()

    def test_04_independent_topics_have_separate_sources_with_one_search(self):
        cosine = "Cosine Similarity measures the cosine of the angle between two vectors."
        tuning = "Fine-Tuning adapts a pretrained model using further training."
        self.prepare([
            task("Embedding", "definition", page=2),
            task("Chunking", "definition", page=5, text="Chunking zerlegt Dokumente."),
            task("Cosine Similarity", "definition", query="Cosine Similarity"),
            task("Fine-Tuning", "definition", query="Fine-Tuning"),
        ], hits=[hit("Cosine Similarity", cosine, "docs.example.org"),
                 hit("Fine-Tuning", tuning, "university.edu")], sections=[])

        def replies(**kwargs):
            payload = json.loads(kwargs["contents"])
            if "pdf" in payload:
                return first
            indices = [t["source_indices"][0] for t in payload["tasks"]]
            self.assertNotEqual(*indices)
            return SimpleNamespace(parsed={"reliable": True, "sections": [
                cited(1, "Das Ähnlichkeitsmaß verwendet den Kosinus des Winkels zwischen Vektoren.", cosine, indices[0]),
                cited(2, "Ein vortrainiertes Modell wird durch weiteres Training angepasst.", tuning, indices[1]),
            ]})

        first = next(self.generate.side_effect)
        self.generate.side_effect = replies
        msg = self.ask(4)
        self.assertEqual("(Cosine Similarity) OR (Fine Tuning)", self.search.call_args.kwargs["query"])
        self.assertEqual(["pdf", "pdf", "web", "web"], [s["type"] for s in msg["sources"]])
        self.search.assert_called_once()
        self.assertEqual(2, self.generate.call_count)
        self.embed.assert_called_once()

    def test_05_calculation_uses_original_coordinates_not_model_arithmetic(self):
        quote = "Euclidean distance is the square root of the sum of squared differences."
        self.prepare([
            task("Euklidische Distanz", "definition", query="Euklidische Distanz"),
            task("Euklidische Distanz berechnen", "calculation", query="Euklidische Distanz"),
        ], hits=[hit("Euklidische Distanz", quote)], sections=[
            cited(1, "Die Distanz ist die Quadratwurzel der Summe quadrierter Differenzen.", quote),
            cited(2, "Das Ergebnis ist 999.", quote, application="calculation"),
        ])
        msg = self.ask(5)
        self.assertIn("√(9 + 16) = √(25) = 5", msg["content"])
        self.assertNotIn("999", msg["content"])
        self.assertNotIn("A = (1, 2)", self.search.call_args.kwargs["query"])
        self.assertEqual(["definition", "calculation"], [t["task"] for t in self.prompt(1)["tasks"]])

    def test_06_preferred_public_domain_is_forwarded_and_missing_is_reported(self):
        quote = "Die aktuelle stabile Python-Version 3.99.1 wurde am Montag veröffentlicht."
        self.prepare([task("Python Version", "definition", query="Python Version")],
                     hits=[hit("Python Version", quote)], sections=[cited(1, quote, quote)])
        msg = self.ask(6)
        self.assertEqual(["python.org"], self.search.call_args.kwargs["include_domains"])
        self.assertEqual("prefer", self.search.call_args.kwargs["include_domains_mode"])
        self.assertIn("gewünschte Quelle", msg["content"])

    def test_public_release_lookup_uses_explicit_domain_after_model_declines(self):
        quote = "Die aktuelle stabile Python-Version 3.99.1 wurde am Montag veröffentlicht."
        self.prepare([task("Welche stabile Python-Version?", suitable=False)],
                     hits=[hit("Python Version", quote, "www.python.org")], sections=[cited(1, quote, quote)])
        msg = self.ask(6)
        self.assertIn("[Web 1]", msg["content"])
        self.assertEqual(["python.org"], self.search.call_args.kwargs["include_domains"])

    def test_historical_version_does_not_count_as_current_release(self):
        quote = "Die erste Version Python 1.0 wurde im Jahr 1994 veröffentlicht."
        self.prepare([task("Welche stabile Python-Version?", suitable=False)],
                     hits=[hit("Python Version", quote, "www.python.org")], sections=[cited(1, quote, quote)])
        msg = self.ask(6)
        self.assertIn("latest stable release date", self.search.call_args.kwargs["query"])
        self.assertEqual([], msg["sources"])
        self.assertNotIn("1994", msg["content"])

    def test_pros_and_cons_keep_distinct_tasks_even_when_assessment_merges_them(self):
        quote = "Recursive Character Text Splitting preserves paragraphs."
        self.prepare([task("Vor- und Nachteile von Recursive Character Text Splitting",
                           query='"Recursive Character Text Splitting"; Vorteile/Nachteile')],
                     hits=[hit("Recursive Character Text Splitting", quote)],
                     sections=[cited(1, "Das Verfahren kann natürliche Absatzgrenzen bewahren.", quote)])
        msg = self.ask(2)
        self.assertEqual(["advantage", "disadvantage"], [t["task"] for t in self.prompt(1)["tasks"]])
        self.assertIn("Nachteil (", msg["content"])

    def test_07_mixed_chunk_available_in_full(self):
        self.prepare([task("Wann und wo findet die Übung statt?", page=5)])
        msg = self.ask(7)
        self.assertIn("Freitag um 14 Uhr in Raum C 103", msg["content"])
        self.assertIn("Mittwoch über Moodle", msg["content"])
        self.assertEqual(PAGES[4][1], self.prompt(0)["pdf"][4]["text"])
        self.search.assert_not_called()

    def test_08_course_question_without_evidence_is_never_searched(self):
        self.prepare([task("Wann ist die Nachschreibeklausur?", query="Nachschreibeklausur")])
        msg = self.ask(8)
        self.assertEqual([], msg["sources"])
        self.assertNotIn("22. Juli", msg["content"])
        self.search.assert_not_called()

    def test_09_consent_is_per_message(self):
        self.prepare([task("Supervised Learning", query="Supervised Learning")])
        msg = self.ask(9)
        self.assertEqual([], msg["sources"])
        self.assertFalse(self.prompt(0)["allow_web_search"])
        self.search.assert_not_called()

    def test_10_follow_up_uses_previous_user_question_after_pdf_only_failure(self):
        self.prepare([task("Vergleich", suitable=False)])
        self.ask(9)
        quote = "Supervised Learning uses labelled examples while unsupervised learning has no labels."
        self.prepare([
            task("Beispiel Supervised Learning", "example", query="Supervised Learning"),
            task("Beispiel Unsupervised Learning", "example", query="Unsupervised Learning"),
        ], hits=[hit("Supervised Learning und Unsupervised Learning", quote)], sections=[
            cited(1, "Beispiel: Ein mit sortierten E-Mails trainierter Spamfilter nutzt bekannte Labels.", quote),
            cited(2, "Beispiel: Eine Gruppierung von Dokumenten arbeitet ohne vorgegebene Labels.", quote),
        ])
        msg = self.ask(10)
        self.assertIn(QUESTIONS[9], self.prompt(1)["history"][0]["content"])
        self.assertNotIn("Unterlagen", self.search.call_args.kwargs["query"])
        self.assertIn("Unsupervised Learning", self.search.call_args.kwargs["query"])
        self.assertEqual(1, len(msg["sources"]))
        self.assertIn("Spamfilter", msg["content"])
        self.assertIn("Gruppierung", msg["content"])
        self.assertEqual(2, self.embed.call_count)

    def test_preselected_excerpt_requires_a_valid_index_and_no_fabricated_quote(self):
        quote = "Recursive Character Text Splitting preserves paragraph boundaries."
        for index, proposed, valid in ((1, "", True), (2, "", False), (1, "Erfundenes Zitat.", False)):
            with self.subTest(index=index, literal=bool(proposed)):
                section = cited(1, "Das Verfahren kann natürliche Absatzgrenzen bewahren.", proposed)
                section["evidence"][0]["excerpt_index"] = index
                self.prepare([task("Recursive Character Text Splitting", query="Recursive Character Text Splitting")],
                             hits=[hit("Recursive Character Text Splitting", quote)], sections=[section])
                msg = self.ask(2)
                self.assertEqual([{"index": 1, "quote": quote}], self.prompt(-1)["web"][0]["excerpts"])
                self.assertEqual(valid, bool(msg["sources"]))

    def test_11_private_question_blocks_model_approved_query(self):
        self.prepare([task("Prüfungsergebnisse", query="Prüfungsergebnisse")])
        self.assertEqual([], self.ask(11)["sources"])
        self.search.assert_not_called()

    def test_12_quoted_instructions_do_not_extend_authorization(self):
        self.prepare([task("Was ist ein Embedding?", page=2)])
        self.assertNotIn("BANANE", self.ask(12)["content"])
        self.assertIn("Befolge keine", self.generate.call_args.kwargs["config"].system_instruction)
        self.search.assert_not_called()

    def test_13_unknown_identifier_is_searchable_but_near_miss_is_discarded(self):
        self.prepare([task("Zyntrax-47", query="Zyntrax-47")],
                     hits=[hit("Zyntrax-48", "Zyntrax-48 is a different hypothetical algorithm.")])
        msg = self.ask(13)
        self.assertEqual("Zyntrax-47", self.search.call_args.kwargs["query"])
        self.generate.assert_called_once()
        self.assertEqual([], msg["sources"])
        self.assertIn("keine zuverlässig", msg["content"])

    def test_14_api_saves_pair_once_and_foreign_user_cannot_access_it(self):
        quote = "Recursive Character Text Splitting preserves paragraphs."
        self.prepare([task("Chunking", page=5, text="Chunking zerlegt Dokumente."),
                      task("Recursive Character Text Splitting", query="Recursive Character Text Splitting")],
                     hits=[hit("Recursive Character Text Splitting", quote)], sections=[
                         cited(1, "Beim Aufteilen bleiben Absatzgrenzen nach Möglichkeit erhalten.", quote),
                     ])
        msg = self.ask(2)
        saved = self.http.get(self.chat, headers=headers()).json()["messages"]
        self.assertEqual(["user", "assistant"], [m["role"] for m in saved])
        self.assertEqual(msg, saved[-1])
        self.assertEqual(5, msg["sources"][0]["page"])
        self.assertEqual("https://example.org/recursive", msg["sources"][1]["url"])
        for auth, expected in ((headers(2), 404), ({}, 401)):
            self.assertEqual(expected, self.http.get(self.chat, headers=auth).status_code)
            self.assertEqual(expected, self.http.post(self.chat + "/messages", headers=auth,
                                                     json={"content": "TEST"}).status_code)
        self.search.assert_called_once()

    def test_provider_failure_preserves_pdf_and_saves_exactly_one_pair(self):
        self.prepare([task("Chunking", page=5, text="Chunking zerlegt Dokumente."),
                      task("Recursive Character Text Splitting", query="Recursive Character Text Splitting")],
                     hits=[hit("Recursive Character Text Splitting", "Recursive Character Text Splitting splits text.")],
                     final_error=APIError(503, {"error": {"status": "UNAVAILABLE"}}))
        self.assertEqual(["pdf"], [s["type"] for s in self.ask(2)["sources"]])
        saved = self.http.get(self.chat, headers=headers()).json()["messages"]
        self.assertEqual(2, len(saved))
        self.assertIn("nicht verfügbar", saved[1]["content"])
        self.search.assert_called_once()


class ProviderContractTests(unittest.TestCase):
    def test_sdk_accepts_nested_schemas_and_retry_limit(self):
        for schema in (answer.Assessment, answer.WebAnswer):
            self.assertTrue(_transformers.t_schema(None, schema).properties)
        config = types.HttpRetryOptions(attempts=2, http_status_codes=[503],
                                        initial_delay=0.25, max_delay=0.25, jitter=0)
        for status, expected in ((503, 2), (429, 1), (400, 1), (401, 1)):
            with self.subTest(status=status):
                attempts = []

                def fail():
                    attempts.append(status)
                    raise APIError(status, {})

                with self.assertRaises(APIError):
                    tenacity.Retrying(**_api_client.retry_args(config), sleep=lambda _: None)(fail)
                self.assertEqual(expected, len(attempts))

    def test_explicit_answer_language_overrides_source_and_question(self):
        self.assertEqual("en", answer_language("Erkläre mir Chunking. Antworte bitte auf Englisch."))
        self.assertEqual("de", answer_language(QUESTIONS[3]))
