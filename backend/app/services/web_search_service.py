"""Begrenzte Fachsuche für den Chat. Nur geprüfte Suchbegriffe verlassen StudyAI."""

import logging
import os
import re
from dataclasses import dataclass
from urllib.parse import urldefrag

from pydantic import HttpUrl, ValidationError
from tavily import TavilyClient, errors

from app.services.chat_progress import ProgressCallback, processing, report

from app.services.web_ranking_service import SearchResult, select_results


logger = logging.getLogger("uvicorn.error.studyai.web")
MAX_CANDIDATES = 10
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
_WORD = re.compile(r"[^\W\d_][^\W_]*(?:-[^\W_]+)*")
_DASHES = str.maketrans("‐‑–—", "----")
_GENERIC = set(
    "was ist wie wo wann warum wer welche welchen welcher welches sind hat gibt es "
    "das die der ein eine von zu für und im in bei mit als aus dazu davon dabei "
    "erkläre mir bitte du kannst man funktioniert definition erklärung "
    "beispiel beispiele vorteile nachteile vergleich unterschied unterschiede "
    "funktionsweise anwendung grundlagen bedeutung berechne berechnen nenne "
    "praktisch praktische praktisches jeweils begründe erkläre".split()
)


def _user_terms(text: str) -> set[str]:
    # Gemini kann Bindestrichwörter unverändert, getrennt oder auf den
    # Fachbegriff verkürzt liefern. Keine beliebigen Teilzeichenketten zulassen.
    words = set(_WORD.findall(text.translate(_DASHES).casefold()))
    separated = {part for word in words for part in word.split("-")}
    return words | separated | {word.casefold() for word in _topic_words(text)}


def _input_block_reason(query: str, question: str) -> str | None:
    if not query:
        return "empty_query"
    if not 2 <= len(query) <= 100:
        return "query_length"
    if _PRIVATE.search(question) or _PRIVATE.search(question.translate(_DASHES)):
        return "restricted_question"
    if _PRIVATE.search(query):
        return "restricted_query"
    words = query.casefold().split(" ")
    if len(words) > 10 or any(len(w) > 32 or not _WORD.fullmatch(w) for w in words):
        return "query_format"
    return None


def _query_block_reason(query: str, question: str, history: list[dict[str, str]]) -> str | None:
    reason = _input_block_reason(query, question)
    if reason:
        return reason

    # Keine neuen Eigennamen, PDF-Inhalte oder Begriffe aus Assistant-Antworten.
    # Bei Folgefragen darf die letzte unbedenkliche Nutzerfrage das Thema liefern.
    current = _user_terms(question)
    terms = set(query.casefold().split()) - _GENERIC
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


# Solche Wörter allein bestimmen kein Thema für eine Websuche.
_FILLERS = _GENERIC | set(
    "algorithm algorithmus what how does is the an a of on explain work and for "
    "about there this it damit dasjenige dessen denn auch noch".split()
)
_MODIFIERS = {"vorteile", "nachteile", "beispiele", "unterschiede", "vergleich"}
_TOPIC_MODIFIERS = set(
    "aktuell aktuelle aktueller aktuellste neu neueste neuesten stabil stabile stabilen "
    "veröffentlicht veröffentlichung veröffentlichten release released stable latest current".split()
)
_FOLLOW_UP = re.compile(
    r"\b(?:beide[nrms]?|jeweilig\w*|dafür|diese[snmr]?|das\s+(?:erste|zweite|einfacher)|"
    r"(?:erste|zweite)[snmr]?\s+(?:methode|verfahren)|hat das|(?:of|for) (?:both|them)|"
    r"that example|the (?:first|second) (?:one|method))\b", re.I
)
_PUBLIC_DOMAINS = frozenset({
    "python.org", "postgresql.org", "w3.org", "ietf.org", "arxiv.org",
    "docs.python.org", "developer.mozilla.org", "developers.google.com",
    "learn.microsoft.com", "docs.oracle.com", "docs.aws.amazon.com",
})
_SOURCE_CLAUSE = re.compile(
    r"(?:^|(?<=[.!?])\s+)(?:verwende|nutze|bevorzuge|use|prefer)\s+([^!?]+?)(?:[!?]|$)",
    re.I,
)


