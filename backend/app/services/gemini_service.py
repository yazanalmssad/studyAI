
import os

from dotenv import load_dotenv
from google import genai

# Umgebungsvariablen aus der .env-Datei laden.
load_dotenv()

# API-Schlüssel aus den Umgebungsvariablen lesen.
api_key = os.getenv("GEMINI_API_KEY")

# Prüfen, ob ein API-Schlüssel vorhanden ist.
if not api_key:
    raise RuntimeError("GEMINI_API_KEY fehlt in der .env-Datei.")

# Gemini-Client initialisieren.
client = genai.Client(api_key=api_key)
MODEL_NAME = "gemini-3.5-flash-lite"


def generate_text(prompt: str) -> str:
    """Generiert eine Textantwort mithilfe der Gemini API."""

    # Anfrage an das Sprachmodell senden.
    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
    )

    # Prüfen, ob Gemini eine Textantwort zurückgegeben hat.
    if not response.text:
        raise RuntimeError("Gemini hat keine Textantwort geliefert.")

    # Generierte Antwort zurückgeben.
    return response.text
