
import { ChatStreamError, receiveChatExchange, type ChatStatus } from "./chatStream.ts";

// Basisadresse unseres lokalen FastAPI-Backends.
const API_URL = "http://127.0.0.1:8000";

// Erstellt den Authorization-Header für geschützte API-Anfragen.
function authHeaders(token: string): HeadersInit {
  return {
    Authorization: `Bearer ${token}`,
  };
}

// Datenstruktur eines Studienfachs aus PostgreSQL.
export interface Subject {
  id: number;
  name: string;
  user_id: number;
}

/**
 * Lädt die Studienfächer des angemeldeten Benutzers.
 * Der JWT wird im Authorization-Header an FastAPI gesendet.
 */
export async function getSubjects(token: string): Promise<Subject[]> {
  const response = await fetch(`${API_URL}/api/subjects/`, {
    headers: authHeaders(token),
  });

  // Fehlende oder ungültige Anmeldung erkennen.
  if (response.status === 401) {
    throw new Error("Sitzung ungültig oder abgelaufen.");
  }

  // Andere HTTP-Fehler behandeln.
  if (!response.ok) {
    throw new Error("Studienfächer konnten nicht geladen werden.");
  }

  // JSON-Antwort in eine Liste von Studienfächern umwandeln.
  return response.json();
}

/**
 * Erstellt ein neues Studienfach für den angemeldeten Benutzer.
 */
export async function createSubject(
  name: string,
  token: string
): Promise<Subject> {
  const response = await fetch(`${API_URL}/api/subjects/`, {
    method: "POST",
    headers: {
      ...authHeaders(token),
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ name }),
  });

  if (!response.ok) {
    throw new Error("Studienfach konnte nicht erstellt werden.");
  }

  return response.json();
}

/**
 * Benennt ein bestehendes Studienfach um.
 */
export async function updateSubject(
  id: number,
  name: string,
  token: string
): Promise<Subject> {
  const response = await fetch(`${API_URL}/api/subjects/${id}`, {
    method: "PUT",
    headers: {
      ...authHeaders(token),
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ name }),
  });

  if (!response.ok) {
    throw new Error("Studienfach konnte nicht umbenannt werden.");
  }

  return response.json();
}

/**
 * Löscht ein Studienfach inklusive seiner PDF-Dokumente.
 */
export async function deleteSubject(
  id: number,
  token: string
): Promise<void> {
  const response = await fetch(`${API_URL}/api/subjects/${id}`, {
    method: "DELETE",
    headers: authHeaders(token),
  });

  if (!response.ok) {
    throw new Error("Studienfach konnte nicht gelöscht werden.");
  }
}

/**
 * Datenstruktur eines hochgeladenen PDF-Dokuments.
 * Entspricht dem DocumentResponse-Schema unseres FastAPI-Backends.
 */
export type DocumentProcessingStatus =
  | "pending"
  | "processing"
  | "completed"
  | "failed";

export interface StudyDocument {
  id: number;
  filename: string;
  subject_id: number;
  file_size: number;
  uploaded_at: string;
  processing_status: DocumentProcessingStatus;
}

export async function getDocuments(
  subjectId: number,
  token: string
): Promise<StudyDocument[]> {
  const response = await fetch(
    `${API_URL}/api/documents/subject/${subjectId}`,
    {
      headers: authHeaders(token),
    }
  );

  if (!response.ok) {
    throw new Error("Dokumente konnten nicht geladen werden.");
  }

  return response.json();
}

/**
 * Lädt eine PDF für ein Studienfach hoch.
 */
export async function uploadDocument(
  subjectId: number,
  file: File,
  token: string
): Promise<StudyDocument> {
  // Datei als multipart/form-data übertragen.
  const formData = new FormData();
  formData.append("file", file);

  const response = await fetch(
    `${API_URL}/api/documents/${subjectId}`,
    {
      method: "POST",
      headers: authHeaders(token),
      body: formData,
    }
  );

  // Content-Type nicht manuell setzen.
  // Der Browser ergänzt den notwendigen multipart-Boundary.
  if (!response.ok) {
    throw new Error("PDF konnte nicht hochgeladen werden.");
  }

  return response.json();
}

/**
 * Löscht eine PDF-Datei und ihren Datenbankeintrag.
 */
