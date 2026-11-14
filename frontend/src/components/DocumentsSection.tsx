
import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import {
  getDocuments,
  uploadDocument,
  deleteDocument,
  type StudyDocument,
} from "../services/api";

// Die Komponente erhält die ID des ausgewählten Studienfachs.
interface DocumentsSectionProps {
  subjectId: number;
  token: string;
}

export default function DocumentsSection({
  subjectId,
  token,
}: DocumentsSectionProps) {
  // Dokumentliste des ausgewählten Studienfachs.
  const [documents, setDocuments] = useState<StudyDocument[]>([]);

  // Ausgewählte PDF-Datei für den Upload.
  const [selectedFile, setSelectedFile] = useState<File | null>(null);

  // Lade- und Fehlerzustände für die Benutzeroberfläche.
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");

  // Dokumente vom Backend abrufen.
  useEffect(() => {
    let active = true;

    setLoading(true);
    setError("");
    setSelectedFile(null);

    getDocuments(subjectId, token)
      .then((data) => {
        if (active) setDocuments(data);
      })
      .catch((err) => {
        if (active) {
          setError(
            err instanceof Error ? err.message : "Dokumente konnten nicht geladen werden."
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    // Verhindert veraltete Updates beim Wechsel des Studienfachs.
    return () => {
      active = false;
    };
  }, [subjectId]);

  // Gewählte Datei aus dem Eingabefeld übernehmen.
  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    setSelectedFile(event.target.files?.[0] ?? null);
  }

  // PDF hochladen und danach die Dokumentliste aktualisieren.
  async function handleUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    // Formularreferenz vor den asynchronen API-Aufrufen speichern.
    const form = event.currentTarget;

    if (!selectedFile || uploading) return;

    try {
      setUploading(true);
      setError("");

      await uploadDocument(subjectId, selectedFile, token);

      // Die aktualisierte Dokumentliste vom Backend laden.
      const updatedDocuments = await getDocuments(subjectId, token);
      setDocuments(updatedDocuments);
      setSelectedFile(null);

      // Dateiauswahl zurücksetzen.
      form.reset();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload fehlgeschlagen.");
    } finally {
      setUploading(false);
    }
  }

  // PDF nach Bestätigung löschen.
  async function handleDelete(document: StudyDocument) {
    const confirmed = window.confirm(
      `PDF "${document.filename}" wirklich löschen?`
    );

    if (!confirmed) return;

    try {
      setError("");

      await deleteDocument(document.id, token);

      // Gelöschtes Dokument aus der angezeigten Liste entfernen.
      setDocuments((current) =>
        current.filter((item) => item.id !== document.id)
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Löschen fehlgeschlagen.");
    }
  }

  return (
    <section style={{ marginTop: 16, padding: 16, border: "1px solid #ddd", borderRadius: 8 }}>
      <h3>Vorlesungsunterlagen (PDF)</h3>

      {/* Uploadformular für die ausgewählte PDF. */}
      <form onSubmit={handleUpload}>
        <input
          type="file"
          accept=".pdf,application/pdf"
          onChange={handleFileChange}
          required
        />

        <button
          type="submit"
          disabled={!selectedFile || uploading}
          style={{ marginLeft: 10 }}
        >
          {uploading ? "Lädt hoch..." : "PDF hochladen"}
        </button>
      </form>

      {/* API-Fehler sichtbar anzeigen. */}
      {error && <p role="alert" style={{ color: "red" }}>{error}</p>}

      {loading ? (
        <p>Dokumente werden geladen...</p>
      ) : documents.length === 0 ? (
        <p>Für dieses Fach wurden noch keine PDFs hochgeladen.</p>
      ) : (
        <ul>
          {documents.map((document) => (
            <li key={document.id} style={{ marginTop: 12 }}>
              <span>
                {document.filename} ({(document.file_size / 1024).toFixed(1)} KB)
              </span>

              <button
                type="button"
                onClick={() => void handleDelete(document)}
                style={{ marginLeft: 12 }}
              >
                Löschen
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
