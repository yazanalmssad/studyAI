from fastapi import FastAPI
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from app.routers.subjects import router as subjects_router
from app.routers.documents import router as documents_router
# Router für die Registrierung und spätere Anmeldung.
from app.routers.auth import router as auth_router
from app.routers import ai
from app.routers import chats
from app.routers import flashcards
from app.routers import exams

app = FastAPI()

# Erlaubt unserem React-Frontend den Zugriff auf die API.

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5174"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# REST-Endpunkte für die Fächerverwaltung.
app.include_router(subjects_router)

# REST-Endpunkte für den PDF-Upload registrieren.
app.include_router(documents_router)

# Endpunkte für die Benutzerverwaltung registrieren.
app.include_router(auth_router)

# Endpunkte für die KI-Funktionen registrieren.
app.include_router(ai.router)

# Endpunkte für persistente fachbezogene Chatverläufe registrieren.
app.include_router(chats.router)

# Endpunkte für gespeicherte Lernkartensätze registrieren.
app.include_router(flashcards.router)

# Endpunkte für gespeicherte Übungsklausuren registrieren.
app.include_router(exams.router)

class QuestionRequest(BaseModel):
    question: str


@app.get("/")
def root():
    return {"message": "StudyAI Backend läuft"}


@app.post("/api/question")
def ask_question(request: QuestionRequest):
    return {
        "question": request.question,
        "answer": f"Du hast gefragt: {request.question}"
    }
