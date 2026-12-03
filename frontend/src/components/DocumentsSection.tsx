import {
  CircleAlert,
  CheckCircle2,
  Clock3,
  FileText,
  Loader2,
  Trash2,
  UploadCloud,
  X,
} from "lucide-react";
import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type FormEvent,
} from "react";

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
  deleteDocument,
  getDocuments,
  uploadDocument,
  type DocumentProcessingStatus,
  type StudyDocument,
} from "@/services/api";

interface DocumentsSectionProps {
  subjectId: number;
  subjectName: string;
  token: string;
}

const MAX_FILE_SIZE = 20 * 1024 * 1024;
const POLLING_INTERVAL_MS = 3000;

const processingStatusConfig = {
  pending: {
    label: "Wartet",
    icon: Clock3,
    className: "border-amber-200 bg-amber-50 text-amber-700",
  },
  processing: {
    label: "Wird verarbeitet",
    icon: Loader2,
    className: "border-blue-200 bg-blue-50 text-blue-700",
  },
  completed: {
    label: "Bereit für KI-Chat",
    icon: CheckCircle2,
    className: "border-emerald-200 bg-emerald-50 text-emerald-700",
  },
  failed: {
    label: "Verarbeitung fehlgeschlagen",
    icon: CircleAlert,
    className: "border-red-200 bg-red-50 text-red-700",
  },
} satisfies Record<
  DocumentProcessingStatus,
  { label: string; icon: typeof Clock3; className: string }
>;

function formatFileSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatUploadDate(date: string) {
  return new Intl.DateTimeFormat("de-DE", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  }).format(new Date(date));
}

function ProcessingStatus({ status }: { status: DocumentProcessingStatus }) {
  const config = processingStatusConfig[status];
  const Icon = config.icon;

  return (
    <span
      role="status"
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-sm font-medium",
        config.className,
      )}
    >
      <Icon
        className={cn("size-3.5", status === "processing" && "animate-spin")}
        aria-hidden="true"
      />
      {config.label}
    </span>
  );
}

