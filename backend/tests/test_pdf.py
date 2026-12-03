
from app.services.pdf_service import extract_pdf_text

# Pfad zu einer PDF-Datei für den Test.
# Dateinamen durch eine tatsächlich vorhandene Datei ersetzen.
pdf_path = "test-rag.pdf"

# Text aus der PDF extrahieren.
pages = extract_pdf_text(pdf_path)

# Anzahl der Seiten ausgeben.
print(f"Anzahl Seiten: {len(pages)}")

# Text der ersten Seite anzeigen.
if pages:
    print(f"\nSeite {pages[0]['page']}:")
    print(pages[0]["text"][:1000])
