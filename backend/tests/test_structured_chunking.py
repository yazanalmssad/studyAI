import unittest

from app.services.chunking_service import chunk_pages


class StructuredChunkingTests(unittest.TestCase):
    def test_headings_stay_with_definitions_and_explanations(self):
        intro = "Einleitung zur Vorlesung.\n\n"
        definition = "2.1 Definition\n\nEin Vektor hat Komponenten.\n\nEr besitzt eine Länge.\n"
        example = "Beispiel:\n• v = (1, 2)\n• Länge: √5"
        chunks = chunk_pages([{"page": 8, "text": intro + definition + example}])

        self.assertEqual([intro, definition, example], [c["text"] for c in chunks])
        self.assertEqual([8, 8, 8], [c["page"] for c in chunks])
        self.assertEqual([0, 1, 2], [c["chunk_index"] for c in chunks])

    def test_long_text_prefers_sentences_then_words_and_limits_unbroken_tokens(self):
        for text, first in (
            ("Ein Satz. " + "Wort " * 400, "Ein Satz. "),
            ("Wort " * 600, "Wort " * 300),
            ("A" * 3200, "A" * 1500),
        ):
            with self.subTest(first=first[:10]):
                chunks = chunk_pages([{"page": 2, "text": text}])
                self.assertEqual(first, chunks[0]["text"])
                self.assertEqual(text, "".join(c["text"] for c in chunks))
                self.assertTrue(all(0 < len(c["text"]) <= 1500 for c in chunks))

    def test_paragraph_boundaries_whitespace_and_page_order(self):
        first = "Begriff und Bedeutung.\r\n \r\n"
        second = "Eine Erklärung mit   Leerzeichen."
        pages = [
            {"page": 1, "text": first + second},
            {"page": 2, "text": " \n "},
            {"page": 3, "text": "Fazit."},
        ]
        chunks = chunk_pages(pages, max_chars=40)

        self.assertEqual([first, second, "Fazit."], [c["text"] for c in chunks])
        self.assertEqual([1, 1, 3], [c["page"] for c in chunks])
        self.assertEqual([0, 1, 2], [c["chunk_index"] for c in chunks])

    def test_paragraph_separator_at_limit_is_not_lost(self):
        text = "a" * 1500 + "\n\n" + "Nächster Absatz."
        chunks = chunk_pages([{"page": 1, "text": text}])
        self.assertEqual(text, "".join(c["text"] for c in chunks))
        self.assertTrue(all(c["text"].strip() for c in chunks))
