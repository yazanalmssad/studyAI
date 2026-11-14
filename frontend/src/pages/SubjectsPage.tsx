
import { useEffect, useState, type FormEvent } from "react";

import {
  getSubjects,
  createSubject,
  updateSubject,
  deleteSubject,
  type Subject,
} from "../services/api";

// Komponente für den PDF-Upload und die Dokumentverwaltung.
import DocumentsSection from "../components/DocumentsSection";

// Die Fächerverwaltung erhält den JWT des angemeldeten Benutzers.
interface SubjectsPageProps {
  token: string;
}

// Token aus der App-Komponente entgegennehmen.
export default function SubjectsPage({ token }: SubjectsPageProps) {
  // Alle Studienfächer des aktuellen Testbenutzers.
  const [subjects, setSubjects] = useState<Subject[]>([]);

  // Eingabe für ein neues Studienfach.
  const [newName, setNewName] = useState("");

  // ID des aktuell geöffneten Studienfachs.
  // null bedeutet, dass keine PDF-Verwaltung geöffnet ist.
  const [selectedSubjectId, setSelectedSubjectId] = useState<number | null>(
    null
  );

  // Zustände für das Laden, Speichern und die Fehleranzeige.
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  // Studienfächer vom FastAPI-Backend abrufen.
  async function loadSubjects() {
    try {
      setError("");

      const data = await getSubjects(token);

      // Die Fachliste mit den aktuellen Daten aktualisieren.
      setSubjects(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unbekannter Fehler"
      );
    } finally {
      setLoading(false);
    }
  }

  // Beim ersten Laden der Seite alle Studienfächer abrufen.
  useEffect(() => {
    void loadSubjects();
  }, []);

  // Neues Studienfach erstellen.
  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const name = newName.trim();

    // Leere Namen und doppelte Formularübermittlungen verhindern.
    if (!name || saving) return;

    try {
      setSaving(true);
      setError("");

      // Studienfach über die REST-API erstellen.
      await createSubject(name, token);

      // Eingabefeld leeren.
      setNewName("");

      // Aktualisierte Fachliste laden.
      await loadSubjects();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Fach konnte nicht erstellt werden."
      );
    } finally {
      setSaving(false);
    }
  }

  // Bestehendes Studienfach umbenennen.
  async function handleRename(subject: Subject) {
    const name = window
      .prompt("Neuer Fachname:", subject.name)
      ?.trim();

    // Abbrechen, leere oder unveränderte Namen ignorieren.
    if (!name || name === subject.name) return;

    try {
      setError("");

      // Neuen Namen in PostgreSQL speichern.
      await updateSubject(subject.id, name, token);

      // Fachliste aktualisieren.
      await loadSubjects();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Umbenennen fehlgeschlagen."
      );
    }
  }

  // Studienfach inklusive zugehöriger PDFs löschen.
  async function handleDelete(subject: Subject) {
    // Vor dem Löschen eine Bestätigung verlangen.
    const confirmed = window.confirm(
      `Fach "${subject.name}" inklusive aller PDFs wirklich löschen?`
    );

    if (!confirmed) return;

    try {
      setError("");

      // Studienfach und seine Dokumente im Backend löschen.
      await deleteSubject(subject.id, token);

      // Geöffnete PDF-Verwaltung schließen, falls dieses Fach gelöscht wurde.
      if (selectedSubjectId === subject.id) {
        setSelectedSubjectId(null);
      }

      // Fachliste aktualisieren.
      await loadSubjects();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Löschen fehlgeschlagen."
      );
    }
  }

  // PDF-Verwaltung für ein Studienfach öffnen oder schließen.
  function toggleDocuments(subjectId: number) {
    setSelectedSubjectId((currentId) =>
      currentId === subjectId ? null : subjectId
    );
  }

  return (
    <main
      style={{
        maxWidth: 900,
        margin: "40px auto",
        padding: 20,
      }}
    >
      <h1>StudyAI – Meine Studienfächer</h1>

      <p>
        Verwalte deine Studienfächer und die dazugehörigen
        Vorlesungsunterlagen.
      </p>

      {/* Formular zum Erstellen eines neuen Studienfachs. */}
      <form
        onSubmit={handleCreate}
        style={{
          display: "flex",
          gap: 12,
          marginTop: 24,
          marginBottom: 32,
        }}
      >
        <input
          type="text"
          value={newName}
          onChange={(event) => setNewName(event.target.value)}
          placeholder="Neues Fach, z. B. Web Engineering 2"
          maxLength={100}
          required
          style={{
            flex: 1,
            minWidth: 0,
            padding: 10,
          }}
        />

        <button type="submit" disabled={saving}>
          {saving ? "Speichert..." : "Fach hinzufügen"}
        </button>
      </form>

      {/* Fehlermeldungen bei API-Problemen anzeigen. */}
      {error && (
        <p role="alert" style={{ color: "red" }}>
          {error}
        </p>
      )}

      <h2>Meine Fächer</h2>

      {loading ? (
        <p>Fächer werden geladen...</p>
      ) : subjects.length === 0 ? (
        <p>Noch keine Studienfächer vorhanden.</p>
      ) : (
        <ul
          style={{
            listStyle: "none",
            padding: 0,
          }}
        >
          {subjects.map((subject) => (
            <li
              key={subject.id}
              style={{
                padding: 15,
                marginBottom: 12,
                border: "1px solid #ccc",
                borderRadius: 8,
              }}
            >
              {/* Fachname und Aktionsbuttons. */}
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  flexWrap: "wrap",
                  gap: 12,
                }}
              >
                <strong>{subject.name}</strong>

                <div
                  style={{
                    display: "flex",
                    flexWrap: "wrap",
                    gap: 8,
                  }}
                >
                  {/* Dokumentverwaltung dieses Fachs öffnen oder schließen. */}
                  <button
                    type="button"
                    onClick={() => toggleDocuments(subject.id)}
                  >
                    {selectedSubjectId === subject.id
                      ? "Schließen"
                      : "PDFs"}
                  </button>

                  {/* Studienfach umbenennen. */}
                  <button
                    type="button"
                    onClick={() => void handleRename(subject)}
                  >
                    Umbenennen
                  </button>

                  {/* Studienfach inklusive PDFs löschen. */}
                  <button
                    type="button"
                    onClick={() => void handleDelete(subject)}
                  >
                    Löschen
                  </button>
                </div>
              </div>

              {/* PDF-Verwaltung nur beim ausgewählten Fach anzeigen. */}
              {selectedSubjectId === subject.id && (
                <DocumentsSection
                  key={subject.id}
                  subjectId={subject.id}
                  token={token}
                />
              )}
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