@dataclass(frozen=True)
class SourcePreference:
    domain: str | None = None
    category: str | None = None
    required: bool = False


def source_preference(question: str) -> SourcePreference:
    # Nur explizite Quellenwünsche des Nutzers und bekannte öffentliche Domains.
    for match in _SOURCE_CLAUSE.finditer(question):
        clause = match[1].casefold()
        required = bool(re.search(r"\b(?:nur|ausschließlich|only|exclusively)\b", clause))
        domains = re.findall(r"\b(?:[a-z0-9-]+\.)+[a-z]{2,}\b", clause)
        if domains and len(domains) == 1 and domains[0] in _PUBLIC_DOMAINS:
            return SourcePreference(domain=domains[0], required=required)
        if domains:
            return SourcePreference(required=required)
        if re.search(r"\b(?:offiziell\w*|official)\b", clause):
            domain = next((name + ".org" for name in ("python", "postgresql")
                           if re.search(rf"\b{name}\b", clause)), None)
            return SourcePreference(domain=domain, category="official", required=required)
        if re.search(r"\b(?:wissenschaftlich\w*|hochschul\w*|universit\w*|academic|scholarly)\b", clause):
            return SourcePreference(category="academic", required=required)
    return SourcePreference()


def public_source_topic(question: str, gap: str, preference: SourcePreference) -> str | None:
    if not preference.domain or _restricted(question):
        return None
    names = set(preference.domain.split(".")[:-1]) - {"docs", "learn", "www", "developer", "developers"}
    words = _topic_words(question)
    if not re.search(r"\b(?:version\w*|release\w*|veröffentlicht\w*|published|released)\b", gap, re.I):
        return None
    if not any(w.casefold() in names for w in words):
        return None
    return " ".join(dict.fromkeys(w for w in words if w.casefold() in names | {
        "aktuell", "aktuelle", "stabil", "stabile", "neueste", "version", "release", "stable", "latest",
    }))


def previous_user_question(history: list[dict[str, str]]) -> str:
    return next((m["content"] for m in reversed(history) if m["role"] == "user"), "")


def _restricted(text: str) -> bool:
    return bool(_PRIVATE.search(text.translate(_DASHES)))


def explicit_follow_up(question: str) -> bool:
    return bool(_FOLLOW_UP.search(question))


def topic_terms(query: str) -> set[str]:
    terms = {w.casefold() for w in _topic_words(query)}
    return terms - _MODIFIERS - _TOPIC_MODIFIERS


def _topic_words(text: str) -> list[str]:
    # Schreibweise und Reihenfolge stammen immer aus der Nutzerfrage.
    words = _WORD.findall(text.translate(_DASHES))
    # Nummerierte Fachbegriffe bleiben am Stück. Alleinstehende Zahlen,
    # etwa Koordinaten und nummerierte Listen, werden nie Suchbegriffe.
    words = [part for w in words for part in re.split(r"-(?=[^\W\d_])", w)]
    return [w for w in words if len(w) >= 2 and w.casefold() not in _FILLERS]


def _selected_terms(text: str, proposal: list[str]) -> list[str]:
    """Ganze Wörter abgleichen, auch getrennte Komposita und ausgeschriebene Kürzel."""
    terms = _topic_words(text)
    selected = {}
    for start, word in enumerate(terms):
        key = word.casefold()
        # Nur die Abkürzung aus der Frage übernehmen, niemals die Modellauflösung.
        acronym = word.isalpha() and word.isupper() and len(word) >= 3 and any(
            "".join(w[0] for w in proposal[i:i + len(word)]) == key
            for i in range(len(proposal) - len(word) + 1)
        )
        if key in proposal or acronym:
            selected[key] = word
        # Ein zusammengesetztes Wort kann in der Auswahl getrennt sein oder
        # umgekehrt. Keine beliebigen Präfixe oder Teilzeichenketten akzeptieren.
        for size in (2, 3):
            group = terms[start:start + size]
            if len(group) == size and "".join(group).casefold() in proposal:
                selected.update((w.casefold(), w) for w in group)
            if any("".join(proposal[i:i + size]) == key for i in range(len(proposal) - size + 1)):
                selected[key] = word
    return list(selected.values())


