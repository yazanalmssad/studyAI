from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


ExamQuestionType = Literal["single_choice", "multiple_choice", "open"]
ExamDifficulty = Literal["easy", "medium", "hard"]

DEFAULT_QUESTION_TYPES: list[ExamQuestionType] = [
    "single_choice",
    "multiple_choice",
    "open",
]


class ExamGenerationRequest(BaseModel):
    subject_id: int = Field(gt=0)
    question_count: int = Field(default=10, ge=5, le=20)
    difficulty: ExamDifficulty = "medium"
    question_types: list[ExamQuestionType] = Field(
        default_factory=lambda: list(DEFAULT_QUESTION_TYPES),
        min_length=1,
        max_length=3,
    )

    @field_validator("question_types")
    @classmethod
    def question_types_must_be_unique(
        cls,
        question_types: list[ExamQuestionType],
    ) -> list[ExamQuestionType]:
        if len(question_types) != len(set(question_types)):
            raise ValueError("Fragetypen dürfen nicht doppelt angegeben werden.")

        return question_types


class ExamSource(BaseModel):
    model_config = ConfigDict(strict=True)

    document_id: int = Field(gt=0)
    filename: str = Field(min_length=1, max_length=255)
    pages: list[int] = Field(min_length=1, max_length=10)

    @field_validator("filename")
    @classmethod
    def filename_must_not_be_blank(cls, filename: str) -> str:
        filename = filename.strip()

        if not filename:
            raise ValueError("Der Dateiname darf nicht leer sein.")

        return filename

    @field_validator("pages")
    @classmethod
    def pages_must_be_positive_and_unique(cls, pages: list[int]) -> list[int]:
        if any(page < 1 for page in pages):
            raise ValueError("Seitenzahlen müssen positiv sein.")

        if len(pages) != len(set(pages)):
            raise ValueError("Seitenzahlen dürfen nicht doppelt vorkommen.")

        return pages


class ExamQuestionPublic(BaseModel):
    """Spätere Browseransicht ohne korrekte Antworten oder Musterlösung."""

    type: ExamQuestionType
    question: str = Field(min_length=3, max_length=1_000)
    difficulty: ExamDifficulty
    options: list[str] = Field(default_factory=list, max_length=4)
    max_points: int = Field(gt=0, le=20)
    sources: list[ExamSource] = Field(min_length=1, max_length=10)

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, question: str) -> str:
        question = question.strip()

        if not question:
            raise ValueError("Die Klausurfrage darf nicht leer sein.")

        return question

    @field_validator("options")
    @classmethod
    def options_must_be_non_blank_and_unique(
        cls,
        options: list[str],
    ) -> list[str]:
        cleaned = [option.strip() for option in options]

        if any(not option for option in cleaned):
            raise ValueError("Antwortmöglichkeiten dürfen nicht leer sein.")

        if len({option.casefold() for option in cleaned}) != len(cleaned):
            raise ValueError("Antwortmöglichkeiten müssen unterschiedlich sein.")

        return cleaned

    @model_validator(mode="after")
    def question_type_matches_options(self):
        if self.type == "open" and self.options:
            raise ValueError("Offene Fragen dürfen keine Antwortmöglichkeiten haben.")

        if self.type != "open" and len(self.options) != 4:
            raise ValueError("Choice-Fragen benötigen genau vier Antworten.")

        return self


class ExamQuestionWithSolution(ExamQuestionPublic):
    """Interne Testansicht; wird vor Schritt 18.2 nicht an Lernende gegeben."""

    correct_answers: list[int] = Field(default_factory=list, max_length=3)
    sample_answer: str = Field(min_length=3, max_length=4_000)

    @field_validator("sample_answer")
    @classmethod
    def sample_answer_must_not_be_blank(cls, sample_answer: str) -> str:
        sample_answer = sample_answer.strip()

        if not sample_answer:
            raise ValueError("Die Musterlösung darf nicht leer sein.")

        return sample_answer

    @model_validator(mode="after")
    def correct_answers_match_question_type(self):
        if len(self.correct_answers) != len(set(self.correct_answers)):
            raise ValueError("Korrekte Antworten dürfen nicht doppelt vorkommen.")

        if any(index < 0 or index >= len(self.options) for index in self.correct_answers):
            raise ValueError("Ein korrekter Antwortindex ist ungültig.")

        if self.type == "open" and self.correct_answers:
            raise ValueError("Offene Fragen dürfen keine Antwortindizes haben.")

        if self.type == "single_choice" and len(self.correct_answers) != 1:
            raise ValueError("Single Choice benötigt genau eine korrekte Antwort.")

        if self.type == "multiple_choice" and not 2 <= len(self.correct_answers) <= 3:
            raise ValueError("Multiple Choice benötigt zwei oder drei korrekte Antworten.")

        return self


class ExamGenerationResponse(BaseModel):
    subject_id: int
    requested_count: int
    generated_count: int
    questions: list[ExamQuestionPublic]


ExamStatus = Literal["in_progress", "submitted"]


class ExamCreateRequest(ExamGenerationRequest):
    pass


class ExamAnswerUpdate(BaseModel):
    model_config = ConfigDict(strict=True)

    selected_answers: list[int] = Field(default_factory=list, max_length=4)
    text_answer: str | None = Field(default=None, max_length=10_000)

    @field_validator("selected_answers")
    @classmethod
    def selected_answers_must_be_unique_and_non_negative(
        cls,
        selected_answers: list[int],
    ) -> list[int]:
        if any(index < 0 for index in selected_answers):
            raise ValueError("Antwortindizes dürfen nicht negativ sein.")

        if len(selected_answers) != len(set(selected_answers)):
            raise ValueError("Antwortindizes dürfen nicht doppelt vorkommen.")

        return selected_answers


class ExamAnswerResponse(BaseModel):
    id: int
    exam_question_id: int
    selected_answers: list[int]
    text_answer: str | None
    updated_at: datetime


class StoredExamQuestionPublic(ExamQuestionPublic):
    id: int
    position: int
    answer: ExamAnswerResponse | None = None


class ExamSummaryResponse(BaseModel):
    id: int
    subject_id: int
    title: str
    difficulty: ExamDifficulty
    status: ExamStatus
    question_count: int
    answered_count: int
    created_at: datetime
    submitted_at: datetime | None


class ExamDetailResponse(ExamSummaryResponse):
    questions: list[StoredExamQuestionPublic]


class ExamGradingStudentAnswer(BaseModel):
    selected_answers: list[int]
    text_answer: str | None


class ExamQuestionGradeResponse(BaseModel):
    question_id: int
    type: ExamQuestionType
    question: str
    options: list[str]
    student_answer: ExamGradingStudentAnswer
    correct_answers: list[int]
    sample_answer: str
    awarded_points: float = Field(ge=0)
    max_points: int = Field(gt=0)
    feedback: str = Field(min_length=1, max_length=4_000)
    strengths: list[str] = Field(default_factory=list, max_length=20)
    improvements: list[str] = Field(default_factory=list, max_length=20)
    sources: list[ExamSource]


class ExamGradePreviewResponse(BaseModel):
    exam_id: int
    awarded_points: float = Field(ge=0)
    max_points: int = Field(gt=0)
    percentage: float = Field(ge=0, le=100)
    graded_question_count: int = Field(ge=0)
    questions: list[ExamQuestionGradeResponse]


class ExamGradeResponse(ExamGradePreviewResponse):
    grade_id: int
    title: str
    graded_at: datetime