export async function deleteDocument(
  documentId: number,
  token: string
): Promise<void> {
  const response = await fetch(
    `${API_URL}/api/documents/${documentId}`,
    {
      method: "DELETE",
      headers: authHeaders(token),
    }
  );

  if (!response.ok) {
    throw new Error("Dokument konnte nicht gelöscht werden.");
  }
}

export interface DocumentSummarySource {
  page: number;
}

export interface DocumentSummary {
  document_id: number;
  filename: string;
  summary: string;
  sources: DocumentSummarySource[];
}

export class DocumentNotFoundError extends Error {
  constructor(message = "Dokument nicht gefunden.") {
    super(message);
    this.name = "DocumentNotFoundError";
  }
}

const NO_DOCUMENT_SUMMARY_DETAIL =
  "Für dieses Dokument gibt es noch keine Zusammenfassung.";

async function getSummaryError(response: Response, fallback: string) {
  if (response.status === 401) {
    return "Sitzung ungültig oder abgelaufen.";
  }

  try {
    const body = (await response.json()) as { detail?: unknown };
    return typeof body.detail === "string" ? body.detail : fallback;
  } catch {
    return fallback;
  }
}

/** Lädt ausschließlich eine bereits gespeicherte Zusammenfassung. */
export async function getDocumentSummary(
  documentId: number,
  token: string,
): Promise<DocumentSummary | null> {
  const response = await fetch(
    `${API_URL}/api/ai/document-summary/${documentId}`,
    { headers: authHeaders(token) },
  );

  if (response.status === 404) {
    const message = await getSummaryError(
      response,
      "Dokument oder Zusammenfassung wurde nicht gefunden.",
    );

    if (message === NO_DOCUMENT_SUMMARY_DETAIL) return null;

    throw new DocumentNotFoundError(message);
  }

  if (!response.ok) {
    throw new Error(
      await getSummaryError(response, "Zusammenfassung konnte nicht geladen werden."),
    );
  }

  return response.json();
}

/** Verwendet den gespeicherten Stand oder erstellt einmalig eine Zusammenfassung. */
export async function createDocumentSummary(
  documentId: number,
  token: string,
): Promise<DocumentSummary> {
  const response = await fetch(`${API_URL}/api/ai/summarize-document`, {
    method: "POST",
    headers: {
      ...authHeaders(token),
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ document_id: documentId }),
  });

  if (!response.ok) {
    throw new Error(
      await getSummaryError(response, "Zusammenfassung konnte nicht erstellt werden."),
    );
  }

  return response.json();
}

/** Ersetzt den gespeicherten Stand auf ausdrücklichen Benutzerwunsch. */
export async function regenerateDocumentSummary(
  documentId: number,
  token: string,
): Promise<DocumentSummary> {
  const response = await fetch(`${API_URL}/api/ai/regenerate-document-summary`, {
    method: "POST",
    headers: {
      ...authHeaders(token),
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ document_id: documentId }),
  });

  if (!response.ok) {
    throw new Error(
      await getSummaryError(response, "Zusammenfassung konnte nicht neu erstellt werden."),
    );
  }

  return response.json();
}

export interface Flashcard {
  id: number;
  deck_id: number;
  question: string;
  answer: string;
  pages: number[];
  position: number;
}

export interface FlashcardDeck {
  id: number;
  document_id: number;
  title: string;
  card_count: number;
  created_at: string;
  updated_at: string;
}

export interface FlashcardDeckDetail extends FlashcardDeck {
  cards: Flashcard[];
}

async function getFlashcardError(response: Response, fallback: string) {
  if (response.status === 401) {
    return "Sitzung ungültig oder abgelaufen.";
  }

  try {
    const body = (await response.json()) as { detail?: unknown };
    return typeof body.detail === "string" ? body.detail : fallback;
  } catch {
    return fallback;
  }
}

export async function getDocumentFlashcardDecks(
  documentId: number,
  token: string,
): Promise<FlashcardDeck[]> {
  const response = await fetch(
    `${API_URL}/api/flashcards/document/${documentId}`,
    { headers: authHeaders(token) },
  );

  if (!response.ok) {
    throw new Error(
      await getFlashcardError(response, "Lernkartensätze konnten nicht geladen werden."),
    );
  }

  return response.json();
}

