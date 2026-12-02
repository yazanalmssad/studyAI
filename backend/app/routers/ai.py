
from fastapi import APIRouter, Depends, HTTPException
from google.genai.errors import APIError
from pydantic import BaseModel, Field

from app.core.dependencies import get_current_user
from app.services.gemini_service import generate_text

# Router für KI-Funktionen erstellen.
router = APIRouter(
    prefix="/api/ai",
    tags=["AI"]
)


# Datenmodell für eingehende KI-Anfragen.
class AIRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)


# Datenmodell für die KI-Antwort.
class AIResponse(BaseModel):
    answer: str


# Geschützter Endpunkt für einfache KI-Anfragen.
@router.post("/generate", response_model=AIResponse)
def generate_ai_response(
    request: AIRequest,
    current_user=Depends(get_current_user),
):
    try:
        # Prompt an unseren Gemini-Service weitergeben.
        answer = generate_text(request.prompt)

        # Antwort an das Frontend zurückgeben.
        return AIResponse(answer=answer)

    except APIError:
        # Fehler der externen Gemini API behandeln.
        raise HTTPException(
            status_code=503,
            detail="Gemini ist derzeit nicht verfügbar."
        )

    except RuntimeError:
        # Fehlende oder ungültige Textantwort behandeln.
        raise HTTPException(
            status_code=502,
            detail="Gemini konnte keine gültige Antwort erzeugen."
        )
