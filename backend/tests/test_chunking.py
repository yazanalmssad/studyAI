
from app.services.pdf_service import extract_pdf_text
from app.services.chunking_service import chunk_pages

# Test-PDF auslesen.
pages = extract_pdf_text("tests/test-rag.pdf")

# PDF-Text in Chunks zerlegen.
chunks = chunk_pages(pages)

# Anzahl der erzeugten Chunks anzeigen.
print(f"Anzahl PDF-Seiten: {len(pages)}")
print(f"Anzahl Chunks: {len(chunks)}")

# Die ersten drei Chunks zur Kontrolle anzeigen.
for chunk in chunks[:3]:
    print(f"\nChunk {chunk['chunk_index']}")
    print(f"Seite: {chunk['page']}")
    print(f"Zeichen: {len(chunk['text'])}")
    print(chunk["text"][:300])
    print("-" * 40)

# Zusätzlicher Test mit einem längeren künstlichen Text.
long_pages = [
    {
        "page": 99,
        "text": "Dies ist ein längerer Testabschnitt. " * 150
    }
]

long_chunks = chunk_pages(long_pages)

print("\n--- Test mit langem Text ---")
print(f"Anzahl Chunks: {len(long_chunks)}")

for chunk in long_chunks:
    print(
        f"Chunk {chunk['chunk_index']}: "
        f"Seite {chunk['page']}, "
        f"{len(chunk['text'])} Zeichen"
    )