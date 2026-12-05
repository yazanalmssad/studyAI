import {
  BrainCircuit,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  Clock3,
  FileText,
  Layers3,
  Loader2,
  RotateCw,
  Sparkles,
  Trash2,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";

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
import { Button } from "@/components/ui/button";
import { buttonVariants } from "@/components/ui/button-variants";
import FlashcardStudyMode from "@/components/FlashcardStudyMode";
import { cn } from "@/lib/utils";
import {
  createFlashcardDeck,
  deleteFlashcardDeck,
  getDocumentFlashcardDecks,
  getDocuments,
  getFlashcardDeck,
  type FlashcardDeck,
  type FlashcardDeckDetail,
  type StudyDocument,
} from "@/services/api";

interface FlashcardsSectionProps {
  subjectId: number;
  subjectName: string;
  token: string;
}

type CardCount = 5 | 10 | 20;

const statusLabels = {
  pending: "Wartet auf Verarbeitung",
  processing: "Wird verarbeitet",
  completed: "Bereit",
  failed: "Verarbeitung fehlgeschlagen",
};

function formatDeckDate(date: string) {
  return new Intl.DateTimeFormat("de-DE", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(date));
}

function toDeckSummary(deck: FlashcardDeckDetail): FlashcardDeck {
  return {
    id: deck.id,
    document_id: deck.document_id,
    title: deck.title,
    card_count: deck.card_count,
    created_at: deck.created_at,
    updated_at: deck.updated_at,
  };
}

export default function FlashcardsSection({
  subjectId,
  subjectName,
  token,
}: FlashcardsSectionProps) {
  const mountedRef = useRef(true);
  const requestIdRef = useRef(0);
  const selectedDocumentIdRef = useRef<number | null>(null);

  const [documents, setDocuments] = useState<StudyDocument[]>([]);
  const [selectedDocumentId, setSelectedDocumentId] = useState<number | null>(null);
  const [decks, setDecks] = useState<FlashcardDeck[]>([]);
  const [selectedDeckId, setSelectedDeckId] = useState<number | null>(null);
  const [activeDeck, setActiveDeck] = useState<FlashcardDeckDetail | null>(null);
  const [cardIndex, setCardIndex] = useState(0);
  const [showAnswer, setShowAnswer] = useState(false);
  const [studyModeOpen, setStudyModeOpen] = useState(false);
  const [cardCount, setCardCount] = useState<CardCount>(10);
  const [loadingDocuments, setLoadingDocuments] = useState(true);
  const [loadingDecks, setLoadingDecks] = useState(false);
  const [loadingDeck, setLoadingDeck] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<FlashcardDeck | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState("");

  const selectedDocument =
    documents.find((document) => document.id === selectedDocumentId) ?? null;
  const currentCard = activeDeck?.cards[cardIndex] ?? null;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      requestIdRef.current += 1;
    };
  }, []);

  useEffect(() => {
    let active = true;

    getDocuments(subjectId, token)
      .then((data) => {
        if (!active) return;
        const firstDocumentId = data[0]?.id ?? null;
        setDocuments(data);
        selectedDocumentIdRef.current = firstDocumentId;
        setSelectedDocumentId(firstDocumentId);
        setLoadingDecks(firstDocumentId !== null);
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
    if (selectedDocumentId === null) return;

    const requestId = ++requestIdRef.current;
    let active = true;

    getDocumentFlashcardDecks(selectedDocumentId, token)
      .then(async (loadedDecks) => {
        if (!active || requestIdRef.current !== requestId) return;
        setDecks(loadedDecks);
        const firstDeck = loadedDecks[0] ?? null;
        setSelectedDeckId(firstDeck?.id ?? null);

        if (!firstDeck) {
          setActiveDeck(null);
          return;
        }

        setLoadingDeck(true);
        const detail = await getFlashcardDeck(firstDeck.id, token);

        if (active && requestIdRef.current === requestId) {
          setActiveDeck(detail);
          setCardIndex(0);
          setShowAnswer(false);
          setStudyModeOpen(false);
        }
      })
      .catch((loadError) => {
        if (active && requestIdRef.current === requestId) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : "Lernkartensätze konnten nicht geladen werden.",
          );
        }
      })
      .finally(() => {
        if (active && requestIdRef.current === requestId) {
          setLoadingDecks(false);
          setLoadingDeck(false);
        }
      });

    return () => {
      active = false;
    };
  }, [selectedDocumentId, token]);

  function selectDocument(documentId: number) {
    if (documentId === selectedDocumentId || generating || deleting) return;

    requestIdRef.current += 1;
    selectedDocumentIdRef.current = documentId;
    setSelectedDocumentId(documentId);
    setDecks([]);
    setSelectedDeckId(null);
    setActiveDeck(null);
    setLoadingDecks(true);
    setCardIndex(0);
    setShowAnswer(false);
    setStudyModeOpen(false);
    setError("");
  }

  async function selectDeck(deckId: number) {
    if (deckId === selectedDeckId || generating || deleting) return;

    const requestId = ++requestIdRef.current;
    setSelectedDeckId(deckId);
    setActiveDeck(null);
    setLoadingDeck(true);
    setCardIndex(0);
    setShowAnswer(false);
    setStudyModeOpen(false);
    setError("");

    try {
      const detail = await getFlashcardDeck(deckId, token);

      if (mountedRef.current && requestIdRef.current === requestId) {
        setActiveDeck(detail);
      }
    } catch (loadError) {
      if (mountedRef.current && requestIdRef.current === requestId) {
        setError(
          loadError instanceof Error
            ? loadError.message
            : "Lernkartensatz konnte nicht geladen werden.",
        );
      }
    } finally {
      if (mountedRef.current && requestIdRef.current === requestId) {
        setLoadingDeck(false);
      }
    }
  }

  async function handleGenerate() {
    const targetDocument = selectedDocument;

    if (
      !targetDocument ||
      targetDocument.processing_status !== "completed" ||
      generating
    ) return;

    const requestId = ++requestIdRef.current;
    const targetDocumentId = targetDocument.id;
    setGenerating(true);
    setError("");

    try {
      const createdDeck = await createFlashcardDeck(
        targetDocumentId,
        cardCount,
        token,
      );

      if (
        mountedRef.current &&
        requestIdRef.current === requestId &&
        selectedDocumentIdRef.current === targetDocumentId
      ) {
        setDecks((current) => [
          toDeckSummary(createdDeck),
          ...current.filter((deck) => deck.id !== createdDeck.id),
        ]);
        setSelectedDeckId(createdDeck.id);
        setActiveDeck(createdDeck);
        setCardIndex(0);
        setShowAnswer(false);
        setStudyModeOpen(false);
      }
    } catch (generateError) {
      if (mountedRef.current && requestIdRef.current === requestId) {
        setError(
          generateError instanceof Error
            ? generateError.message
            : "Lernkarten konnten nicht erstellt werden.",
        );
      }
    } finally {
      if (mountedRef.current) setGenerating(false);
    }
  }

  async function handleDelete() {
    if (!deleteTarget || deleting) return;

    const target = deleteTarget;
    const requestId = ++requestIdRef.current;
    setDeleting(true);
    setError("");

    try {
      await deleteFlashcardDeck(target.id, token);

      if (!mountedRef.current || requestIdRef.current !== requestId) return;

      const remainingDecks = decks.filter((deck) => deck.id !== target.id);
      setDecks(remainingDecks);
      setDeleteTarget(null);

      if (selectedDeckId === target.id) {
        const nextDeck = remainingDecks[0] ?? null;
        setSelectedDeckId(nextDeck?.id ?? null);
        setActiveDeck(null);
        setCardIndex(0);
        setShowAnswer(false);
        setStudyModeOpen(false);

        if (nextDeck) {
          setLoadingDeck(true);
          const detail = await getFlashcardDeck(nextDeck.id, token);

          if (mountedRef.current && requestIdRef.current === requestId) {
            setActiveDeck(detail);
          }
        }
      }
    } catch (deleteError) {
      if (mountedRef.current && requestIdRef.current === requestId) {
        setError(
          deleteError instanceof Error
            ? deleteError.message
            : "Lernkartensatz konnte nicht gelöscht werden.",
        );
      }
    } finally {
      if (mountedRef.current) {
        setDeleting(false);
        setLoadingDeck(false);
      }
    }
  }

  function showPreviousCard() {
    setCardIndex((current) => Math.max(0, current - 1));
    setShowAnswer(false);
  }

  function showNextCard() {
    if (!activeDeck) return;
    setCardIndex((current) => Math.min(activeDeck.cards.length - 1, current + 1));
    setShowAnswer(false);
  }

  return (
    <section
      aria-labelledby={`flashcards-heading-${subjectId}`}
      className="overflow-hidden rounded-xl border bg-white shadow-sm"
    >
      <header className="border-b px-4 py-4 sm:px-5">
        <div className="flex items-start gap-3">
          <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-blue-100 text-blue-700">
            <BrainCircuit className="size-5" aria-hidden="true" />
          </span>
          <div>
            <h4 id={`flashcards-heading-${subjectId}`} className="font-semibold text-slate-950">
              KI-Lernkarten
            </h4>
            <p className="mt-1 text-sm text-slate-500">
              Erstelle und lerne Kartensätze aus den PDFs von {subjectName}.
            </p>
          </div>
        </div>
      </header>

      {error && (
        <div role="alert" className="flex items-start gap-2 border-b border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {error}
        </div>
      )}

      <div className="grid min-h-[42rem] xl:grid-cols-[17rem_18rem_minmax(0,1fr)]">
        <aside className="border-b bg-slate-50 xl:border-b-0 xl:border-r">
          <div className="border-b px-4 py-3">
            <p className="text-sm font-semibold text-slate-800">PDF auswählen</p>
            <p className="mt-0.5 text-xs text-slate-500">{documents.length} Unterlagen</p>
          </div>
          <div className="max-h-64 overflow-y-auto p-2 xl:max-h-[45rem]">
            {loadingDocuments ? (
              <div className="space-y-2 p-2" aria-label="Dokumente werden geladen">
                {[0, 1].map((item) => <div key={item} className="h-16 animate-pulse rounded-lg bg-slate-200" />)}
              </div>
            ) : documents.length === 0 ? (
              <div className="px-4 py-8 text-center">
                <FileText className="mx-auto size-6 text-slate-400" aria-hidden="true" />
                <p className="mt-3 text-sm font-medium text-slate-700">Keine PDFs vorhanden</p>
                <p className="mt-1 text-xs leading-5 text-slate-500">Lade zuerst eine PDF hoch.</p>
              </div>
            ) : (
              <ul className="space-y-1">
                {documents.map((document) => {
                  const isSelected = document.id === selectedDocumentId;
                  return (
                    <li key={document.id}>
                      <button
                        type="button"
                        onClick={() => selectDocument(document.id)}
                        disabled={generating || deleting}
                        className={cn(
                          "w-full rounded-lg px-3 py-2.5 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 disabled:opacity-60",
                          isSelected ? "bg-blue-100 text-blue-950" : "text-slate-700 hover:bg-slate-100",
                        )}
                        aria-pressed={isSelected}
                      >
                        <span className="block truncate text-sm font-semibold" title={document.filename}>{document.filename}</span>
                        <span className={cn(
                          "mt-1 flex items-center gap-1.5 text-xs",
                          document.processing_status === "completed" ? "text-emerald-700" : document.processing_status === "failed" ? "text-red-600" : "text-slate-500",
                        )}>
                          {document.processing_status === "processing" ? (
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

        <aside className="border-b bg-white xl:border-b-0 xl:border-r">
          <div className="border-b p-4">
            <label htmlFor={`flashcard-count-${subjectId}`} className="text-sm font-semibold text-slate-800">
              Neuer Kartensatz
            </label>
            <div className="mt-2 flex gap-2">
              <select
                id={`flashcard-count-${subjectId}`}
                value={cardCount}
                onChange={(event) => setCardCount(Number(event.target.value) as CardCount)}
                disabled={generating || selectedDocument?.processing_status !== "completed"}
                className="min-h-9 flex-1 rounded-lg border border-input bg-white px-3 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:opacity-60"
              >
                <option value={5}>5 Karten</option>
                <option value={10}>10 Karten</option>
                <option value={20}>20 Karten</option>
              </select>
              <Button
                size="sm"
                onClick={() => void handleGenerate()}
                disabled={generating || selectedDocument?.processing_status !== "completed"}
              >
                {generating ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <Sparkles className="size-4" aria-hidden="true" />}
                Erstellen
              </Button>
            </div>
            {selectedDocument && selectedDocument.processing_status !== "completed" && (
              <p className="mt-2 text-xs leading-5 text-amber-700">
                Erst nach erfolgreicher PDF-Verarbeitung verfügbar.
              </p>
            )}
          </div>

          <div className="max-h-72 overflow-y-auto p-2 xl:max-h-[36rem]">
            {loadingDecks ? (
              <div className="space-y-2 p-2" aria-label="Lernkartensätze werden geladen">
                {[0, 1].map((item) => <div key={item} className="h-16 animate-pulse rounded-lg bg-slate-100" />)}
              </div>
            ) : decks.length === 0 ? (
              <div className="px-4 py-8 text-center">
                <Layers3 className="mx-auto size-6 text-slate-400" aria-hidden="true" />
                <p className="mt-3 text-sm font-medium text-slate-700">Noch kein Kartensatz</p>
                <p className="mt-1 text-xs leading-5 text-slate-500">Erstelle oben deinen ersten Lernkartensatz.</p>
              </div>
            ) : (
              <ul className="space-y-1">
                {decks.map((deck) => {
                  const isSelected = deck.id === selectedDeckId;
                  return (
                    <li key={deck.id} className={cn("group flex items-center rounded-lg", isSelected && "bg-blue-100")}>
                      <button
                        type="button"
                        onClick={() => void selectDeck(deck.id)}
                        disabled={generating || deleting}
                        className="min-w-0 flex-1 rounded-lg px-3 py-2.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
                      >
                        <span className="block truncate text-sm font-semibold text-slate-800">{deck.title}</span>
                        <span className="mt-0.5 block text-xs text-slate-500">{deck.card_count} Karten · {formatDeckDate(deck.created_at)}</span>
                      </button>
                      <Button
                        variant="ghost"
                        size="icon-sm"
                        onClick={() => setDeleteTarget(deck)}
                        disabled={generating || deleting}
                        className="mr-1 shrink-0 hover:bg-red-50 hover:text-red-600"
                        aria-label={`${deck.title} löschen`}
                      >
                        <Trash2 className="size-3.5" aria-hidden="true" />
                      </Button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </aside>

        <div className="min-w-0 bg-slate-50/60 p-4 sm:p-6">
          {loadingDeck ? (
            <div className="grid min-h-[30rem] place-items-center" role="status">
              <Loader2 className="size-7 animate-spin text-blue-600" aria-hidden="true" />
              <span className="sr-only">Lernkartensatz wird geladen</span>
            </div>
          ) : !activeDeck || !currentCard ? (
            <div className="grid min-h-[30rem] place-items-center text-center">
              <div className="max-w-sm">
                <BrainCircuit className="mx-auto size-10 text-slate-400" aria-hidden="true" />
                <h5 className="mt-4 font-semibold text-slate-800">Bereit zum Lernen</h5>
                <p className="mt-2 text-sm leading-6 text-slate-500">Öffne einen gespeicherten Kartensatz oder erstelle einen neuen.</p>
              </div>
            </div>
          ) : studyModeOpen ? (
            <FlashcardStudyMode
              key={activeDeck.id}
              deck={activeDeck}
              token={token}
              onExit={() => setStudyModeOpen(false)}
            />
          ) : (
            <div className="mx-auto flex min-h-[30rem] max-w-3xl flex-col">
              <div className="mb-4 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <h5 className="truncate font-semibold text-slate-950">{activeDeck.title}</h5>
                  <p className="mt-0.5 text-xs text-slate-500">Karte {cardIndex + 1} von {activeDeck.cards.length}</p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <span className="hidden rounded-full bg-blue-100 px-2.5 py-1 text-xs font-semibold text-blue-700 sm:inline-flex">
                    {showAnswer ? "Antwort" : "Frage"}
                  </span>
                  <Button size="sm" onClick={() => setStudyModeOpen(true)}>
                    <BrainCircuit className="size-4" aria-hidden="true" />
                    Lernmodus
                  </Button>
                </div>
              </div>

              <button
                type="button"
                onClick={() => setShowAnswer((current) => !current)}
                className="flex min-h-80 flex-1 flex-col items-center justify-center rounded-2xl border border-blue-100 bg-white px-6 py-10 text-center shadow-sm transition hover:border-blue-300 hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 sm:px-10"
                aria-label={showAnswer ? "Frage anzeigen" : "Antwort anzeigen"}
              >
                {showAnswer ? (
                  <>
                    <p className="text-lg leading-8 text-slate-800 sm:text-xl">{currentCard.answer}</p>
                    <div className="mt-7 flex flex-wrap justify-center gap-2">
                      {currentCard.pages.map((page) => (
                        <span key={page} className="rounded-full border border-blue-200 bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-700">
                          Seite {page}
                        </span>
                      ))}
                    </div>
                  </>
                ) : (
                  <p className="text-xl font-semibold leading-9 text-slate-950 sm:text-2xl">{currentCard.question}</p>
                )}
                <span className="mt-8 flex items-center gap-2 text-xs font-medium text-slate-400">
                  <RotateCw className="size-3.5" aria-hidden="true" />
                  Zum Umdrehen anklicken
                </span>
              </button>

              <div className="mt-5 grid grid-cols-[1fr_auto_1fr] items-center gap-3">
                <Button variant="outline" onClick={showPreviousCard} disabled={cardIndex === 0}>
                  <ChevronLeft className="size-4" aria-hidden="true" />
                  <span className="hidden sm:inline">Vorherige Karte</span>
                  <span className="sm:hidden">Zurück</span>
                </Button>
                <span className="text-sm font-medium text-slate-500">{cardIndex + 1} / {activeDeck.cards.length}</span>
                <Button variant="outline" onClick={showNextCard} disabled={cardIndex === activeDeck.cards.length - 1}>
                  <span className="hidden sm:inline">Nächste Karte</span>
                  <span className="sm:hidden">Weiter</span>
                  <ChevronRight className="size-4" aria-hidden="true" />
                </Button>
              </div>
            </div>
          )}
        </div>
      </div>

      <AlertDialog open={deleteTarget !== null} onOpenChange={(open) => !open && !deleting && setDeleteTarget(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Lernkartensatz wirklich löschen?</AlertDialogTitle>
            <AlertDialogDescription>
              „{deleteTarget?.title}“ und alle enthaltenen Karten werden dauerhaft gelöscht.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className={buttonVariants({ variant: "outline" })} disabled={deleting}>Abbrechen</AlertDialogCancel>
            <AlertDialogAction
              className={buttonVariants({ variant: "destructive" })}
              onClick={(event) => {
                event.preventDefault();
                void handleDelete();
              }}
              disabled={deleting}
            >
              {deleting && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
              Lernkartensatz löschen
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}
