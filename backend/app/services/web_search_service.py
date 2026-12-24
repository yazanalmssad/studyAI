"""Begrenzte Fachsuche für den Chat. Nur geprüfte Suchbegriffe verlassen StudyAI."""

import logging
import os
import re
from dataclasses import dataclass
from urllib.parse import urldefrag, urlsplit

from pydantic import HttpUrl, ValidationError
from tavily import TavilyClient, errors


logger = logging.getLogger("uvicorn.error.studyai.web")
MAX_RESULTS = 5
MAX_CONTENT = 1200
TIMEOUT = 8

# Zweite Schranke nach der semantischen Freigabe durch Gemini. Im Zweifel
# bleibt die Frage lokal im PDF-Chat. Keine Dateinamen, Kennungen oder Kontakte.
_PRIVATE = re.compile(
    r"@|https?://|www\.|\.pdf\b|\d{3,}|\b[\w-]+\.[\w-]+\.[\w-]+|"
    r"\b(?:tvly-|sk-|AIza|eyJ)|api[ _-]?key|"
    r"\b(?:token|passwort|password|bearer|jwt|secret|geheim\w*|"
    r"vertraulich\w*|privat\w*|intern(?:e[nrms]?)?|kursintern\w*|matrikel\w*|"
    r"(?:user|chat|document|chunk|benutzer|dokument)[ _-]?id|"
    r"telefon\w*|kontakt\w*|e-?mail|adresse|sprechstunde\w*|nachname|vorname|"
    r"ich (?:heiße|bin)|wer ist|wie heißt|name von|persönlich\w*|"
    r"prof(?:essor\w*)?|dozent\w*|frau|herrn?|dr|mein\w*|unser\w*|"
    r"abgabe\w*|frist\w*|deadline\w*|klausurtermin\w*|prüfungstermin\w*|"
    r"kursregeln|raum(?:nummer)?|hörsaal|vorlesungstermin\w*)\b|"
    r"\b(?:wann|wo|welch\w*|wie lange)\b.{0,70}\b(?:klausur|prüfung|übung|kurs)\b|"
    r"\b(?:nur|ausschließlich|allein|laut|gemäß)\b.{0,60}"
    r"\b(?:pdfs?|folien|unterlagen|skript|dokument\w*|vorlesung\w*)\b|"
    r"\b(?:ohne|kein\w*|nicht im|nicht das)\s+(?:das\s+)?(?:internet|web\w*|online\w*|externe\w*)|"
    r"\b(?:internet|websuche|online|web)\b.{0,30}\bnicht\b|"
    r"\b(?:no|without|avoid|do not use)\s+(?:the\s+)?(?:web|internet|online|external)\b|"
    r"\b(?:pdfs?|folien|unterlagen|skript)\s+(?:allein|only)\b|"
    r"\b(?:only|solely)\b.{0,50}\b(?:pdfs?|slides|documents?)\b",
    re.IGNORECASE | re.DOTALL,
)
_WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
_GENERIC = set(
    "was ist wie wo wann warum wer welche welchen welcher welches sind hat gibt es "
    "das die der ein eine von zu für und im in bei mit als aus dazu davon dabei "
    "erkläre mir bitte du kannst man funktioniert definition erklärung "
    "beispiel beispiele vorteile nachteile vergleich unterschied unterschiede "
    "funktionsweise anwendung grundlagen bedeutung".split()
)


def _user_terms(text: str) -> set[str]:
    # Gemini kann Bindestrichwörter unverändert, getrennt oder auf den
    # Fachbegriff verkürzt liefern. Keine beliebigen Teilzeichenketten zulassen.
    words = set(_WORD.findall(text.casefold()))
    return words.union(part for word in words for part in word.split("-"))


def _query_block_reason(query: str, question: str, history: list[dict[str, str]]) -> str | None:
    if not query:
        return "empty_query"
    if not 2 <= len(query) <= 100:
        return "query_length"
    if _PRIVATE.search(question):
        return "restricted_question"
    if _PRIVATE.search(query):
        return "restricted_query"
    words = query.casefold().split(" ")
    if len(words) > 10 or any(len(w) > 32 or not _WORD.fullmatch(w) for w in words):
        return "query_format"

    # Keine neuen Eigennamen, PDF-Inhalte oder Begriffe aus Assistant-Antworten.
    # Bei Folgefragen darf die letzte unbedenkliche Nutzerfrage das Thema liefern.
    current = _user_terms(question)
    terms = set(words) - _GENERIC
    if not terms or not any(len(term) >= 2 for term in terms):
        return "no_topic"
    if terms <= current:
        return None
    previous = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
    if _PRIVATE.search(previous):
        return "restricted_history"
    if not terms <= current.union(_user_terms(previous)):
        return "terms_outside_user_questions"
    return None


