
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
