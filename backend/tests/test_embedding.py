
from app.services.embedding_service import create_embedding

# Beispieltext aus unseren RAG-Vorlesungsunterlagen.
text = (
    "Retrieval-Augmented Generation verbindet "
    "Sprachmodelle mit externem Wissen."
)

# Embedding für den Dokumententext erstellen.
embedding = create_embedding(text)

print(f"Anzahl Dimensionen: {len(embedding)}")
print(f"Erste 5 Werte: {embedding[:5]}")