def safe_query(query: str, question: str, history: list[dict[str, str]]) -> bool:
    """Nur kurze, eigenständige Fachbegriffe aus Nutzerfragen zulassen."""
    reason = _query_block_reason(query, question, history)
    if reason:
        logger.debug("chat_web privacy=blocked reason=%s", reason)
        return False
    logger.debug("chat_web privacy=passed")
    return True


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    content: str
    score: float | None


class SearchUnavailable(RuntimeError):
    """Der Anbieter konnte keine Suche ausführen."""


def _result(item: dict) -> SearchResult | None:
    if not isinstance(item, dict):
        return None
    if not all(
        isinstance(item.get(k), str) and item[k].strip() and "\x00" not in item[k]
        for k in ("title", "url", "content")
    ):
        return None
    url = item["url"].strip()
    if not re.match(r"https?://[^/]", url, re.I) or re.search(
        r'[\s\\<>"\x00-\x1f]|%(?![0-9a-f]{2})', url, re.I
    ):
        return None
    try:
        parsed = HttpUrl(url)
    except ValidationError:
        return None
    if (
        parsed.username or parsed.password or not parsed.host
        or not re.fullmatch(
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", parsed.host
        )
    ):
        return None
    score = item.get("score")
    if type(score) not in (int, float) or not 0 <= score <= 1:
        score = None
    return SearchResult(
        title=" ".join(item["title"].split())[:200],
        url=urldefrag(str(parsed)).url,
        content=" ".join(item["content"].split())[:MAX_CONTENT],
        score=score,
    )


def _rank(result: SearchResult) -> tuple[bool, float]:
    # Ein Hinweis für die Reihenfolge, kein Beweis für die Richtigkeit.
    host = urlsplit(result.url).hostname or ""
    preferred = (
        host.endswith((".edu", ".ac.uk", ".gov")) or host.startswith(("docs.", "uni-"))
        or any(host == d or host.endswith("." + d) for d in (
            "arxiv.org", "acm.org", "ieee.org", "w3.org", "ietf.org", "doi.org",
        ))
    )
    return preferred, result.score or 0.0


def search_web(query: str) -> list[SearchResult]:
    """Ein SDK-Aufruf ohne Volltexte, automatische Parameterwahl oder Folgesuche."""
    key = os.getenv("TAVILY_API_KEY", "").strip()
    if not key:
        logger.debug("chat_web tavily=skipped reason=missing_key")
        raise SearchUnavailable()
    try:
        with TavilyClient(api_key=key) as client:
            logger.debug("chat_web tavily=started")
            response = client.search(
                query=query,
                search_depth="basic",
                max_results=MAX_RESULTS,
                auto_parameters=False,
                include_answer=False,
                include_raw_content=False,
                timeout=TIMEOUT,
            )
    except Exception as error:
        # SDK- und Transportfehler können vertrauliche Requestdaten enthalten.
        reason = {
            errors.InvalidAPIKeyError: "invalid_key",
            errors.ForbiddenError: "forbidden",
            errors.UsageLimitExceededError: "quota",
            errors.BadRequestError: "bad_request",
            errors.TimeoutError: "timeout",
            TimeoutError: "timeout",
        }.get(type(error), "transport_or_sdk_error")
        logger.debug("chat_web tavily=failed reason=%s", reason)
        raise SearchUnavailable() from None

    if not isinstance(response, dict) or not isinstance(response.get("results"), list):
        logger.debug("chat_web tavily=failed reason=invalid_response")
        raise SearchUnavailable()
    unique = {}
    for item in response["results"]:
        result = _result(item)
        if result:
            unique.setdefault(result.url, result)
        if len(unique) == MAX_RESULTS:
            break
    logger.debug(
        "chat_web tavily=completed received=%d usable=%d", len(response["results"]), len(unique)
    )
    return sorted(unique.values(), key=_rank, reverse=True)
