
import os

from dotenv import load_dotenv
from google import genai
from google.genai import types

# API-Schlüssel aus der .env-Datei laden.
load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise RuntimeError("GEMINI_API_KEY fehlt.")

# Gemini-Client erstellen.
client = genai.Client(api_key=api_key)

EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIMENSIONS = 768


def create_embedding(
    text: str,
    task_type: str = "RETRIEVAL_DOCUMENT",
) -> list[float]:
    """Erstellt einen Embedding-Vektor für einen Text."""

    if not text.strip():
        raise ValueError("Text darf nicht leer sein.")

    # Dokumente und Suchfragen werden unterschiedlich behandelt.
    response = client.models.embed_content(
        model=EMBEDDING_MODEL,
        contents=text,
        config=types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=EMBEDDING_DIMENSIONS,
        ),
    )

    # Prüfen, ob ein gültiger Vektor zurückgegeben wurde.
    if not response.embeddings or not response.embeddings[0].values:
        raise RuntimeError("Gemini hat kein Embedding geliefert.")

    vector = response.embeddings[0].values

    if len(vector) != EMBEDDING_DIMENSIONS:
        raise RuntimeError("Unerwartete Embedding-Dimension.")

    return vector
