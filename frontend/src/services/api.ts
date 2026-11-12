
 // Basisadresse unseres lokalen FastAPI-Backends.
const API_URL = "http://127.0.0.1:8000";

// Datenstruktur eines Studienfachs aus PostgreSQL.
export interface Subject {
  id: number;
  name: string;
  user_id: number;
}

// Alle Studienfächer des Testbenutzers abrufen.
export async function getSubjects(): Promise<Subject[]> {
  const response = await fetch(`${API_URL}/api/subjects/`);

  // Fehlerhafte HTTP-Antworten abfangen.
  if (!response.ok) {
    throw new Error("Studienfächer konnten nicht geladen werden.");
  }

  return response.json();
}

// Ein neues Studienfach im Backend erstellen.
export async function createSubject(name: string): Promise<Subject> {
  const response = await fetch(`${API_URL}/api/subjects/`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ name }),
  });

  if (!response.ok) {
    throw new Error("Studienfach konnte nicht erstellt werden.");
  }

  return response.json();
}

// Ein bestehendes Studienfach umbenennen.
export async function updateSubject(
  id: number,
  name: string
): Promise<Subject> {
  const response = await fetch(`${API_URL}/api/subjects/${id}`, {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ name }),
  });

  if (!response.ok) {
    throw new Error("Studienfach konnte nicht umbenannt werden.");
  }

  return response.json();
}

// Ein Studienfach inklusive seiner Dokumente löschen.
export async function deleteSubject(id: number): Promise<void> {
  const response = await fetch(`${API_URL}/api/subjects/${id}`, {
    method: "DELETE",
  });

  if (!response.ok) {
    throw new Error("Studienfach konnte nicht gelöscht werden.");
  }
}

/**
 * Datenstruktur eines hochgeladenen PDF-Dokuments.
 * Entspricht dem DocumentResponse-Schema unseres FastAPI-Backends.
 */
export interface StudyDocument {
  id: number;
  filename: string;
  subject_id: number;
  file_size: number;
  uploaded_at: string;
}

/**
 * Lädt alle Dokumente eines Studienfachs aus PostgreSQL.
 */
export async function getDocuments(
  subjectId: number
): Promise<StudyDocument[]> {
  const response = await fetch(
    `${API_URL}/api/documents/subject/${subjectId}`
  );

  if (!response.ok) {
    throw new Error("Dokumente konnten nicht geladen werden.");
  }

  return response.json();
}

/**
 * Lädt eine PDF-Datei für ein bestimmtes Studienfach hoch.
 */
export async function uploadDocument(
  subjectId: number,
  file: File
): Promise<StudyDocument> {
  // FormData ermöglicht das Übertragen von Dateien an FastAPI.
  const formData = new FormData();
  formData.append("file", file);

  const response = await fetch(
    `${API_URL}/api/documents/${subjectId}`,
    {
      method: "POST",
      body: formData,
    }
  );

  // Den Content-Type setzt der Browser bei FormData automatisch.
  if (!response.ok) {
    throw new Error("PDF konnte nicht hochgeladen werden.");
  }

  return response.json();
}

/**
 * Löscht ein Dokument aus PostgreSQL und dem lokalen Upload-Ordner.
 */
export async function deleteDocument(
  documentId: number
): Promise<void> {
  const response = await fetch(
    `${API_URL}/api/documents/${documentId}`,
    {
      method: "DELETE",
    }
  );

  if (!response.ok) {
    throw new Error("Dokument konnte nicht gelöscht werden.");
  }
}