export async function getFlashcardDeck(
  deckId: number,
  token: string,
): Promise<FlashcardDeckDetail> {
  const response = await fetch(`${API_URL}/api/flashcards/${deckId}`, {
    headers: authHeaders(token),
  });

  if (!response.ok) {
    throw new Error(
      await getFlashcardError(response, "Lernkartensatz konnte nicht geladen werden."),
    );
  }

  return response.json();
}

export async function createFlashcardDeck(
  documentId: number,
  count: 5 | 10 | 20,
  token: string,
): Promise<FlashcardDeckDetail> {
  const response = await fetch(`${API_URL}/api/flashcards/`, {
    method: "POST",
    headers: {
      ...authHeaders(token),
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ document_id: documentId, count }),
  });

  if (!response.ok) {
    throw new Error(
      await getFlashcardError(response, "Lernkarten konnten nicht erstellt werden."),
    );
  }

  return response.json();
}

export async function deleteFlashcardDeck(
  deckId: number,
  token: string,
): Promise<void> {
  const response = await fetch(`${API_URL}/api/flashcards/${deckId}`, {
    method: "DELETE",
    headers: authHeaders(token),
  });

  if (!response.ok) {
    throw new Error(
      await getFlashcardError(response, "Lernkartensatz konnte nicht gelöscht werden."),
    );
  }
}

export type StudySessionStatus = "active" | "completed" | "abandoned";
export type StudySessionMode = "full" | "review";

export interface StudySession {
  id: number;
  deck_id: number;
  source_session_id: number | null;
  mode: StudySessionMode;
  status: StudySessionStatus;
  started_at: string;
  completed_at: string | null;
  total_count: number;
  answered_count: number;
  known_count: number;
  unknown_count: number;
  progress_percent: number;
  success_rate: number | null;
}

export interface StudySessionCard extends Flashcard {
  known: boolean | null;
  answered_at: string | null;
}

export interface StudySessionDetail extends StudySession {
  cards: StudySessionCard[];
}

export async function getActiveStudySession(
  deckId: number,
  token: string,
): Promise<StudySessionDetail | null> {
  const response = await fetch(
    `${API_URL}/api/flashcards/${deckId}/study-sessions/active`,
    { headers: authHeaders(token) },
  );

  if (!response.ok) {
    throw new Error(
      await getFlashcardError(response, "Laufende Lernrunde konnte nicht geladen werden."),
    );
  }

  return response.json();
}

export async function getStudySessions(
  deckId: number,
  token: string,
): Promise<StudySession[]> {
  const response = await fetch(
    `${API_URL}/api/flashcards/${deckId}/study-sessions`,
    { headers: authHeaders(token) },
  );

  if (!response.ok) {
    throw new Error(
      await getFlashcardError(response, "Lernhistorie konnte nicht geladen werden."),
    );
  }

  return response.json();
}

export async function getStudySession(
  sessionId: number,
  token: string,
): Promise<StudySessionDetail> {
  const response = await fetch(
    `${API_URL}/api/flashcards/study-sessions/${sessionId}`,
    { headers: authHeaders(token) },
  );

  if (!response.ok) {
    throw new Error(
      await getFlashcardError(response, "Lernergebnis konnte nicht geladen werden."),
    );
  }

  return response.json();
}

export async function startStudySession(
  deckId: number,
  token: string,
  restartActive = false,
): Promise<StudySessionDetail> {
  const response = await fetch(
    `${API_URL}/api/flashcards/${deckId}/study-sessions`,
    {
      method: "POST",
      headers: {
        ...authHeaders(token),
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ restart_active: restartActive }),
    },
  );

  if (!response.ok) {
    throw new Error(
      await getFlashcardError(response, "Lernrunde konnte nicht gestartet werden."),
    );
  }

  return response.json();
}

export async function answerStudyCard(
  sessionId: number,
  flashcardId: number,
  known: boolean,
  token: string,
): Promise<StudySessionDetail> {
  const response = await fetch(
    `${API_URL}/api/flashcards/study-sessions/${sessionId}/answers`,
    {
      method: "POST",
      headers: {
        ...authHeaders(token),
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ flashcard_id: flashcardId, known }),
    },
  );

  if (!response.ok) {
    throw new Error(
      await getFlashcardError(response, "Bewertung konnte nicht gespeichert werden."),
    );
  }

  return response.json();
}

