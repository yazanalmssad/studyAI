import re
from collections.abc import Iterator


MAX_CHARS = 1_500
_HEADING = re.compile(
    r"^(?:#{1,6}\s+|\d+(?:\.\d+)*\.?\s+[A-ZÄÖÜ]|"
    r"(?:Definition|Beispiel|Satz|Übung|Aufgabe|Merksatz|Organisatorisches)\b[:\s]*$)"
)
_BULLET = re.compile(r"^(?:[-*•▪–]|\d+\))\s+")
_SENTENCE_END = re.compile(r'(?<=[.!?])["»”’)]?\s+')


def _is_heading(line: str) -> bool:
    return len(line) <= 100 and (
        bool(_HEADING.match(line))
        or line.endswith(":")
        or (line.isupper() and len(line.split()) >= 2)
    )


def _blocks(text: str) -> Iterator[tuple[str, bool]]:
    """Erkennt Absätze und Listen, ohne Zeilenumbrüche neu aufzubauen."""
    start = offset = 0
    has_content = previous_heading = blank = False
    starts_heading = False
    for raw in text.splitlines(keepends=True):
        line = raw.strip()
        if line:
            heading = _is_heading(line)
            # Eine Überschrift bleibt auch über eine Leerzeile hinweg beim Inhalt.
            if has_content and not previous_heading and (
                heading or blank or _BULLET.match(line)
            ):
                yield text[start:offset], starts_heading
                start = offset
                has_content = False
            if not has_content:
                starts_heading = heading
            has_content = True
            previous_heading = heading
        blank = not line
        offset += len(raw)
    if has_content:
        yield text[start:], starts_heading


def _split_long(block: str, limit: int, overlap: int) -> Iterator[str]:
    start = 0
    while len(block) - start > limit:
        window = block[start:start + limit]
        # Satzende vor Wortgrenze. Nur untrennbare Zeichenfolgen hart schneiden.
        cut = max((m.end() for m in _SENTENCE_END.finditer(window)), default=0)
        if cut <= overlap:
            cut = max((m.end() for m in re.finditer(r"\s+", window)), default=0)
        if cut <= overlap or not window[:cut].strip():
            cut = limit
        # Passt der letzte Absatz bis auf seine Leerzeichen genau ins Fenster,
        # soll kein eigener, für Embeddings unbrauchbarer Leerraum übrig bleiben.
        if len(block) - start <= 2 * limit and not block[start + cut:].strip():
            last_word = re.search(r"\S+\s*$", window)
            if last_word and last_word.start() > overlap:
                cut = last_word.start()
            elif len(window.rstrip()) > overlap + 1:
                cut = len(window.rstrip()) - 1
        yield block[start:start + cut]
        start += cut - overlap
    yield block[start:]


def _page_chunks(text: str, limit: int, overlap: int) -> Iterator[str]:
    current = ""
    for block, heading in _blocks(text):
        if current and (heading or len(current) + len(block) > limit):
            yield current
            current = ""
        for part in _split_long(block, limit, overlap):
            if current and len(current) + len(part) > limit:
                yield current
                current = ""
            current += part
    if current:
        yield current


def chunk_pages(
    pages: list[dict],
    max_chars: int = MAX_CHARS,
    overlap_chars: int = 0,
) -> list[dict]:
    """Erhält den extrahierten Seitentext standardmäßig ohne Überlappungen."""
    if not 0 <= overlap_chars < max_chars <= MAX_CHARS:
        raise ValueError("Ungültige Chunking-Einstellungen.")

    chunks = []
    for page in pages:
        for part in _page_chunks(page["text"], max_chars, overlap_chars):
            if part.strip():
                chunks.append({
                    "page": page["page"],
                    "text": part,
                    "chunk_index": len(chunks),
                })
    return chunks
