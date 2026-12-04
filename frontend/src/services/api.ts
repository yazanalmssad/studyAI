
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

export interface ChatSource {
  chunk_id: number;
  document_id: number;
  filename: string;
  page: number;
  text: string;
}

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
): Promise<ChatDetail> {
  const response = await fetch(`${API_URL}/api/chats/${chatId}`, {
    headers: authHeaders(token),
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