export async function completeStudySession(
  sessionId: number,
  token: string,
): Promise<StudySessionDetail> {
  const response = await fetch(
    `${API_URL}/api/flashcards/study-sessions/${sessionId}/complete`,
    { method: "POST", headers: authHeaders(token) },
  );

  if (!response.ok) {
    throw new Error(
      await getFlashcardError(response, "Lernrunde konnte nicht abgeschlossen werden."),
    );
  }

  return response.json();
}

export async function repeatUnknownStudyCards(
  sessionId: number,
  token: string,
): Promise<StudySessionDetail> {
  const response = await fetch(
    `${API_URL}/api/flashcards/study-sessions/${sessionId}/repeat`,
    { method: "POST", headers: authHeaders(token) },
  );

  if (!response.ok) {
    throw new Error(
      await getFlashcardError(response, "Wiederholungsrunde konnte nicht gestartet werden."),
    );
  }

  return response.json();
}

export type ExamQuestionType = "single_choice" | "multiple_choice" | "open";
export type ExamDifficulty = "easy" | "medium" | "hard";
export type ExamStatus = "in_progress" | "submitted";

export interface ExamSource {
  document_id: number;
  filename: string;
  pages: number[];
}

export interface ExamAnswer {
  id: number;
  exam_question_id: number;
  selected_answers: number[];
  text_answer: string | null;
  updated_at: string;
}

export interface ExamQuestion {
  id: number;
  position: number;
  type: ExamQuestionType;
  question: string;
  difficulty: ExamDifficulty;
  options: string[];
  max_points: number;
  sources: ExamSource[];
  answer: ExamAnswer | null;
}

export interface ExamSummary {
  id: number;
  subject_id: number;
  title: string;
  difficulty: ExamDifficulty;
  status: ExamStatus;
  question_count: number;
  answered_count: number;
  created_at: string;
  submitted_at: string | null;
}

export interface ExamDetail extends ExamSummary {
  questions: ExamQuestion[];
}

export interface ExamConfiguration {
  subject_id: number;
  question_count: 5 | 10 | 15 | 20;
  difficulty: ExamDifficulty;
  question_types: ExamQuestionType[];
}

export interface ExamAnswerInput {
  selected_answers: number[];
  text_answer: string | null;
}

export interface ExamGradeStudentAnswer {
  selected_answers: number[];
  text_answer: string | null;
}

export interface ExamQuestionGrade {
  question_id: number;
  type: ExamQuestionType;
  question: string;
  options: string[];
  student_answer: ExamGradeStudentAnswer;
  correct_answers: number[];
  sample_answer: string;
  awarded_points: number;
  max_points: number;
  feedback: string;
  strengths: string[];
  improvements: string[];
  sources: ExamSource[];
}

export interface ExamGrade {
  grade_id: number;
  exam_id: number;
  title: string;
  graded_at: string;
  awarded_points: number;
  max_points: number;
  percentage: number;
  graded_question_count: number;
  questions: ExamQuestionGrade[];
}

async function getExamError(response: Response, fallback: string) {
  if (response.status === 401) {
    return "Sitzung ungültig oder abgelaufen.";
  }

  try {
    const body = (await response.json()) as { detail?: unknown };
    return typeof body.detail === "string" ? body.detail : fallback;
  } catch {
    return fallback;
  }
}

export async function createExam(
  configuration: ExamConfiguration,
  token: string,
): Promise<ExamDetail> {
  const response = await fetch(`${API_URL}/api/exams/`, {
    method: "POST",
    headers: {
      ...authHeaders(token),
      "Content-Type": "application/json",
    },
    body: JSON.stringify(configuration),
  });

  if (!response.ok) {
    throw new Error(
      await getExamError(response, "Klausur konnte nicht erstellt werden."),
    );
  }

  return response.json();
}

export async function getSubjectExams(
  subjectId: number,
  token: string,
): Promise<ExamSummary[]> {
  const response = await fetch(`${API_URL}/api/exams/subject/${subjectId}`, {
    headers: authHeaders(token),
  });

  if (!response.ok) {
    throw new Error(
      await getExamError(response, "Klausuren konnten nicht geladen werden."),
    );
  }

  return response.json();
}