def build_search_query(
    proposal: str, question: str, history: list[dict[str, str]], *,
    focus: str | None = None, covered: list[str] | None = None,
) -> str | None:
    """Gemini wählt das Thema. Nur Python bildet die tatsächlich versendete Anfrage."""
    proposal = proposal.strip().translate(_DASHES)
    # Klammern um Akronyme und Kommas sind nur Trennzeichen. Leerzeichen
    # vereinheitlichen, aber keine URLs, Nummern oder Steuerzeichen entfernen.
    if _restricted(proposal):
        logger.debug("chat_web privacy=blocked reason=restricted_query")
        return None
    proposal = re.sub(r"(?<=[^\W\d_])-(?= )", "", proposal)
    proposal = re.sub(r"[ (),;:„“”\"«»]+|(?<=[^\W\d_])/(?=[^\W\d_])", " ", proposal).strip()
    # Sensible Daten und ungültige Formate vor jeder Kürzung abweisen.
    reason = _input_block_reason(proposal, question)
    if reason:
        logger.debug("chat_web privacy=blocked reason=%s", reason)
        return None

    words = _topic_words(proposal.casefold())
    selected = _selected_terms(question, words)
    # Nur bei einer thematisch unselbständigen Folgefrage darf die letzte
    # geprüfte Nutzerfrage das Thema liefern. Keine PDF- oder Assistant-Texte.
    if explicit_follow_up(question) or (not selected and not _topic_words(question)):
        previous = previous_user_question(history)
        if _restricted(previous):
            logger.debug("chat_web privacy=blocked reason=restricted_history")
            return None
        selected = _selected_terms(previous, words) or selected
    if not selected:
        logger.debug("chat_web privacy=blocked reason=terms_outside_user_questions")
        return None

    modifiers = [w for w in _WORD.findall(question) if w.casefold() in _MODIFIERS]
    if focus is not None:
        # Die Teilfrage darf die geprüfte Auswahl nur eingrenzen. Sie ist
        # selbst keine Quelle für weitere Suchbegriffe.
        words = _WORD.findall(focus.translate(_DASHES).casefold()) + _topic_words(focus.casefold())
        selected = _selected_terms(" ".join(selected), words)
        focus_order = {word: i for i, word in enumerate(dict.fromkeys(words))}
        selected.sort(key=lambda word: focus_order.get(word.casefold(), len(words)))
        # Wiederholt das Modell die gesamte Mischfrage, grenzen die schon
        # belegten Teilfragen die Suche ein. Ein eigenständiger neuer Aspekt
        # zum selben Thema darf den gemeinsamen Fachbegriff weiter verwenden.
        if covered and _user_terms(question) <= _user_terms(focus):
            answered = _user_terms(" ".join(covered))
            selected = [w for w in selected if w.casefold() not in answered]
            modifiers = [w for w in modifiers if w.casefold() not in answered]
        if not selected:
            logger.debug("chat_web privacy=blocked reason=outside_missing_part")
            return None
        modifiers = [w for w in modifiers if w.casefold() in words]
    query = " ".join(dict.fromkeys(selected + modifiers))
    if not safe_query(query, question, history):
        return None
    logger.debug("chat_web query=constructed terms=%d adjusted=%s", len(selected), query != proposal)
    return query


def focused_question(missing: str, query: str) -> str:
    """Nur eine auf das geprüfte Thema beschränkte Teilfrage an Gemini geben."""
    missing = missing.strip()
    topic = _user_terms(query)
    if (
        not missing or len(missing) > 240 or _PRIVATE.search(missing)
        or not re.fullmatch(r"[\w ‐‑–—?,\-]+", missing)
        or any(word.casefold() not in topic for word in _topic_words(missing))
        or not topic.intersection(_user_terms(missing))
    ):
        return query
    return missing


_ADVANTAGES = re.compile(r"\b(?:vor(?:teile)?-?\s+und\s+nachteile|"
                         r"advantages\s+and\s+disadvantages|pros\s+and\s+cons)\b", re.I)


def has_pros_and_cons(text: str) -> bool:
    return bool(_ADVANTAGES.search(text))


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


