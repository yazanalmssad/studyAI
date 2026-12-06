import {
  BookOpen,
  BrainCircuit,
  ClipboardCheck,
  ChevronDown,
  ChevronUp,
  FileText,
  FolderOpen,
  LayoutDashboard,
  Loader2,
  MessageSquareText,
  NotebookTabs,
  Pencil,
  Plus,
  Sparkles,
  Trash2,
} from "lucide-react";
import { lazy, Suspense, useEffect, useState, type FormEvent } from "react";

import DocumentsSection from "@/components/DocumentsSection";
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
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";
import {
  createSubject,
  deleteSubject,
  getSubjects,
  updateSubject,
  type Subject,
} from "@/services/api";

interface SubjectsPageProps {
  token: string;
}

const ChatSection = lazy(() => import("@/components/ChatSection"));
const DocumentSummariesSection = lazy(
  () => import("@/components/DocumentSummariesSection"),
);
const FlashcardsSection = lazy(() => import("@/components/FlashcardsSection"));
const ExamSection = lazy(() => import("@/components/ExamSection"));

export default function SubjectsPage({ token }: SubjectsPageProps) {
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [newName, setNewName] = useState("");
  const [selectedSubjectId, setSelectedSubjectId] = useState<number | null>(null);
  const [activeSubjectView, setActiveSubjectView] = useState<
    "documents" | "chat" | "summaries" | "flashcards" | "exams"
  >("documents");
  const [renameTarget, setRenameTarget] = useState<Subject | null>(null);
  const [renameName, setRenameName] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<Subject | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [actionSubjectId, setActionSubjectId] = useState<number | null>(null);
  const [error, setError] = useState("");

  async function loadSubjects() {
    try {
      const data = await getSubjects(token);
      setSubjects(data);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unbekannter Fehler");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;

    getSubjects(token)
      .then((data) => {
        if (active) {
          setSubjects(data);
          setError("");
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Unbekannter Fehler");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [token]);

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = newName.trim();
    if (!name || saving) return;

    try {
      setSaving(true);
      setError("");
      await createSubject(name, token);
      setNewName("");
      await loadSubjects();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Fach konnte nicht erstellt werden.");
    } finally {
      setSaving(false);
    }
  }

  function openRenameDialog(subject: Subject) {
    setRenameTarget(subject);
    setRenameName(subject.name);
  }

  function toggleSubject(subjectId: number) {
    if (selectedSubjectId === subjectId) {
      setSelectedSubjectId(null);
      return;
    }

    setSelectedSubjectId(subjectId);
    setActiveSubjectView("documents");
  }

  async function handleRename(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = renameName.trim();
    if (!renameTarget || !name || name === renameTarget.name || actionSubjectId !== null) return;

    try {
      setActionSubjectId(renameTarget.id);
      setError("");
      await updateSubject(renameTarget.id, name, token);
      await loadSubjects();
      setRenameTarget(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Umbenennen fehlgeschlagen.");
    } finally {
      setActionSubjectId(null);
    }
  }

  async function handleDelete() {
    if (!deleteTarget || actionSubjectId !== null) return;

    try {
      setActionSubjectId(deleteTarget.id);
      setError("");
      await deleteSubject(deleteTarget.id, token);

      if (selectedSubjectId === deleteTarget.id) {
        setSelectedSubjectId(null);
      }

      await loadSubjects();
      setDeleteTarget(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Löschen fehlgeschlagen.");
    } finally {
      setActionSubjectId(null);
    }
  }

  return (
    <main className="mx-auto w-full max-w-7xl px-4 py-8 sm:px-6 sm:py-10 lg:px-8">
      <section className="mb-8 flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
        <div className="max-w-2xl">
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-blue-600">
            <LayoutDashboard className="size-4" aria-hidden="true" />
            Dashboard
          </div>
          <h1 className="text-3xl font-bold tracking-tight text-slate-950 sm:text-4xl">
            Deine Studienfächer
          </h1>
          <p className="mt-3 text-base leading-7 text-slate-600 sm:text-lg">
            Organisiere deine Fächer und verwalte alle Vorlesungsunterlagen an einem Ort.
          </p>
        </div>

        <div className="flex w-full gap-3 sm:w-auto">
          <Card className="flex-1 border-blue-100 bg-blue-50/70 shadow-none sm:min-w-40">
            <CardContent className="flex items-center gap-3 p-4">
              <span className="grid size-10 place-items-center rounded-lg bg-blue-100 text-blue-700">
                <BookOpen className="size-5" aria-hidden="true" />
              </span>
              <div>
                <p className="text-2xl font-bold text-slate-950">{subjects.length}</p>
                <p className="text-xs font-medium text-slate-500">
                  {subjects.length === 1 ? "Studienfach" : "Studienfächer"}
                </p>
              </div>
            </CardContent>
          </Card>
        </div>
      </section>

      <Card className="mb-10 overflow-hidden border-slate-200 shadow-sm">
        <CardContent className="p-5 sm:p-6">
          <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex items-start gap-3">
              <span className="mt-0.5 grid size-10 shrink-0 place-items-center rounded-xl bg-blue-600 text-white">
                <Plus className="size-5" aria-hidden="true" />
              </span>
              <div>
                <h2 className="font-semibold text-slate-950">Neues Studienfach</h2>
                <p className="mt-1 text-sm text-slate-500">Lege ein Fach für deine Unterlagen an.</p>
              </div>
            </div>

            <form onSubmit={handleCreate} className="flex w-full flex-col gap-3 sm:flex-row lg:max-w-xl">
              <Label htmlFor="new-subject" className="sr-only">Name des neuen Studienfachs</Label>
              <Input
                id="new-subject"
                type="text"
                value={newName}
                onChange={(event) => setNewName(event.target.value)}
                placeholder="z. B. Web Engineering 2"
                maxLength={100}
                className="flex-1"
                required
              />
              <Button type="submit" className="sm:shrink-0" disabled={saving || !newName.trim()}>
                {saving ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <Plus className="size-4" aria-hidden="true" />}
                {saving ? "Wird erstellt …" : "Fach hinzufügen"}
              </Button>
            </form>
          </div>
        </CardContent>
      </Card>

      {error && (
        <div role="alert" className="mb-6 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      <section aria-labelledby="subjects-heading">
        <div className="mb-5 flex items-center justify-between gap-4">
          <div>
            <h2 id="subjects-heading" className="text-xl font-bold tracking-tight text-slate-950">Meine Fächer</h2>
            <p className="mt-1 text-sm text-slate-500">Wähle ein Fach, um Unterlagen und KI-Chats zu verwalten.</p>
          </div>
        </div>

        {loading ? (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" aria-label="Fächer werden geladen">
            {[0, 1, 2].map((item) => (
              <div key={item} className="h-48 animate-pulse rounded-xl border bg-white p-5">
                <div className="size-11 rounded-xl bg-slate-200" />
                <div className="mt-5 h-5 w-2/3 rounded bg-slate-200" />
                <div className="mt-3 h-4 w-1/2 rounded bg-slate-100" />
              </div>
            ))}
          </div>
        ) : subjects.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-300 bg-white px-6 py-14 text-center">
            <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-blue-50 text-blue-600">
              <Sparkles className="size-6" aria-hidden="true" />
            </span>
            <h3 className="mt-5 text-lg font-semibold text-slate-950">Dein Lernbereich ist bereit</h3>
            <p className="mx-auto mt-2 max-w-md text-sm leading-6 text-slate-500">
              Erstelle oben dein erstes Studienfach und füge anschließend deine Vorlesungsunterlagen hinzu.
            </p>
          </div>
        ) : (
          <div className="grid items-start gap-4 md:grid-cols-2 xl:grid-cols-3">
            {subjects.map((subject) => {
              const isSelected = selectedSubjectId === subject.id;
              const isWorking = actionSubjectId === subject.id;

              return (
                <article
                  key={subject.id}
                  className={cn(
                    "overflow-hidden rounded-xl border bg-white shadow-sm transition-shadow hover:shadow-md",
                    isSelected && "border-blue-300 ring-2 ring-blue-100 md:col-span-2 xl:col-span-3",
                  )}
                >
                  <div className="p-5">
                    <div className="flex items-start justify-between gap-4">
                      <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-blue-50 text-blue-600">
                        <FolderOpen className="size-5" aria-hidden="true" />
                      </span>
                      <div className="flex items-center gap-1">
                        <Button
                          variant="ghost"
                          size="icon-sm"
                          onClick={() => openRenameDialog(subject)}
                          disabled={isWorking}
                          aria-label={`${subject.name} umbenennen`}
                        >
                          <Pencil className="size-4" aria-hidden="true" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon-sm"
                          onClick={() => setDeleteTarget(subject)}
                          disabled={isWorking}
                          className="hover:bg-red-50 hover:text-red-600"
                          aria-label={`${subject.name} löschen`}
                        >
                          <Trash2 className="size-4" aria-hidden="true" />
                        </Button>
                      </div>
                    </div>

                    <h3 className="mt-5 break-words text-lg font-semibold text-slate-950">{subject.name}</h3>
                    <p className="mt-1 text-sm text-slate-500">PDF-Unterlagen und Lernmaterialien</p>

                    <Button
                      variant={isSelected ? "secondary" : "outline"}
                      className="mt-5 w-full"
                      onClick={() => toggleSubject(subject.id)}
                      aria-expanded={isSelected}
                      aria-controls={`subject-content-${subject.id}`}
                    >
                      <BookOpen className="size-4" aria-hidden="true" />
                      {isSelected ? "Fachbereich schließen" : "Fachbereich öffnen"}
                      {isSelected ? <ChevronUp className="ml-auto size-4" aria-hidden="true" /> : <ChevronDown className="ml-auto size-4" aria-hidden="true" />}
                    </Button>
                  </div>

                  {isSelected && (
                    <div id={`subject-content-${subject.id}`} className="border-t bg-slate-50/70 p-4 sm:p-5">
                      <div
                        role="tablist"
                        aria-label={`Bereiche für ${subject.name}`}
                        className="mb-5 grid w-full grid-cols-5 rounded-xl border bg-white p-1 lg:w-fit lg:min-w-[50rem]"
                      >
                        <button
                          type="button"
                          role="tab"
                          aria-selected={activeSubjectView === "documents"}
                          onClick={() => setActiveSubjectView("documents")}
                          className={cn(
                            "flex min-w-0 items-center justify-center gap-1.5 rounded-lg px-2 py-2.5 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 sm:gap-2 sm:px-4",
                            activeSubjectView === "documents"
                              ? "bg-blue-600 text-white shadow-sm"
                              : "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
                          )}
                        >
                          <FileText className="size-4" aria-hidden="true" />
                          <span className="hidden sm:inline">Unterlagen</span>
                          <span className="sm:hidden">PDFs</span>
                        </button>
                        <button
                          type="button"
                          role="tab"
                          aria-selected={activeSubjectView === "chat"}
                          onClick={() => setActiveSubjectView("chat")}
                          className={cn(
                            "flex min-w-0 items-center justify-center gap-1.5 rounded-lg px-2 py-2.5 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 sm:gap-2 sm:px-4",
                            activeSubjectView === "chat"
                              ? "bg-blue-600 text-white shadow-sm"
                              : "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
                          )}
                        >
                          <MessageSquareText className="size-4" aria-hidden="true" />
                          <span className="hidden sm:inline">KI-Chat</span>
                          <span className="sm:hidden">Chat</span>
                        </button>
                        <button
                          type="button"
                          role="tab"
                          aria-selected={activeSubjectView === "summaries"}
                          onClick={() => setActiveSubjectView("summaries")}
                          className={cn(
                            "flex min-w-0 items-center justify-center gap-1.5 rounded-lg px-2 py-2.5 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 sm:gap-2 sm:px-4",
                            activeSubjectView === "summaries"
                              ? "bg-blue-600 text-white shadow-sm"
                              : "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
                          )}
                        >
                          <NotebookTabs className="size-4" aria-hidden="true" />
                          <span className="hidden sm:inline">Zusammenfassungen</span>
                          <span className="sm:hidden">Zus.</span>
                        </button>
                        <button
                          type="button"
                          role="tab"
                          aria-selected={activeSubjectView === "flashcards"}
                          onClick={() => setActiveSubjectView("flashcards")}
                          className={cn(
                            "flex min-w-0 items-center justify-center gap-1.5 rounded-lg px-2 py-2.5 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 sm:gap-2 sm:px-4",
                            activeSubjectView === "flashcards"
                              ? "bg-blue-600 text-white shadow-sm"
                              : "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
                          )}
                        >
                          <BrainCircuit className="size-4" aria-hidden="true" />
                          <span className="hidden sm:inline">Lernkarten</span>
                          <span className="sm:hidden">Karten</span>
                        </button>
                        <button
                          type="button"
                          role="tab"
                          aria-selected={activeSubjectView === "exams"}
                          onClick={() => setActiveSubjectView("exams")}
                          className={cn(
                            "flex min-w-0 items-center justify-center gap-1.5 rounded-lg px-2 py-2.5 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 sm:gap-2 sm:px-4",
                            activeSubjectView === "exams"
                              ? "bg-blue-600 text-white shadow-sm"
                              : "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
                          )}
                        >
                          <ClipboardCheck className="size-4" aria-hidden="true" />
                          <span className="hidden sm:inline">Klausurmodus</span>
                          <span className="sm:hidden">Klausur</span>
                        </button>
                      </div>

                      {activeSubjectView === "documents" ? (
                        <div role="tabpanel" aria-label="Unterlagen">
                          <DocumentsSection
                            subjectId={subject.id}
                            subjectName={subject.name}
                            token={token}
                          />
                        </div>
                      ) : activeSubjectView === "chat" ? (
                        <div role="tabpanel" aria-label="KI-Chat">
                          <Suspense
                            fallback={
                              <div className="grid min-h-96 place-items-center rounded-xl border bg-white">
                                <Loader2 className="size-6 animate-spin text-blue-600" aria-hidden="true" />
                                <span className="sr-only">Chatbereich wird geladen</span>
                              </div>
                            }
                          >
                            <ChatSection
                              key={subject.id}
                              subjectId={subject.id}
                              subjectName={subject.name}
                              token={token}
                            />
                          </Suspense>
                        </div>
                      ) : activeSubjectView === "summaries" ? (
                        <div role="tabpanel" aria-label="Zusammenfassungen">
                          <Suspense
                            fallback={
                              <div className="grid min-h-96 place-items-center rounded-xl border bg-white">
                                <Loader2 className="size-6 animate-spin text-blue-600" aria-hidden="true" />
                                <span className="sr-only">Zusammenfassungen werden geladen</span>
                              </div>
                            }
                          >
                            <DocumentSummariesSection
                              key={subject.id}
                              subjectId={subject.id}
                              subjectName={subject.name}
                              token={token}
                            />
                          </Suspense>
                        </div>
                      ) : activeSubjectView === "flashcards" ? (
                        <div role="tabpanel" aria-label="Lernkarten">
                          <Suspense
                            fallback={
                              <div className="grid min-h-96 place-items-center rounded-xl border bg-white">
                                <Loader2 className="size-6 animate-spin text-blue-600" aria-hidden="true" />
                                <span className="sr-only">Lernkarten werden geladen</span>
                              </div>
                            }
                          >
                            <FlashcardsSection
                              key={subject.id}
                              subjectId={subject.id}
                              subjectName={subject.name}
                              token={token}
                            />
                          </Suspense>
                        </div>
                      ) : (
                        <div role="tabpanel" aria-label="Klausurmodus">
                          <Suspense
                            fallback={
                              <div className="grid min-h-96 place-items-center rounded-xl border bg-white">
                                <Loader2 className="size-6 animate-spin text-blue-600" aria-hidden="true" />
                                <span className="sr-only">Klausuren werden geladen</span>
                              </div>
                            }
                          >
                            <ExamSection
                              key={subject.id}
                              subjectId={subject.id}
                              subjectName={subject.name}
                              token={token}
                            />
                          </Suspense>
                        </div>
                      )}
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>

      <Dialog open={renameTarget !== null} onOpenChange={(open) => !open && actionSubjectId === null && setRenameTarget(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Studienfach umbenennen</DialogTitle>
            <DialogDescription>Der neue Name wird sofort in deiner Fächerübersicht gespeichert.</DialogDescription>
          </DialogHeader>
          <form onSubmit={handleRename} className="space-y-5">
            <div className="space-y-2">
              <Label htmlFor="rename-subject">Fachname</Label>
              <Input
                id="rename-subject"
                value={renameName}
                onChange={(event) => setRenameName(event.target.value)}
                maxLength={100}
                autoFocus
                required
              />
            </div>
            <DialogFooter>
              <DialogClose asChild>
                <Button variant="outline" disabled={actionSubjectId !== null}>Abbrechen</Button>
              </DialogClose>
              <Button
                type="submit"
                disabled={
                  actionSubjectId !== null ||
                  !renameName.trim() ||
                  renameName.trim() === renameTarget?.name
                }
              >
                {actionSubjectId !== null && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
                Änderungen speichern
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <AlertDialog open={deleteTarget !== null} onOpenChange={(open) => !open && actionSubjectId === null && setDeleteTarget(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Studienfach wirklich löschen?</AlertDialogTitle>
            <AlertDialogDescription>
              Das Fach „{deleteTarget?.name}“ und alle zugehörigen PDF-Dokumente werden dauerhaft gelöscht. Diese Aktion kann nicht rückgängig gemacht werden.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className={buttonVariants({ variant: "outline" })} disabled={actionSubjectId !== null}>
              Abbrechen
            </AlertDialogCancel>
            <AlertDialogAction
              className={buttonVariants({ variant: "destructive" })}
              onClick={(event) => {
                event.preventDefault();
                void handleDelete();
              }}
              disabled={actionSubjectId !== null}
            >
              {actionSubjectId !== null && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
              Fach löschen
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </main>
  );
}