export async function getExam(
  examId: number,
  token: string,
): Promise<ExamDetail> {
  const response = await fetch(`${API_URL}/api/exams/${examId}`, {
    headers: authHeaders(token),
  });

  if (!response.ok) {
    throw new Error(
      await getExamError(response, "Klausur konnte nicht geladen werden."),
    );
  }

  return response.json();
}

export async function saveExamAnswer(
  examId: number,
  questionId: number,
  answer: ExamAnswerInput,
  token: string,
): Promise<ExamAnswer> {
  const response = await fetch(
    `${API_URL}/api/exams/${examId}/answers/${questionId}`,
    {
      method: "PUT",
      headers: {
        ...authHeaders(token),
        "Content-Type": "application/json",
      },
      body: JSON.stringify(answer),
    },
  );

  if (!response.ok) {
    throw new Error(
      await getExamError(response, "Antwort konnte nicht gespeichert werden."),
    );
  }

  return response.json();
}

export async function submitExam(
  examId: number,
  token: string,
): Promise<ExamDetail> {
  const response = await fetch(`${API_URL}/api/exams/${examId}/submit`, {
    method: "POST",
    headers: authHeaders(token),
  });

  if (!response.ok) {
    throw new Error(
      await getExamError(response, "Klausur konnte nicht abgegeben werden."),
    );
  }

  return response.json();
}

export async function getExamGrade(
  examId: number,
  token: string,
): Promise<ExamGrade | null> {
  const response = await fetch(`${API_URL}/api/exams/${examId}/grade`, {
    headers: authHeaders(token),
  });

  if (response.status === 404) {
    const message = await getExamError(response, "Bewertung nicht gefunden.");

    if (message === "Für diese Klausur ist noch keine Bewertung vorhanden.") {
      return null;
    }

    throw new Error(message);
  }

  if (!response.ok) {
    throw new Error(
      await getExamError(response, "Bewertung konnte nicht geladen werden."),
    );
  }

  return response.json();
}

export async function gradeExam(
  examId: number,
  token: string,
): Promise<ExamGrade> {
  const response = await fetch(`${API_URL}/api/exams/${examId}/grade`, {
    method: "POST",
    headers: authHeaders(token),
  });

  if (!response.ok) {
    throw new Error(
      await getExamError(response, "Klausur konnte nicht bewertet werden."),
    );
  }

  return response.json();
}

export async function deleteExam(
  examId: number,
  token: string,
): Promise<void> {
  const response = await fetch(`${API_URL}/api/exams/${examId}`, {
    method: "DELETE",
    headers: authHeaders(token),
  });

  if (!response.ok) {
    throw new Error(
      await getExamError(response, "Klausur konnte nicht gelöscht werden."),
    );
  }
}

export interface ChatPdfSource {
  type?: "pdf";
  chunk_id: number;
  document_id: number;
  filename: string;
  page: number;
  text: string;
}

export interface ChatWebSource {
  type: "web";
  title: string;
  url: string;
  text: string;
}

export type ChatSource = ChatPdfSource | ChatWebSource;

export type ChatMessageRole = "user" | "assistant";

export interface ChatMessage {
  id: number;
  chat_id: number;
  role: ChatMessageRole;
  content: string;
  sources: ChatSource[];
  created_at: string;
}

export interface Chat {
  id: number;
  subject_id: number;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ChatDetail extends Chat {
  messages: ChatMessage[];
}

export interface MessageExchange {
  user_message: ChatMessage;
  assistant_message: ChatMessage;
}

async function getChatError(response: Response, fallback: string) {
  if (response.status === 401) {
    return "Sitzung ungültig oder abgelaufen.";
  }

  try {
    const body = (await response.json()) as { detail?: unknown };
    return typeof body.detail === "string" ? body.detail : fallback;
  } catch {
    return fallback;
  }
}

export async function getSubjectChats(
  subjectId: number,
  token: string,
): Promise<Chat[]> {
  const response = await fetch(`${API_URL}/api/chats/subject/${subjectId}`, {
    headers: authHeaders(token),
  });

  if (!response.ok) {
    throw new Error(await getChatError(response, "Chats konnten nicht geladen werden."));
  }

  return response.json();
}

export async function getChat(
  chatId: number,
  token: string,
  signal?: AbortSignal,
): Promise<ChatDetail> {
  const response = await fetch(`${API_URL}/api/chats/${chatId}`, {
    headers: authHeaders(token),
    signal,
  });

  if (!response.ok) {
    throw new Error(await getChatError(response, "Chat konnte nicht geladen werden."));
  }

  return response.json();
}

export async function createChat(
  subjectId: number,
  title: string,
  token: string,
): Promise<Chat> {
  const response = await fetch(`${API_URL}/api/chats/`, {
    method: "POST",
    headers: {
      ...authHeaders(token),
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ subject_id: subjectId, title }),
  });

