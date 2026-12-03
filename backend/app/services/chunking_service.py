
import re


def chunk_pages(
    pages: list[dict],
    max_chars: int = 1500,
    overlap_chars: int = 200,
) -> list[dict]:
    """
    Zerlegt PDF-Seiten in kleinere Textabschnitte.

    Jeder Chunk enthält:
    - page: ursprüngliche PDF-Seite
    - text: Textinhalt
    - chunk_index: fortlaufende Chunk-Nummer
    """

    # Ungültige Einstellungen vermeiden.
    if max_chars <= 0 or not 0 <= overlap_chars < max_chars:
        raise ValueError("Ungültige Chunking-Einstellungen.")

    chunks = []

    for page in pages:
        page_number = page["page"]
        text = page["text"].strip()

        # Leere Seiten überspringen.
        if not text:
            continue

        # Text möglichst an Absatzgrenzen zerlegen.
        paragraphs = [
            paragraph.strip()
            for paragraph in re.split(r"\n\s*\n", text)
            if paragraph.strip()
        ]

        current = ""

        for paragraph in paragraphs:
            # Neue Absätze an den bestehenden Chunk anhängen,
            # solange die maximale Größe nicht überschritten wird.
            while paragraph:
                separator = "\n\n" if current else ""
                available = max_chars - len(current) - len(separator)

                if len(paragraph) <= available:
                    current += separator + paragraph
                    break

                # Vollständigen Chunk speichern.
                if current:
                    chunks.append({
                        "page": page_number,
                        "text": current,
                        "chunk_index": len(chunks),
                    })

                    # Den aktuellen Chunk abschließen und den nächsten Absatz
                    # in einem neuen Chunk beginnen.
                    current = ""
                    continue

                # Sehr lange Absätze aufteilen.
                part = paragraph[:max_chars]
                chunks.append({
                    "page": page_number,
                    "text": part,
                    "chunk_index": len(chunks),
                })

                # Überlappenden Text für den nächsten Chunk behalten.
                paragraph = paragraph[
                    max_chars - overlap_chars:
                ] if len(paragraph) > max_chars else ""

        # Letzten Chunk der jeweiligen Seite speichern.
        if current.strip():
            chunks.append({
                "page": page_number,
                "text": current,
                "chunk_index": len(chunks),
            })

    return chunks