def search_web(
    query: str, *, preferred_language: str = "de",
    groups: tuple[str, ...] = (), preference: SourcePreference = SourcePreference(),
    current_release: bool = False,
    progress: ProgressCallback | None = None,
) -> list[SearchResult]:
    """Ein SDK-Aufruf ohne Volltexte, automatische Parameterwahl oder Folgesuche."""
    key = os.getenv("TAVILY_API_KEY", "").strip()
    if not key:
        logger.debug("chat_web tavily=skipped reason=missing_key")
        report(progress, "web_decision", "warning", "Die ergänzende Websuche ist derzeit nicht verfügbar.",
               reason="unavailable")
        raise SearchUnavailable()
    options = {}
    if preference.domain:
        options = {
            "include_domains": [preference.domain],
            "include_domains_mode": "restrict" if preference.required else "prefer",
        }
    ranking_query = query
    if len(groups) > 1:
        # Nur die Anwendung schreibt Suchoperatoren. Jede Gruppe wurde bereits
        # separat geprüft. Mehrere Themen bleiben Alternativen derselben Suche.
        query = " OR ".join(f"({group})" for group in groups)
    if current_release:
        # Feste Suchbegriffe präzisieren den öffentlichen Informationsbedarf.
        # Die Nutzerdaten in query wurden zuvor separat geprüft.
        query = f"{query} latest stable release date"
    started = False
    try:
        with TavilyClient(api_key=key) as client:
            logger.debug("chat_web tavily=started")
            started = True
            report(progress, "web_search", "running", "Ergänzende Informationen werden im Internet gesucht.")
            response = client.search(
                query=query,
                search_depth="basic",
                max_results=MAX_CANDIDATES,
                auto_parameters=False,
                include_answer=False,
                include_raw_content=False,
                timeout=TIMEOUT,
                **options,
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
        report(progress, "web_search" if started else "web_decision", "warning",
               "Die ergänzende Websuche ist derzeit nicht verfügbar.",
               reason="unavailable")
        raise SearchUnavailable() from None

    if not isinstance(response, dict) or not isinstance(response.get("results"), list):
        logger.debug("chat_web tavily=failed reason=invalid_response")
        report(progress, "web_search", "warning", "Die ergänzende Websuche ist derzeit nicht verfügbar.",
               reason="unavailable")
        raise SearchUnavailable()
    hits = []
    for item in response["results"][:MAX_CANDIDATES]:
        result = _result(item)
        if result:
            hits.append(result)
    logger.debug(
        "chat_web tavily=completed received=%d usable=%d", len(response["results"]), len(hits)
    )
    count = len(response["results"])
    if not hits:
        report(progress, "web_search", "warning", "Es wurden keine geeigneten Webtreffer gefunden.",
               hit_count=count, reason="not_enough_evidence")
    else:
        message = "Ein Webtreffer gefunden." if count == 1 else f"{count} Webtreffer gefunden."
        report(progress, "web_search", "completed", message, hit_count=count)
    # Nur die lokale Bewertung zerlegt Bindestrichwörter. Die geprüfte
    # Suchanfrage und die Datenschutzprüfung bleiben davon unberührt.
    words = _user_terms(ranking_query.replace("-", " "))
    terms = words - _GENERIC - {"algorithmus", "algorithm", "how", "what", "is", "the", "of"}
    with processing(progress if hits else None, "web_ranking",
                    "Die Webtreffer werden nach Relevanz und Quellenmerkmalen bewertet.",
                    failure="Die Webtreffer konnten nicht bewertet werden.", recoverable=True):
        selected = select_results(
            hits, terms or words, preferred_language, MAX_RESULTS,
            topics=[topic_terms(group) for group in (groups or (ranking_query,))],
            preferred_domain=preference.domain, preferred_category=preference.category,
            required=preference.required,
        )
    if selected:
        count = len(selected)
        message = "Eine geeignete Webquelle ausgewählt." if count == 1 else f"{count} geeignete Webquellen ausgewählt."
        report(progress, "web_ranking", "completed", message, source_count=count)
    elif hits:
        report(progress, "web_ranking", "warning", "Es wurden keine geeigneten Webquellen gefunden.",
               source_count=0, reason="not_enough_evidence")
    return selected
