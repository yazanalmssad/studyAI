"""Sprachvorgaben für den PDF- und Webteil einer Chatantwort."""

import re

from app.services.web_ranking_service import detect_language


_LANGUAGES = {
    "deutsch": "de", "german": "de", "englisch": "en", "english": "en",
    "französisch": "fr", "french": "fr", "spanisch": "es", "spanish": "es",
    "italienisch": "it", "italian": "it", "portugiesisch": "pt", "portuguese": "pt",
}
_REQUEST = re.compile(
    r"\b(?:antworte|antwort(?:e|en)?|answer|respond|reply|erkläre)\b[^.!?]{0,80}"
    r"\b(?:auf|in)\s+(" + "|".join(_LANGUAGES) + r")\b", re.I
)


def answer_language(question: str) -> str:
    explicit = _REQUEST.findall(question)
    if explicit:
        return _LANGUAGES[explicit[-1].casefold()]
    detected = detect_language(question)
    return "de" if detected == "und" else detected


def wrong_language(text: str, language: str) -> bool:
    # Kurze Definitionen und Fachausdrücke tragen zu wenig Sprachmerkmale
    # für eine verlässliche Ablehnung. Geprüft wird nur der sichtbare Text.
    if len(text.split()) < 10:
        return False
    detected = detect_language(text)
    return detected not in {language, "und"}
