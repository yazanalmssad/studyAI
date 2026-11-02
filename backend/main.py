from fastapi import FastAPI
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5174"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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