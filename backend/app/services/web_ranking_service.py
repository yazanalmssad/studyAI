"""Lokale Auswahl aus kurzen Tavily-Auszügen, ohne Netzwerk- oder Modellaufrufe."""

import logging
import re
from collections import Counter
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlsplit


logger = logging.getLogger("uvicorn.error.studyai.web")

# Häufige Funktionswörter unterscheiden die Sprache auch bei englischen Fachbegriffen.
_WORDS = {
    "de": "wie was welche funktioniert erkläre ist sind der die das ein eine einen mit und oder von im für auf zu den wird durch bei verwendet mir jeweils beide beiden sowie nenne berechne zwischen sich kann können diese beim anhand möglichst wann",
    "en": "how what why explain does is are the a an with and or of in for to using uses this that which by from we",
    "fr": "comment pourquoi expliquer est sont le la les des du une un pour avec et dans sur qui cette",
    "es": "cómo qué explicar es son el la los las un una para con en que del por se utiliza",
    "it": "come funziona il lo gli una per con che del della viene sono",
    "pt": "como funciona são uma para com dos das que pelo pela",
}
_MARKERS = {lang: set(words.split()) for lang, words in _WORDS.items()}
_SCRIPTS = {
    "ja": r"[\u3040-\u30ff]", "ko": r"[\uac00-\ud7af]",
    "zh": r"[\u3400-\u9fff]", "ru": r"[\u0400-\u04ff]", "ar": r"[\u0600-\u06ff]",
}


def detect_language(text: str) -> str:
    """Grobe Sprachindizien. Bei Gleichstand keine Zuordnung erzwingen."""
    # Ein fremdsprachiges Einzelbeispiel soll einen langen Auszug nicht überstimmen.
    letters = sum(char.isalpha() for char in text)
    for lang, pattern in _SCRIPTS.items():
        if len(re.findall(pattern, text)) >= max(3, letters / 8):
            return lang
    words = set(re.findall(r"[^\W\d_]+", text.casefold()))
    counts = {lang: len(words & markers) for lang, markers in _MARKERS.items()}
    best = max(counts, key=counts.get)
    return best if counts[best] and list(counts.values()).count(counts[best]) == 1 else "und"


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    content: str
    score: float | None


@dataclass(frozen=True)
class _Candidate:
    result: SearchResult
    origin: str
    public_domain: str
    category: str
    language: str
    relevance: float
    points: float
    words: frozenset[str]


# Die Domain ist ein Herkunftsindiz. Auch unbekannte Anbieter sind zugelassen.
_DOMAINS = {
    "research": ("arxiv.org", "research.google", "research.google.com", "pubmed.ncbi.nlm.nih.gov",
                 "mpg.de", "fraunhofer.de", "cnrs.fr", "cern.ch", "ethz.ch", "tum.de",
                 "helmholtz.de", "inria.fr", "epfl.ch", "dblp.org", "openreview.net"),
    "official": ("developers.google.com", "docs.python.org", "postgresql.org",
                 "learn.microsoft.com", "w3.org", "ietf.org", "docs.oracle.com",
                 "docs.aws.amazon.com", "cloud.google.com", "developer.apple.com"),
    "publisher": ("ieee.org", "acm.org", "springer.com", "nature.com", "sciencedirect.com",
                  "doi.org", "jstor.org", "oreilly.com"),
    "education": ("khanacademy.org", "coursera.org", "edx.org", "developer.mozilla.org"),
    "provider": ("microsoft.com", "python.org", "oracle.com"),
    "reference": ("wikipedia.org",),
    "forum": ("reddit.com", "quora.com", "stackoverflow.com", "stackexchange.com"),
}
_POINTS = {
    "research": 22, "official": 22, "paper": 22, "publisher": 17,
    "education": 15, "provider": 12, "reference": 9, "tutorial": 7,
    "unknown": 0, "forum": -8, "marketing": -14,
}
_ACADEMIC = re.compile(
    r"(?:^|\.)(?:edu|ac\.uk|edu\.au|ac\.jp|ac\.at|edu\.cn|ac\.nz|ac\.in|edu\.sg|"
    r"(?:uni|tu|fh|hs|hochschule)-[a-z0-9-]+\.(?:de|at|ch))$"
)
_ADVERT = re.compile(
    r"\b(?:seo[- ]?(?:agentur(?:en)?|agency|services?|consulting)|jetzt kaufen|"
    r"kostenlose beratung|gratis testen|book a demo|free trial|buy now|"
    r"seo[- ]?(?:tool|software|beratung|optimierung|marketing)|"
    r"boost your|increase your traffic|affiliate links?|sponsored|gesponsert)\b"
)
_PAPER = re.compile(r"\b(?:abstract|we (?:propose|present|introduce)|doi|in this paper|in dieser arbeit)\b")
_GUIDE = re.compile(r"\b(?:tutorial|handbook|handbuch|documentation|dokumentation|leitfaden|guide|blog)\b")
_BOILERPLATE = re.compile(
    r"\b(?:accept all cookies|enable javascript|"
    r"alle cookies akzeptieren|javascript aktivieren|sign in to continue|access denied)\b"
)


