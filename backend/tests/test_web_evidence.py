"""Deterministische Belegprüfungen. Kein Test misst die Antwortqualität eines Live-Modells."""

import unittest

from app.services.web_evidence_service import numbers_supported, quote_matches


class EvidenceTests(unittest.TestCase):
    def test_literal_quote_normalizes_spacing_and_typographic_variants(self):
        source = "Das Cafe\u0301 nutzt „hohe\u00a0Dichte“\nund x − y."
        self.assertTrue(quote_matches('Café nutzt "hohe Dichte" und x - y', source))
        self.assertFalse(quote_matches("Café nutzt Dichte", source))
        self.assertFalse(quote_matches("hohe Qualität", source))
        self.assertFalse(quote_matches("der Wert 8", "der Wert 85"))
        self.assertFalse(quote_matches("der Wert 0", "der Wert 0,85"))
        self.assertFalse(quote_matches(" ", source))
        self.assertFalse(quote_matches("sehr lang " * 25, "sehr lang " * 25))

    def test_numeric_formats_units_and_reference_numbers(self):
        for text, quote in (
            ("Der Anteil ist 85 %.", "Der Anteil ist 0.85 [2]."),
            ("Die Wahrscheinlichkeit ist 0,15.", "Die Wahrscheinlichkeit ist 15 Prozent."),
            ("Die Laufzeit ist 1,5 s.", "Die Laufzeit ist 1500 ms."),
            ("Das Gewicht ist 250 mg.", "Das Gewicht ist 0,25 g."),
            ("Die Gegenwahrscheinlichkeit 1 - p beträgt 15 %.", "p beträgt 0.85."),
        ):
            with self.subTest(text=text):
                self.assertTrue(numbers_supported(text, quote))
        for text, quote in (
            ("Der Anteil ist 95 %.", "Der Anteil ist 85 %."),
            ("Der Anteil ist 85 %.", "Der Wert ist 85."),
            ("Die Laufzeit ist 1500 s.", "Die Laufzeit ist 1500 ms."),
            ("Der Wert ist 23.", "Text mit Referenz [23]"),
            ("Die Temperatur ist 25 °C.", "Die Temperatur ist 25 K."),
            ("Die Gegenwahrscheinlichkeit 1 - p beträgt 45 %.", "p beträgt 0.85."),
        ):
            with self.subTest(text=text):
                self.assertFalse(numbers_supported(text, quote))

    def test_clear_swap_of_two_labelled_values(self):
        quote = "Die Annahme hat 80 % Wahrscheinlichkeit. Die Ablehnung hat 20 % Wahrscheinlichkeit."
        self.assertFalse(numbers_supported("Annahme 20 %. Ablehnung 80 %.", quote))
        self.assertTrue(numbers_supported("Ablehnung 0,2. Annahme 0,8.", quote))

    def test_explicit_assignments_preserve_complements_and_reject_conflicts(self):
        quote = "p = 0,8 und 1 − p = 0,2"
        self.assertTrue(numbers_supported("p = 80 % und 1-p = 20 %", quote))
        self.assertFalse(numbers_supported("p = 20 % und 1-p = 80 %", quote))
        self.assertFalse(numbers_supported("p = 80 %", "p = 0,2; p = 0,8"))