  if (!response.ok) {
    throw new Error(await getChatError(response, "Chat konnte nicht erstellt werden."));
  }

  return response.json();
}

export async function renameChat(
  chatId: number,
  title: string,
  token: string,
): Promise<Chat> {
  const response = await fetch(`${API_URL}/api/chats/${chatId}`, {
    method: "PATCH",
    headers: {
      ...authHeaders(token),
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ title }),
  });

  if (!response.ok) {
    throw new Error(await getChatError(response, "Chat konnte nicht umbenannt werden."));
  }

  return response.json();
}

export async function deleteChat(chatId: number, token: string): Promise<void> {
  const response = await fetch(`${API_URL}/api/chats/${chatId}`, {
    method: "DELETE",
    headers: authHeaders(token),
  });

  if (!response.ok) {
    throw new Error(await getChatError(response, "Chat konnte nicht gelöscht werden."));
  }
}

export async function sendChatMessage(
  chatId: number,
  content: string,
  token: string,
): Promise<MessageExchange> {
  const response = await fetch(`${API_URL}/api/chats/${chatId}/messages`, {
    method: "POST",
    headers: {
      ...authHeaders(token),
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ content }),
  });

  if (!response.ok) {
    throw new Error(await getChatError(response, "Nachricht konnte nicht gesendet werden."));
  }

  return response.json();
}

export async function streamChatMessage(
  chatId: number,
  content: string,
  token: string,
  allowWebSearch: boolean,
  signal: AbortSignal,
  onStatus: (status: ChatStatus) => void,
): Promise<MessageExchange> {
  try {
    const response = await fetch(`${API_URL}/api/chats/${chatId}/messages/stream`, {
      method: "POST",
      headers: {
        ...authHeaders(token),
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      body: JSON.stringify({ content, allow_web_search: allowWebSearch }),
      signal,
    });
    return await receiveChatExchange(response, chatId, onStatus, signal);
  } catch (error) {
    if (signal.aborted || error instanceof ChatStreamError) throw error;
    throw new ChatStreamError("Die Verbindung zum Chat wurde unterbrochen. Der Verlauf wird aktualisiert.", true);
  }
}


/**
 * Datenstruktur eines registrierten Benutzers.
 * Das Passwort wird vom Backend nicht zurückgegeben.
 */
export interface User {
  id: number;
  email: string;
}

/**
 * Antwort des Backends nach erfolgreichem Login.
 */
export interface LoginResponse {
  access_token: string;
  token_type: string;
}

/**
 * Registriert einen neuen Benutzer bei StudyAI.
 */
export async function registerUser(
  email: string,
  password: string
): Promise<User> {
  const response = await fetch(`${API_URL}/api/auth/register`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ email, password }),
  });

  // Eine Fehlermeldung ausgeben, wenn die Registrierung scheitert.
  if (!response.ok) {
    throw new Error("Registrierung fehlgeschlagen.");
  }

  return response.json();
}

/**
 * Meldet einen Benutzer an und liefert seinen JWT.
 */
export async function loginUser(
  email: string,
  password: string
): Promise<LoginResponse> {
  const response = await fetch(`${API_URL}/api/auth/login`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ email, password }),
  });

  // Ungültige Zugangsdaten werden vom Backend mit HTTP 401 abgelehnt.
  if (!response.ok) {
    if (response.status === 401) {
      throw new Error("E-Mail-Adresse oder Passwort ist falsch.");
    }

    throw new Error("Anmeldung fehlgeschlagen.");
  }

  return response.json();
}