def _provenance(host: str, text: str) -> tuple[str, str]:
    # Nur feste, öffentliche Stammdomains dürfen ins Log. Keine freien Hostnamen.
    category, domain = "unknown", "other"
    for kind, roots in _DOMAINS.items():
        match = next((root for root in roots if host == root or host.endswith("." + root)), None)
        if match:
            category, domain = kind, match
            break
    if _ADVERT.search(text) or re.search(r"(?:^|[.-])seo(?:[.-]|agentur)", host):
        category = "marketing"
    elif _ACADEMIC.search(host):
        category = "research"
    elif category == "publisher" and _PAPER.search(text):
        category = "paper"
    elif category == "unknown" and _PAPER.search(text) and re.search(
        r"\b(?:10\.\d{4,9}/|proceedings of|journal of|technical report|university of)", text
    ):
        category = "paper"
    elif category == "provider" and _GUIDE.search(text):
        category = "official"
    elif category == "unknown" and _GUIDE.search(text):
        category = "tutorial"
    return category, domain


def source_category(hit: SearchResult) -> str:
    return _provenance(urlsplit(hit.url).hostname or "", (hit.title + " " + hit.content).casefold())[0]


def matches_preference(hit: SearchResult, domain: str | None, category: str | None) -> bool:
    if domain:
        host = urlsplit(hit.url).hostname or ""
        return host == domain or host.endswith("." + domain)
    if category == "academic":
        return source_category(hit) in {"research", "paper", "publisher"}
    return category == "official" and source_category(hit) == "official"


def covers_topic(hit: SearchResult, terms: set[str]) -> bool:
    if not terms:
        return True
    tokens = _tokens(hit.title + " " + hit.content)
    tokens |= frozenset(re.findall(r"[^\W_]+(?:-[^\W_]+)*", (hit.title + " " + hit.content).casefold()))
    return terms <= tokens


def log_source_mix(stage: str, hits: list[SearchResult]) -> None:
    # Nur Kategorien zählen. Keine URL, Suchbegriffe oder Textauszüge protokollieren.
    counts = Counter(source_category(hit) for hit in hits)
    logger.debug(
        "chat_web provenance=%s total=%d academic=%d official=%d marketing=%d",
        stage, len(hits), counts["research"] + counts["paper"] + counts["publisher"],
        counts["official"] + counts["provider"], counts["marketing"],
    )


def _tokens(text: str) -> frozenset[str]:
    # Auch ein lateinisches Akronym direkt vor chinesischen Zeichen ist ein Wort.
    separated = re.sub(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]+", r" \g<0> ", text)
    words = frozenset(re.findall(r"[^\W\d_]+", separated.casefold()))
    identifiers = re.findall(r"[^\W\d_][^\W_]*(?:-\d[^\W_]*)*", separated.casefold())
    return words | frozenset(word for word in identifiers if any(c.isdigit() for c in word))


def _candidate(hit: SearchResult, terms: set[str], preferred: str) -> _Candidate | None:
    text = (hit.title + " " + hit.content).casefold()
    words = _tokens(hit.content)
    matches = terms & (_tokens(hit.title) | words)
    # Auch getrennte Schreibweisen eines Kompositums berücksichtigen.
    tokens = re.findall(r"[^\W\d_]+", text)
    pairs = {a + b for a, b in zip(tokens, tokens[1:])}
    matches |= {term for term in terms if len(term) >= 6 and term in pairs}
    # Fachbezug und ein verwertbarer Auszug sind vor jedem Bonus erforderlich.
    if not matches or (len(words) < 3 and not re.search(
        r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]{6}", hit.content
    )):
        return None

    host = urlsplit(hit.url).hostname or ""
    category, domain = _provenance(host, text)
    # Ein passender Seitentitel allein macht einen Werbe- oder Anmeldedialog
    # noch nicht zu einem verwertbaren Beleg.
    if not (terms & words) and (category == "marketing" or _BOILERPLATE.search(text)):
        return None
    language = detect_language(text)
    # Maximal 100 Punkte als Sortierhilfe, keine Vertrauenswahrscheinlichkeit.
    # 44 Fachbezug (Titel/Auszug, davon 12 speziell für den Auszug),
    # 12 Tavily (fehlender Wert neutral), 26 Herkunft, 10 Sprache, 8 Wortvielfalt.
    relevance = (32 * len(matches) + 12 * len(terms & words)) / len(terms)
    lang_points = 10 if language == preferred else {"en": 8, "und": 0}.get(language, -8)
    tavily = hit.score if hit.score is not None else 0.5
    # Nur bei direktem Fachbezug im Auszug die höchste Priorität vergeben.
    bonus = 4 if category in {"research", "paper", "official"} and terms & words else 0
    points = relevance + 12 * tavily + _POINTS[category] + bonus + lang_points + min(8, len(words) / 4)

    # Subdomains einer Organisation für die Streuung gemeinsam zählen.
    depth = 3 if host.endswith((".ac.uk", ".edu.au", ".ac.jp", ".ac.at", ".edu.cn", ".co.uk")) else 2
    origin = ".".join(host.split(".")[-depth:])
    return _Candidate(hit, origin, domain, category, language, relevance, points, words)


