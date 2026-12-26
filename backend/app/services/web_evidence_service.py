"""Lokale Plausibilitätsprüfungen für den Chat. Sie ersetzen keine Bedeutungsprüfung."""

import logging
import re
import textwrap
import unicodedata
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


logger = logging.getLogger("uvicorn.error.studyai.web")
TaskKind = Literal[
    "definition", "explanation", "comparison", "advantage", "disadvantage",
    "example", "reason", "calculation",
    "current_release", "release_date",
]


class Evidence(BaseModel):
    model_config = ConfigDict(strict=True)

    source_index: int
    quote: str = Field(description="Wörtliche, zusammenhängende Stelle aus text, maximal 240 Zeichen.")
    excerpt_index: int | None = Field(
        default=None, description="Index eines vorgegebenen Originalausschnitts; quote ist dann leer."
    )


class WebSection(BaseModel):
    model_config = ConfigDict(strict=True)

    evidence: list[Evidence] = Field(min_length=1, max_length=3)
    text: str
    standalone: bool = Field(
        description="Bleibt die Aussage ohne andere Abschnitte vollständig und widerspruchsfrei?"
    )
    task_id: int = Field(default=1, description="ID genau einer angeforderten Teilaufgabe.")
    application: Literal["source", "illustration", "calculation"] = Field(
        default="source", description="Quellenaussage, eigene Veranschaulichung oder Rechnung."
    )


class WebAnswer(BaseModel):
    model_config = ConfigDict(strict=True)

    reliable: bool
    sections: list[WebSection] = Field(max_length=5)

    @field_validator("sections", mode="before")
    @classmethod
    def validate_separately(cls, items):
        # Auch eine einzelne fehlerhafte Belegstruktur darf eigenständige
        # Nachbarabschnitte nicht unbrauchbar machen.
        if not isinstance(items, list) or len(items) > 5:
            return items
        valid = []
        for number, item in enumerate(items, 1):
            try:
                valid.append(WebSection.model_validate(item))
            except ValidationError as error:
                issue = error.errors(include_input=False, include_context=False)[0]
                reason = {
                    "missing": "missing_reference", "too_short": "empty_evidence",
                    "int_type": "invalid_index_type",
                }.get(issue["type"], "invalid_section")
                logger.debug("chat_web sources=Web validation=failed reason=%s section=%d", reason, number)
        if len(valid) < len(items):
            return [s for s in valid if s.standalone]
        return valid


_TRANSLATION = str.maketrans({
    "“": '"', "”": '"', "„": '"', "’": "'", "‘": "'", "‐": "-", "‑": "-",
    "−": "-", "\u00ad": None, "\u200b": None, "«": '"', "»": '"',
})


def normalize(text: str) -> str:
    # NFC bewahrt z. B. Exponenten und die Großschreibung von Einheiten.
    return " ".join(unicodedata.normalize("NFC", text).translate(_TRANSLATION).split())


def quote_matches(quote: str, source: str) -> bool:
    quote = normalize(quote)
    if not 8 <= len(quote) <= 240 or len(quote.split()) < 2:
        return False
    # Keine abgeschnittenen Wörter oder Ziffernfolgen als Beleg akzeptieren.
    return bool(re.search(
        r"(?<!\w)(?<!\d[.,])" + re.escape(quote) + r"(?!\w|[.,]\d)", normalize(source)
    ))


def original_excerpts(source: str) -> list[str]:
    """Nummerierbare Ausschnitte mit überprüfbarem, unverändertem Wortlaut."""
    excerpts = []
    for sentence in re.split(r"(?<=[.!?;])\s+|\n+", normalize(source)):
        excerpts.extend(part for part in textwrap.wrap(
            sentence, width=220, break_on_hyphens=False, break_long_words=False,
        ) if quote_matches(part, source))
    return excerpts


_NUMBER = re.compile(
    r"(?<!\w)(-?\d+(?:[.,]\d+)?)(?:\s*(%|Prozent\b|percent\b|"
    r"(?:[kMGT]?Hz|[kKMGT]?B|[kKMGT]?bit|km/h|m/s|km|cm|mm|mg|kg|g|m|ms|s|min|h|°C|K)\b))?"
)


