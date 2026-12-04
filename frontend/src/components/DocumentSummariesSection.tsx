import {
  BookOpen,
  CheckCircle2,
  CircleAlert,
  Clock3,
  FileText,
  Loader2,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";

import MarkdownContent from "@/components/MarkdownContent";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { buttonVariants } from "@/components/ui/button-variants";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import {
  createDocumentSummary,
  DocumentNotFoundError,
  getDocuments,
  getDocumentSummary,
  regenerateDocumentSummary,
  type DocumentSummary,
  type StudyDocument,
} from "@/services/api";

interface DocumentSummariesSectionProps {
  subjectId: number;
  subjectName: string;
  token: string;
}

const statusLabels = {
  pending: "Wartet auf Verarbeitung",
  processing: "Wird verarbeitet",
  completed: "Bereit",
  failed: "Verarbeitung fehlgeschlagen",
};

export default function DocumentSummariesSection({
  subjectId,
  subjectName,
  token,
}: DocumentSummariesSectionProps) {
  const mountedRef = useRef(true);
  const selectedDocumentIdRef = useRef<number | null>(null);
  const requestIdRef = useRef(0);

  const [documents, setDocuments] = useState<StudyDocument[]>([]);
  const [selectedDocumentId, setSelectedDocumentId] = useState<number | null>(null);
  const [summary, setSummary] = useState<DocumentSummary | null>(null);
  const [loadingDocuments, setLoadingDocuments] = useState(true);
  const [loadingSummary, setLoadingSummary] = useState(false);
  const [actionDocumentId, setActionDocumentId] = useState<number | null>(null);
  const [regenerateTarget, setRegenerateTarget] = useState<StudyDocument | null>(null);
  const [error, setError] = useState("");

  const selectedDocument =
    documents.find((document) => document.id === selectedDocumentId) ?? null;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      requestIdRef.current += 1;
    };
  }, []);

  useEffect(() => {
    selectedDocumentIdRef.current = selectedDocumentId;
  }, [selectedDocumentId]);

  useEffect(() => {
    let active = true;

    getDocuments(subjectId, token)
      .then((data) => {
        if (!active) return;
        setDocuments(data);
        const firstDocumentId = data[0]?.id ?? null;
        selectedDocumentIdRef.current = firstDocumentId;
        setSelectedDocumentId(firstDocumentId);
        setLoadingSummary(firstDocumentId !== null);
      })
      .catch((loadError) => {
        if (active) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : "Dokumente konnten nicht geladen werden.",
          );
        }
      })
      .finally(() => {
        if (active) setLoadingDocuments(false);
      });

    return () => {
      active = false;
    };
  }, [subjectId, token]);

  useEffect(() => {
    if (selectedDocumentId === null) {
      return;
    }

    const requestId = ++requestIdRef.current;
    let active = true;

    getDocumentSummary(selectedDocumentId, token)
      .then((storedSummary) => {
        if (active && requestIdRef.current === requestId) {
          setSummary(storedSummary);
        }
      })
      .catch((loadError) => {
        if (!active || requestIdRef.current !== requestId) return;

        if (loadError instanceof DocumentNotFoundError) {
          // Wurde das ausgewählte PDF zwischenzeitlich gelöscht, die Liste
          // neu laden und niemals mit der veralteten ID weiterarbeiten.
          void getDocuments(subjectId, token)
            .then((updatedDocuments) => {
              if (!active || requestIdRef.current !== requestId) return;

              requestIdRef.current += 1;
              const nextDocumentId = updatedDocuments[0]?.id ?? null;
              setDocuments(updatedDocuments);
              selectedDocumentIdRef.current = nextDocumentId;
              setSelectedDocumentId(nextDocumentId);
              setSummary(null);
              setLoadingSummary(nextDocumentId !== null);
              setError("");
            })
            .catch((refreshError) => {
              if (active) {
                setError(
                  refreshError instanceof Error
                    ? refreshError.message
                    : "Dokumentliste konnte nicht aktualisiert werden.",
                );
              }
            });
          return;
        }

        setError(
          loadError instanceof Error
            ? loadError.message
            : "Zusammenfassung konnte nicht geladen werden.",
        );
      })
      .finally(() => {
        if (active && requestIdRef.current === requestId) {
          setLoadingSummary(false);
        }
      });

    return () => {
      active = false;
    };
  }, [selectedDocumentId, subjectId, token]);

  function selectDocument(documentId: number) {
    if (documentId === selectedDocumentId) return;

    requestIdRef.current += 1;
    selectedDocumentIdRef.current = documentId;
    setSelectedDocumentId(documentId);
    setSummary(null);
    setLoadingSummary(true);
    setError("");
  }

  async function generateSummary(document: StudyDocument, regenerate: boolean) {
    if (actionDocumentId !== null) return;

    const targetDocumentId = document.id;
    const requestId = ++requestIdRef.current;
    setActionDocumentId(targetDocumentId);
    setLoadingSummary(false);
    setError("");

    try {
      const result = regenerate
        ? await regenerateDocumentSummary(targetDocumentId, token)
        : await createDocumentSummary(targetDocumentId, token);

      if (
        mountedRef.current &&
        requestIdRef.current === requestId &&
        selectedDocumentIdRef.current === targetDocumentId
      ) {
        setSummary(result);
      }
    } catch (actionError) {
      if (
        mountedRef.current &&
        requestIdRef.current === requestId &&
        selectedDocumentIdRef.current === targetDocumentId
      ) {
        setError(
          actionError instanceof Error
            ? actionError.message
            : "Zusammenfassung konnte nicht erstellt werden.",
        );
      }
    } finally {
      if (mountedRef.current) {
        setActionDocumentId(null);
        setRegenerateTarget(null);
      }
    }
  }

  const isGenerating =
    selectedDocument !== null && actionDocumentId === selectedDocument.id;

  return (
    <section
      aria-labelledby={`summaries-heading-${subjectId}`}
      className="overflow-hidden rounded-xl border bg-white shadow-sm"
    >
      <header className="border-b px-4 py-4 sm:px-5">
        <div className="flex items-start gap-3">
          <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-blue-100 text-blue-700">
            <BookOpen className="size-5" aria-hidden="true" />
          </span>
          <div>
            <h4 id={`summaries-heading-${subjectId}`} className="font-semibold text-slate-950">
              KI-Zusammenfassungen
            </h4>
            <p className="mt-1 text-sm text-slate-500">
              Einzelne Vorlesungs-PDFs aus {subjectName} zusammenfassen und wiederverwenden.
            </p>
          </div>
        </div>
      </header>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 border-b border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
        >
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {error}
        </div>
      )}

      <div className="grid min-h-[38rem] lg:grid-cols-[19rem_minmax(0,1fr)]">
        <aside className="border-b bg-slate-50 lg:border-b-0 lg:border-r">
          <div className="border-b px-4 py-3">
            <p className="text-sm font-semibold text-slate-800">PDF auswählen</p>
            <p className="mt-0.5 text-xs text-slate-500">{documents.length} Unterlagen</p>
          </div>

          <div className="max-h-80 overflow-y-auto p-2 lg:max-h-[42rem]">
            {loadingDocuments ? (
              <div className="space-y-2 p-2" aria-label="Dokumente werden geladen">
                {[0, 1, 2].map((item) => (
                  <div key={item} className="h-16 animate-pulse rounded-lg bg-slate-200" />
                ))}
              </div>
            ) : documents.length === 0 ? (
              <div className="px-4 py-10 text-center">
                <FileText className="mx-auto size-6 text-slate-400" aria-hidden="true" />
                <p className="mt-3 text-sm font-medium text-slate-700">Keine PDFs vorhanden</p>
                <p className="mt-1 text-xs leading-5 text-slate-500">
                  Lade zuerst im Tab „Unterlagen“ eine PDF hoch.
                </p>
              </div>
            ) : (
              <ul className="space-y-1">
                {documents.map((document) => {
                  const isSelected = document.id === selectedDocumentId;
                  const isProcessing = document.processing_status === "processing";

                  return (
                    <li key={document.id}>
                      <button
                        type="button"
                        onClick={() => selectDocument(document.id)}
                        className={cn(
                          "w-full rounded-lg px-3 py-2.5 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500",
                          isSelected
                            ? "bg-blue-100 text-blue-950"
                            : "text-slate-700 hover:bg-slate-100",
                        )}
                        aria-pressed={isSelected}
                      >
                        <span className="block truncate text-sm font-semibold" title={document.filename}>
                          {document.filename}
                        </span>
                        <span
                          className={cn(
                            "mt-1 flex items-center gap-1.5 text-xs",
                            document.processing_status === "completed"
                              ? "text-emerald-700"
                              : document.processing_status === "failed"
                                ? "text-red-600"
                                : "text-slate-500",
                          )}
                        >
                          {isProcessing ? (
                            <Loader2 className="size-3 animate-spin" aria-hidden="true" />
                          ) : document.processing_status === "completed" ? (
                            <CheckCircle2 className="size-3" aria-hidden="true" />
                          ) : document.processing_status === "failed" ? (
                            <CircleAlert className="size-3" aria-hidden="true" />
                          ) : (
                            <Clock3 className="size-3" aria-hidden="true" />
                          )}
                          {statusLabels[document.processing_status]}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </aside>

        <div className="min-w-0 bg-slate-50/60">
          {selectedDocument === null ? (
            <div className="grid min-h-[34rem] place-items-center px-6 py-12 text-center">
              <div className="max-w-sm">
                <FileText className="mx-auto size-8 text-slate-400" aria-hidden="true" />
                <p className="mt-4 font-semibold text-slate-800">Wähle eine PDF aus</p>
                <p className="mt-2 text-sm leading-6 text-slate-500">
                  Danach kannst du eine gespeicherte Zusammenfassung öffnen oder neu erstellen.
                </p>
              </div>
            </div>
          ) : loadingSummary ? (
            <div className="grid min-h-[34rem] place-items-center" role="status">
              <div className="text-center text-sm text-slate-600">
                <Loader2 className="mx-auto mb-3 size-6 animate-spin text-blue-600" aria-hidden="true" />
                Gespeicherte Zusammenfassung wird geladen …
              </div>
            </div>
          ) : summary ? (
            <article>
              <header className="flex flex-col gap-3 border-b bg-white px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
                <div className="min-w-0">
                  <p className="truncate font-semibold text-slate-950">{summary.filename}</p>
                  <p className="mt-1 text-xs text-slate-500">Dauerhaft gespeicherte Lernzusammenfassung</p>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setRegenerateTarget(selectedDocument)}
                  disabled={
                    actionDocumentId !== null ||
                    selectedDocument.processing_status !== "completed"
                  }
                >
                  {isGenerating ? (
                    <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                  ) : (
                    <RefreshCw className="size-4" aria-hidden="true" />
                  )}
                  Neu generieren
                </Button>
              </header>

              <div className="px-4 py-6 sm:px-6 lg:px-8">
                <MarkdownContent
                  content={summary.summary}
                  className="mx-auto max-w-4xl text-base text-slate-800"
                />

                {summary.sources.length > 0 && (
                  <footer className="mx-auto mt-8 max-w-4xl border-t pt-5">
                    <p className="flex items-center gap-2 text-sm font-semibold text-slate-700">
                      <BookOpen className="size-4 text-blue-600" aria-hidden="true" />
                      Berücksichtigte Seiten
                    </p>
                    <div className="mt-3 flex flex-wrap gap-2">
                      {summary.sources.map((source) => (
                        <span
                          key={source.page}
                          className="rounded-full border border-blue-200 bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-700"
                        >
                          Seite {source.page}
                        </span>
                      ))}
                    </div>
                  </footer>
                )}
              </div>
            </article>
          ) : (
            <div className="grid min-h-[34rem] place-items-center px-6 py-12 text-center">
              <div className="max-w-md">
                <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-blue-100 text-blue-700">
                  <Sparkles className="size-6" aria-hidden="true" />
                </span>
                <h5 className="mt-5 text-lg font-semibold text-slate-950">
                  Noch keine Zusammenfassung
                </h5>
                {selectedDocument.processing_status === "completed" ? (
                  <>
                    <p className="mt-2 text-sm leading-6 text-slate-600">
                      StudyAI berücksichtigt alle verarbeiteten Textabschnitte dieser PDF.
                    </p>
                    <Button
                      className="mt-5"
                      onClick={() => void generateSummary(selectedDocument, false)}
                      disabled={actionDocumentId !== null}
                    >
                      {isGenerating ? (
                        <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                      ) : (
                        <Sparkles className="size-4" aria-hidden="true" />
                      )}
                      {isGenerating ? "Wird erstellt …" : "Zusammenfassung erstellen"}
                    </Button>
                  </>
                ) : (
                  <p className="mt-2 text-sm leading-6 text-slate-600">
                    Diese PDF kann erst nach erfolgreicher Verarbeitung zusammengefasst werden.
                    Aktueller Status: {statusLabels[selectedDocument.processing_status]}.
                  </p>
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      <AlertDialog
        open={regenerateTarget !== null}
        onOpenChange={(open) => !open && actionDocumentId === null && setRegenerateTarget(null)}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Zusammenfassung neu generieren?</AlertDialogTitle>
            <AlertDialogDescription>
              Die bisherige Zusammenfassung von „{regenerateTarget?.filename}“ wird nach einer
              erfolgreichen Neuerstellung ersetzt. Dadurch wird ein neuer Gemini-Aufruf ausgelöst.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel
              className={buttonVariants({ variant: "outline" })}
              disabled={actionDocumentId !== null}
            >
              Abbrechen
            </AlertDialogCancel>
            <AlertDialogAction
              onClick={(event) => {
                event.preventDefault();
                if (regenerateTarget) void generateSummary(regenerateTarget, true);
              }}
              disabled={actionDocumentId !== null}
            >
              {actionDocumentId !== null && (
                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
              )}
              Neu generieren
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}
