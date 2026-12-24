import json
import os
import unittest
from unittest.mock import patch

from tavily.errors import InvalidAPIKeyError, UsageLimitExceededError

from app.services import web_search_service as web
from app.services import web_ranking_service as ranking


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
            hit(f"https://example.org/{i}", content=f"HNSW nutzt Graphen {i} " + "x" * 3000)
            for i in range(10)
        ]}
        hits = web.search_web("HNSW")
        self.post.assert_called_once()
        request = self.post.call_args.kwargs
        self.assertEqual(8, request["timeout"])
        self.assertEqual({
            "query": "HNSW", "search_depth": "basic", "include_answer": False,
            "include_raw_content": False, "max_results": 10, "auto_parameters": False,
        }, json.loads(request["data"]))
        self.assertEqual(5, len(hits))
        self.assertEqual(web.MAX_CONTENT, len(hits[0].content))

    def test_invalid_urls_duplicates_and_untrustworthy_order(self):
        self.post.return_value.json.return_value = {"results": [
            hit("javascript:alert(1)"), hit("https://"),
            hit("https://example.org:bad"), hit("https://user:pass@example.org"),
            hit("https://not a host"),
            hit("https://example.org", title=" "), hit("https://example.org", content=None),
            hit("https://Example.org/#one", content="Python unterstützt mehrere Paradigmen"),
            hit("https://example.org/#two", content="Python kennt verschiedene Typen"),
            hit("http://docs.python.org/3/", content="Python is a programming language", score=0.8),
        ]}
        hits = web.search_web("Python")
        self.assertEqual(["http://docs.python.org/3/", "https://example.org/"], [h.url for h in hits])
        self.assertEqual(0.8, hits[0].score)
        self.assertIsNone(hits[1].score)

    def test_invalid_provider_items_are_ignored(self):
        self.post.return_value.json.return_value = {"results": [
            None, {}, hit("ftp://example.org"), hit("no url"), hit("https://-bad.org"),
        ]}
        self.assertEqual([], web.search_web("Python"))

    def test_scientific_publication_beats_advertising_and_unrelated_university(self):
        self.post.return_value.json.return_value = {"results": [
            hit("https://example.org/seo", score=1, title="PageRank SEO-Agentur",
                content="PageRank und die besten Angebote für deine Website. Jetzt kaufen!"),
            hit("https://library.stanford.edu/", score=1,
                content="The library is open daily for students."),
            hit("https://unknown.example/notes",
                content="PageRank ist ein Verfahren zur Gewichtung verlinkter Dokumente."),
            hit("https://research.google/pubs/rank", score=0.65,
                content="We propose a model for PageRank based on the structure of links."),
        ]}
        results = web.search_web("PageRank Algorithmus Grundlagen")
        self.assertEqual(["https://research.google/pubs/rank", "https://unknown.example/notes",
                          "https://example.org/seo"], [r.url for r in results])
        self.assertIsNone(results[1].score)
        self.post.assert_called_once()

    def test_host_boundaries_and_negative_signals_on_known_domain(self):
        for host, expected in (
            ("arxiv.org", "research"), ("export.arxiv.org", "research"),
            ("notarxiv.org", "unknown"), ("arxiv.org.fake.net", "unknown"),
            ("cs.uni-bonn.de", "research"), ("uni-bonn.de.example.net", "unknown"),
            ("cs.ox.ac.uk", "research"), ("example.edu.fake.com", "unknown"),
            ("docs.python.org", "official"), ("docs.python.org.other.org", "unknown"),
            ("docs.unverified.net", "unknown"), ("en.wikipedia.org", "reference"),
        ):
            with self.subTest(host=host):
                self.assertEqual(expected, ranking._provenance(host, "paper")[0])
        self.assertEqual("marketing", ranking._provenance("microsoft.com", "book a demo")[0])
        self.assertEqual("paper", ranking._provenance("dl.acm.org", "we present a method")[0])
        self.assertEqual("paper", ranking._provenance(
            "unknown.example", "technical report from the university of example. we propose a method"
        )[0])
        self.assertEqual("marketing", ranking._provenance("seo.example", "the algorithm")[0])
        self.assertEqual("official", ranking._provenance("docs.aws.amazon.com", "reference")[0])

    def test_diagnostics_separate_missing_and_irrelevant_academic_candidates(self):
        technical = hit("https://notes.example/graph", content="PageRank ist ein Linkverfahren.")
        for extra, academic in (([], 0), (
            [hit("https://cs.example.edu/secret", content="Library hours and campus maps")], 1
        )):
            self.post.return_value.json.return_value = {"results": [technical, *extra]}
            with self.assertLogs(web.logger, "DEBUG") as logs:
                results = web.search_web("PageRank")
            trace = "\n".join(logs.output)
            self.assertIn(f"provenance=candidates total={1+academic} academic={academic}", trace)
            self.assertIn("provenance=selected total=1 academic=0", trace)
            self.assertEqual([technical["url"]], [r.url for r in results])
            self.assertNotIn("secret", trace)

    def test_spaced_compound_in_research_title_is_considered(self):
        self.post.return_value.json.return_value = {"results": [
            hit("https://cs.example.edu/papers", title="Page Rank",
                content="This paper describes a method for ranking linked documents.")
        ]}
        self.assertEqual(1, len(web.search_web("PageRank")))

    def test_language_selection_and_foreign_fallback(self):
        japanese = hit("https://jp.example/info", score=0.99,
                       content="HNSWアルゴリズムは多層グラフを使用します。")
        chinese = hit("https://cn.example/info", content="HNSW算法使用分层图搜索最近邻居。")
        english = hit("https://en.example/info", content="HNSW is a graph for the search.")
        german = hit("https://de.example/info", content="HNSW ist ein Graph für die Suche.")
        for item, language in ((german, "de"), (english, "en"), (chinese, "zh"), (japanese, "ja")):
            self.assertEqual(language, ranking.detect_language(item["content"]))
        self.post.return_value.json.return_value = {"results": [japanese, english, chinese, german]}
        self.assertEqual([german["url"], english["url"]], [r.url for r in web.search_web("HNSW")])
        self.assertEqual(english["url"], web.search_web("HNSW", preferred_language="en")[0].url)
        self.assertEqual(japanese["url"], web.search_web("HNSW", preferred_language="ja")[0].url)
        self.post.return_value.json.return_value = {"results": [chinese]}
        self.assertEqual(chinese["url"], web.search_web("HNSW")[0].url)

    def test_short_boilerplate_and_marketing_without_subject_matter_are_skipped(self):
        self.post.return_value.json.return_value = {"results": [
            hit("https://uni-example.de/article", title="PageRank", content="Accept all cookies"),
            hit("https://marketing.example/ad", title="PageRank", content="Book a demo today"),
            hit("https://arxiv.org/abs/test", title="PageRank", content="Loading..."),
        ]}
        self.assertEqual([], web.search_web("PageRank"))

    def test_question_language_and_mixed_snippets(self):
        self.assertEqual("fr", ranking.detect_language("Comment fonctionne le PageRank ?"))
        self.assertEqual("en", ranking.detect_language("How does HNSW work?"))
        self.assertEqual("de", ranking.detect_language("Was ist ein HNSW-Index?"))
        self.assertEqual("und", ranking.detect_language("HNSW"))
        self.assertEqual("de", ranking.detect_language(
            "Der Index verwendet einen Graphen für die Suche nach Texten wie 你好啊."
        ))

    def test_content_and_url_deduplication_keep_higher_quality_source_and_safe_logs(self):
        original = "HNSW uses a graph with multiple layers to find nearby vectors in a collection."
        self.post.return_value.json.return_value = {"results": [
            hit("https://private-name.example/copy?secret=hidden", content=original + " Details."),
            hit("https://arxiv.org/abs/study?utm_source=tracking#first", content=original),
            hit("https://arxiv.org/abs/study", content="HNSW is a layered algorithm.", score=0.1),
            hit("https://independent.example/method", content="HNSW finds neighbors in sparse graphs."),
        ]}
        with self.assertLogs(web.logger, "DEBUG") as logs:
            results = web.search_web("HNSW")
        self.assertEqual(2, len(results))
        self.assertEqual(original, results[0].content)
        trace = "\n".join(logs.output)
        self.assertIn("duplicates=2 selected=2", trace)
        self.assertIn("domain=arxiv.org", trace)
        for private in ("HNSW", "private-name", "tracking", "hidden", "/abs/", original):
            self.assertNotIn(private, trace)

    def test_comparable_results_favor_independent_origins(self):
        self.post.return_value.json.return_value = {"results": [
            hit("https://a.example.org/1", score=0.91, content="HNSW index graph"),
            hit("https://b.example.org/2", score=0.90, content="HNSW neighbor search"),
            hit("https://independent.example/3", score=0.85, content="HNSW layer count"),
        ]}
        self.assertEqual(["https://a.example.org/1", "https://independent.example/3",
                          "https://b.example.org/2"], [s.url for s in web.search_web("HNSW")])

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

    def test_query_is_built_from_original_words_not_the_model_or_context(self):
        history = [{"role": "user", "content": "Erkläre Aurora."},
                   {"role": "assistant", "content": "Interner Begriff Merkur"}]
        for question, proposal, expected in (
            ("Wie funktioniert PageRank?", "page rank algorithm", "PageRank"),
            ("Erkläre Machine-Learning.", "machinelearning overview", "Machine Learning"),
            ("Erkläre das ABC‑Verfahren.", "abc", "ABC"),
            ("Was ist RAG?", "Retrieval Augmented Generation", "RAG"),
            ("Was ist ein Transformer?", "transformer Aurora Merkur", "Transformer"),
            ("Was ist ein Transformer?", "Aurora", None),
            ("Was ist ein Transformer?", "Trans", None),
            ("Was ist ein Transformer?", "Merkur", None),
            ("Welche Vorteile hat das?", "Aurora advantages", "Aurora Vorteile"),
        ):
            with self.subTest(proposal=proposal):
                self.assertEqual(expected, web.build_search_query(proposal, question, history))
        history[0]["content"] = "Meine private Notiz zu Aurora"
        self.assertIsNone(web.build_search_query("Aurora Vorteile", "Welche Vorteile hat das?", history))