def _values(text: str) -> list[tuple[Decimal, str]]:
    # Referenznummern in einem Originalauszug sind keine Messwerte.
    text = re.sub(r"\[(?:(?:Web|PDF|Quelle) )?\d+\]", "", normalize(text))
    # Die Eins in einer Komplementformel ist keine zusätzliche Messgröße.
    text = re.sub(r"(?<![\d.,])(?:1|100\s*%)\s*-\s*(?=\w)", "", text)
    values = []
    for raw, unit in _NUMBER.findall(text):
        value = Decimal(raw.replace(",", "."))
        if unit in {"%", "Prozent", "percent"}:
            value, unit = value / 100, ""
        elif unit in {"ms", "cm", "mm", "mg"}:
            base, divisor = {"ms": ("s", 1000), "cm": ("m", 100),
                             "mm": ("m", 1000), "mg": ("g", 1000)}[unit]
            value, unit = value / divisor, base
        values.append((value, unit))
    return values


def _labelled_values(text: str) -> dict[str, set]:
    """Eindeutige Wort-Zahl-Paare in einfachen Sätzen, keine semantische Analyse."""
    labels = {}
    for clause in re.split(r"(?<=[.!?;])\s+|\n+|,?\s+(?:während|whereas|while)\s+", text):
        values = set(_values(clause))
        if len(values) == 1:
            for word in re.findall(r"[^\W\d_]{4,}", clause.casefold()):
                labels.setdefault(word, set()).update(values)
    return labels


def _assignments(text: str) -> dict[str, set]:
    # Einfache explizite Zuordnungen wie p = 0,8 und 1 - p = 0,2.
    assignments = {}
    for match in re.finditer(r"(?<!\w)((?:1\s*-\s*)?[^\W\d_])\s*=\s*(?=-?\d)", normalize(text)):
        symbol = match[1].replace(" ", "")
        values = _values(match.string[match.end():])
        if values:
            assignments.setdefault(symbol, set()).add(values[0])
    return assignments


def numbers_supported(text: str, quotes: str) -> bool:
    """Prüft Zahlen und verbreitete Einheiten gegen die zugeordneten Zitate."""
    available = set(_values(quotes))
    claims = _values(text)
    if "=" in text and "=" in quotes:
        original = _assignments(quotes)
        for symbol, values in _assignments(text).items():
            if symbol in original and original[symbol] != values:
                return False
    for value, unit in claims:
        if (value, unit) in available:
            continue
        # Nur die explizit genannte Gegenwahrscheinlichkeit als Ableitung
        # zulassen. Beliebige Formeln werden weder erraten noch ausgeführt.
        if (not unit and 0 < value < 1 and (1 - value, "") in available
                and re.search(r"(?<![\d.,])(?:1|100\s*%)\s*-\s*\w", normalize(text + " " + quotes))):
            continue
        return False
    # Sind mehrere Werte vorhanden, reicht der Mengenvergleich nicht. Bei
    # klarer Vertauschung zweier verschiedener Begriffe vorsichtig verwerfen.
    if claims and len(available) >= 2:
        original = _labelled_values(quotes)
        conflicts = set()
        for word, values in _labelled_values(text).items():
            earlier = original.get(word, set())
            if len(values) == len(earlier) == 1 and values != earlier:
                conflicts.update(values)
        if len(conflicts) >= 2:
            return False
    return True


def repeated_or_leaked(
    text: str, previous: list[str], quotes: str, *, illustration: bool = False
) -> bool:
    """Erkennt Wiederholungen und kopierte Beispiele ohne passenden Webbeleg."""
    words = re.findall(r"\w+", normalize(text).casefold())
    if not words:
        return True
    vocabulary = set(words)
    evidence_words = set(re.findall(r"\w+", quotes.casefold()))
    for earlier in previous:
        normalized = normalize(earlier).casefold()
        other = set(re.findall(r"\w+", normalized))
        if len(vocabulary & other) / len(vocabulary | other) >= 0.85:
            return True
        # Gemeinsame Einleitungen wie „Ein praktisches Beispiel für“ sind
        # bei getrennten Aufgaben normal. Längere wortgleiche Stellen bleiben gesperrt.
        if any(" ".join(words[i:i + 7]) in normalized for i in range(len(words) - 6)):
            return True
        examples = set(re.findall(r'"(\w+)"', normalized))
        if len((vocabulary & examples) - evidence_words) >= 2:
            return True
    # Wörtliche Beispiele im Antworttext brauchen einen eigenen Wortlaut im Beleg.
    return not illustration and any(fragment.casefold() not in quotes.casefold()
               for fragment in re.findall(r'"([^"]+)"', normalize(text)))