def _url_key(url: str) -> tuple:
    parts = urlsplit(url)
    params = sorted(
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in {"gclid", "fbclid"}
    )
    return parts.netloc.removeprefix("www."), parts.path.rstrip("/"), tuple(params)


def _similar(a: _Candidate, b: _Candidate) -> bool:
    if re.findall(r"\w+", a.result.content.casefold()) == re.findall(r"\w+", b.result.content.casefold()):
        return True
    # Bei kurzen Auszügen können schon wenige Fachbegriffe zufällig gleich sein.
    if min(len(a.words), len(b.words)) < 8:
        return False
    return len(a.words & b.words) / len(a.words | b.words) >= 0.82


def select_results(
    hits: list[SearchResult], terms: set[str], preferred: str, limit: int, *,
    topics: list[set[str]] | None = None, preferred_domain: str | None = None,
    preferred_category: str | None = None, required: bool = False,
) -> list[SearchResult]:
    """Erst fachlich auswählen, dann Duplikate und einseitige Herkunft begrenzen."""
    if preferred not in _MARKERS and preferred not in _SCRIPTS:
        preferred = "de"
    log_source_mix("candidates", hits)
    topic_requires_exact_match = topics and (
        len(topics) > 1 or any(char.isdigit() for topic in topics for word in topic for char in word)
    )
    candidates = []
    for hit in hits:
        if required and not matches_preference(hit, preferred_domain, preferred_category):
            continue
        indices = [i for i, topic in enumerate(topics or []) if covers_topic(hit, topic)]
        if topic_requires_exact_match and not indices:
            continue
        relevant = topics[indices[0]] if topics and indices else terms
        candidate = _candidate(hit, relevant or terms, preferred)
        if candidate:
            candidates.append(candidate)

    # Bei Kopien den höher bewerteten Treffer behalten.
    unique = []
    urls = set()
    for item in sorted(candidates, key=lambda c: c.points, reverse=True):
        key = _url_key(item.result.url)
        if key in urls or any(_similar(item, prior) for prior in unique):
            continue
        urls.add(key)
        unique.append(item)

    duplicates = len(candidates) - len(unique)
    # Zwei fachlich passende, unabhängige Quellen reichen, um auf anderssprachige
    # Ergänzungen zu verzichten. Bei dünner Trefferlage bleiben diese verfügbar.
    languages = {preferred, "en"}
    origins = {
        c.origin for c in unique
        if c.language in languages and c.relevance >= 32 and _POINTS[c.category] >= 0
    }
    if len(origins) >= 2 and len(topics or []) < 2 and not (preferred_domain or preferred_category):
        unique = [c for c in unique if c.language in languages or c.language == "und"]

    selected = []
    counts = Counter()
    covered = set()
    while unique and len(selected) < limit:
        # Sechs Punkte Abzug pro bereits gewähltem Treffer desselben Anbieters.
        def rank(candidate):
            uncovered = sum(i not in covered and covers_topic(candidate.result, topic)
                            for i, topic in enumerate(topics or []))
            preferred_hit = matches_preference(candidate.result, preferred_domain, preferred_category)
            return uncovered, candidate.points + 30 * preferred_hit - 6 * counts[candidate.origin]

        best = max(unique, key=rank)
        unique.remove(best)
        logger.debug(
            "chat_web rank=%d domain=%s category=%s language=%s points=%.1f",
            len(selected) + 1, best.public_domain, best.category, best.language,
            best.points - 6 * counts[best.origin],
        )
        counts[best.origin] += 1
        selected.append(best.result)
        covered.update(i for i, topic in enumerate(topics or []) if covers_topic(best.result, topic))
    logger.debug(
        "chat_web ranking preferred=%s candidates=%d relevant=%d duplicates=%d selected=%d",
        preferred, len(hits), len(candidates), duplicates, len(selected),
    )
    log_source_mix("selected", selected)
    return selected
