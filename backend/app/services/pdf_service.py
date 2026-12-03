
from pathlib import Path

import pymupdf


def extract_pdf_text(file_path: str) -> list[dict]:
    """
    Liest eine PDF-Datei und extrahiert den Text pro Seite.

    Rückgabe:
    [
        {"page": 1, "text": "..."},
        {"page": 2, "text": "..."}
    ]
    """

    # Prüfen, ob die PDF-Datei existiert.
    path = Path(file_path)

    if not path.is_file():
        raise FileNotFoundError(
            f"PDF-Datei nicht gefunden: {file_path}"
        )

    pages = []

    # PDF öffnen und nach der Verarbeitung automatisch schließen.
    with pymupdf.open(path) as document:

        # Alle Seiten des Dokuments durchlaufen.
        for page_number, page in enumerate(document, start=1):

            # Text der aktuellen Seite extrahieren.
            text = page.get_text("text").strip()

            # Seitenzahl und Text speichern.
            pages.append({
                "page": page_number,
                "text": text
            })

    return pages