export default function DocumentsSection({ subjectId, subjectName, token }: DocumentsSectionProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [documents, setDocuments] = useState<StudyDocument[]>([]);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<StudyDocument | null>(null);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [error, setError] = useState("");
  const [pollingError, setPollingError] = useState("");
  const [success, setSuccess] = useState("");

  const hasActiveProcessing = documents.some(
    ({ processing_status }) =>
      processing_status === "pending" || processing_status === "processing",
  );

  useEffect(() => {
    let active = true;

    getDocuments(subjectId, token)
      .then((data) => {
        if (active) {
          setDocuments(data);
          setError("");
          setPollingError("");
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Dokumente konnten nicht geladen werden.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [subjectId, token]);

  useEffect(() => {
    if (!hasActiveProcessing) return;

    let active = true;
    let requestInFlight = false;

    // Nur solange mindestens eine PDF verarbeitet wird, den bestehenden
    // Listen-Endpunkt abfragen. Ein langsamer Request wird nicht überholt.
    const intervalId = window.setInterval(async () => {
      if (requestInFlight) return;
      requestInFlight = true;

      try {
        const updatedDocuments = await getDocuments(subjectId, token);

        if (active) {
          setDocuments(updatedDocuments);
          setPollingError("");
        }
      } catch {
        if (active) {
          setPollingError(
            "Der Verarbeitungsstatus konnte nicht aktualisiert werden. Der nächste Versuch erfolgt automatisch.",
          );
        }
      } finally {
        requestInFlight = false;
      }
    }, POLLING_INTERVAL_MS);

    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, [hasActiveProcessing, subjectId, token]);

  function selectFile(file: File | null) {
    setSuccess("");

    if (!file) {
      setSelectedFile(null);
      return true;
    }

    const isPdf = file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");

    if (!isPdf) {
      setSelectedFile(null);
      setError("Bitte wähle eine PDF-Datei aus.");
      return false;
    }

    if (file.size > MAX_FILE_SIZE) {
      setSelectedFile(null);
      setError("Die PDF darf maximal 20 MB groß sein.");
      return false;
    }

    setError("");
    setSelectedFile(file);
    return true;
  }

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const isValid = selectFile(event.target.files?.[0] ?? null);
    if (!isValid) event.currentTarget.value = "";
  }

  function handleDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    setDragActive(false);
    const file = event.dataTransfer.files?.[0] ?? null;
    selectFile(file);
  }

  function clearSelectedFile() {
    setSelectedFile(null);
    setSuccess("");
    if (fileInputRef.current) fileInputRef.current.value = "";
  }

  async function handleUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedFile || uploading) return;

    try {
      setUploading(true);
      setError("");
      setSuccess("");
      const filename = selectedFile.name;

      await uploadDocument(subjectId, selectedFile, token);
      const updatedDocuments = await getDocuments(subjectId, token);
      setDocuments(updatedDocuments);
      setPollingError("");
      clearSelectedFile();
      setSuccess(`„${filename}“ wurde erfolgreich hochgeladen.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload fehlgeschlagen.");
    } finally {
      setUploading(false);
    }
  }

  async function handleDelete() {
    if (!deleteTarget || deleting) return;

    try {
      setDeleting(true);
      setError("");
      setSuccess("");
      await deleteDocument(deleteTarget.id, token);
      setDocuments((current) => current.filter((item) => item.id !== deleteTarget.id));
      setPollingError("");
      setSuccess(`„${deleteTarget.filename}“ wurde gelöscht.`);
      setDeleteTarget(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Löschen fehlgeschlagen.");
    } finally {
      setDeleting(false);
    }
  }

  return (
    <section aria-labelledby={`documents-heading-${subjectId}`}>
      <div className="mb-5">
        <h4 id={`documents-heading-${subjectId}`} className="font-semibold text-slate-950">
          Unterlagen für {subjectName}
        </h4>
        <p className="mt-1 text-sm text-slate-500">PDF-Dateien bis maximal 20 MB</p>
      </div>

      <form onSubmit={handleUpload} className="rounded-xl border bg-white p-4 sm:p-5">
        <label
          htmlFor={`pdf-upload-${subjectId}`}
          onDragEnter={(event) => {
            event.preventDefault();
            setDragActive(true);
          }}
          onDragOver={(event) => event.preventDefault()}
          onDragLeave={() => setDragActive(false)}
          onDrop={handleDrop}
          className={cn(
            "flex min-h-36 cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-4 py-6 text-center transition-colors focus-within:border-blue-500 focus-within:ring-2 focus-within:ring-blue-200",
            dragActive ? "border-blue-500 bg-blue-50" : "border-slate-300 bg-slate-50/70 hover:border-blue-400 hover:bg-blue-50/50",
          )}
        >
          <input
            ref={fileInputRef}
            id={`pdf-upload-${subjectId}`}
            type="file"
            accept=".pdf,application/pdf"
            onChange={handleFileChange}
            className="sr-only"
            disabled={uploading}
          />
          <span className="grid size-11 place-items-center rounded-xl bg-blue-100 text-blue-700">
            <UploadCloud className="size-5" aria-hidden="true" />
          </span>
          <span className="mt-3 text-sm font-semibold text-slate-800">
            PDF auswählen <span className="font-normal text-slate-500">oder hier ablegen</span>
          </span>
          <span className="mt-1 text-xs text-slate-500">Nur PDF · maximal 20 MB</span>
        </label>

        {selectedFile && (
          <div className="mt-4 flex items-center gap-3 rounded-lg border border-blue-100 bg-blue-50 p-3">
            <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-white text-blue-600 shadow-sm">
              <FileText className="size-4" aria-hidden="true" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-slate-900">{selectedFile.name}</p>
              <p className="text-xs text-slate-500">{formatFileSize(selectedFile.size)}</p>
            </div>
            <Button
              variant="ghost"
              size="icon-sm"
              onClick={clearSelectedFile}
              disabled={uploading}
              aria-label="Ausgewählte Datei entfernen"
            >
              <X className="size-4" aria-hidden="true" />
            </Button>
          </div>
        )}

        <Button type="submit" className="mt-4 w-full sm:w-auto" disabled={!selectedFile || uploading}>
          {uploading ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <UploadCloud className="size-4" aria-hidden="true" />}
          {uploading ? "PDF wird hochgeladen …" : "PDF hochladen"}
        </Button>
      </form>

      <div aria-live="polite">
        {error && (
          <div role="alert" className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700">
            {error}
          </div>
        )}
        {success && (
          <div className="mt-4 flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-3 text-sm text-emerald-700">
            <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
            {success}
          </div>
        )}
        {pollingError && (
          <div className="mt-4 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-3 text-sm text-amber-800">
            <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            {pollingError}
          </div>
        )}
      </div>

      <div className="mt-6">
        <div className="mb-3 flex items-center justify-between">
          <h5 className="text-sm font-semibold text-slate-800">Hochgeladene Dokumente</h5>
          {!loading && (
            <span className="rounded-full bg-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-600">
              {documents.length}
            </span>
          )}
        </div>

        {loading ? (
          <div className="space-y-2" aria-label="Dokumente werden geladen">
            {[0, 1].map((item) => (
              <div key={item} className="flex animate-pulse items-center gap-3 rounded-lg border bg-white p-3.5">
                <div className="size-10 rounded-lg bg-slate-200" />
                <div className="flex-1">
                  <div className="h-4 w-1/2 rounded bg-slate-200" />
                  <div className="mt-2 h-3 w-1/4 rounded bg-slate-100" />
                </div>
              </div>
            ))}
          </div>
        ) : documents.length === 0 ? (
          <div className="rounded-xl border border-dashed bg-white px-5 py-8 text-center">
            <FileText className="mx-auto size-6 text-slate-400" aria-hidden="true" />
            <p className="mt-3 text-sm font-medium text-slate-700">Noch keine PDFs vorhanden</p>
            <p className="mt-1 text-xs text-slate-500">Lade oben deine erste Vorlesungsunterlage hoch.</p>
          </div>
        ) : (
          <ul className="space-y-2">
            {documents.map((document) => (
              <li key={document.id} className="flex items-center gap-3 rounded-lg border bg-white p-3.5 shadow-sm">
                <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-red-50 text-red-600">
                  <FileText className="size-5" aria-hidden="true" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-slate-900" title={document.filename}>
                    {document.filename}
                  </p>
                  <p className="mt-0.5 text-xs text-slate-500">
                    {formatFileSize(document.file_size)} · {formatUploadDate(document.uploaded_at)}
                  </p>
                  <div className="mt-2">
                    <ProcessingStatus status={document.processing_status} />
                  </div>
                </div>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  onClick={() => setDeleteTarget(document)}
                  className="shrink-0 hover:bg-red-50 hover:text-red-600"
                  aria-label={`${document.filename} löschen`}
                >
                  <Trash2 className="size-4" aria-hidden="true" />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <AlertDialog open={deleteTarget !== null} onOpenChange={(open) => !open && !deleting && setDeleteTarget(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>PDF wirklich löschen?</AlertDialogTitle>
            <AlertDialogDescription>
              „{deleteTarget?.filename}“ wird dauerhaft aus diesem Studienfach entfernt. Diese Aktion kann nicht rückgängig gemacht werden.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className={buttonVariants({ variant: "outline" })} disabled={deleting}>
              Abbrechen
            </AlertDialogCancel>
            <AlertDialogAction
              className={buttonVariants({ variant: "destructive" })}
              onClick={(event) => {
                event.preventDefault();
                void handleDelete();
              }}
              disabled={deleting}
            >
              {deleting && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
              PDF löschen
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}
