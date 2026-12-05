import {
  ArrowLeft,
  BrainCircuit,
  CheckCircle2,
  CircleAlert,
  Loader2,
  RefreshCw,
  RotateCw,
  Sparkles,
  XCircle,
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
import {
  answerStudyCard,
  completeStudySession,
  getActiveStudySession,
  getStudySession,
  getStudySessions,
  repeatUnknownStudyCards,
  startStudySession,
  type FlashcardDeckDetail,
  type StudySession,
  type StudySessionDetail,
} from "@/services/api";

interface FlashcardStudyModeProps {
  deck: FlashcardDeckDetail;
  token: string;
  onExit: () => void;
}

type StudyScreen = "overview" | "study" | "result";

function formatSessionDate(date: string) {
  return new Intl.DateTimeFormat("de-DE", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(date));
}

export default function FlashcardStudyMode({
  deck,
  token,
  onExit,
}: FlashcardStudyModeProps) {
  const mountedRef = useRef(true);
  const requestIdRef = useRef(0);
  // Schließt die kurze Lücke bis zum nächsten React-Render bei Doppelklicks.
  const actionInFlightRef = useRef(false);
  const [activeSession, setActiveSession] = useState<StudySessionDetail | null>(null);
  const [history, setHistory] = useState<StudySession[]>([]);
  const [screen, setScreen] = useState<StudyScreen>("overview");
  const [showAnswer, setShowAnswer] = useState(false);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [loadingSessionId, setLoadingSessionId] = useState<number | null>(null);
  const [restartOpen, setRestartOpen] = useState(false);
  const [error, setError] = useState("");

  const currentCard = activeSession?.cards.find((card) => card.known === null) ?? null;

  useEffect(() => {
    mountedRef.current = true;
    const requestId = ++requestIdRef.current;

    Promise.allSettled([
      getActiveStudySession(deck.id, token),
      getStudySessions(deck.id, token),
    ])
      .then(([activeResult, historyResult]) => {
        if (!mountedRef.current || requestIdRef.current !== requestId) return;

        if (activeResult.status === "fulfilled") {
          setActiveSession(activeResult.value);
        }

        if (historyResult.status === "fulfilled") {
          setHistory(historyResult.value);
        }

        const rejectedResult = [activeResult, historyResult].find(
          (result) => result.status === "rejected",
        );

        if (rejectedResult?.status === "rejected") {
          const loadError = rejectedResult.reason;
          setError(
            loadError instanceof Error
              ? loadError.message
              : "Lernfortschritt konnte nicht geladen werden.",
          );
        }
      })
      .finally(() => {
        if (mountedRef.current && requestIdRef.current === requestId) {
          setLoading(false);
        }
      });

    return () => {
      mountedRef.current = false;
      requestIdRef.current += 1;
    };
  }, [deck.id, token]);

  async function refreshHistory() {
    try {
      const sessions = await getStudySessions(deck.id, token);
      if (mountedRef.current) setHistory(sessions);
    } catch {
      if (mountedRef.current) {
        setError(
          "Die Änderung wurde gespeichert, aber die Lernhistorie konnte nicht aktualisiert werden.",
        );
      }
    }
  }

  async function showResult(sessionId: number) {
    if (actionInFlightRef.current) return;
    actionInFlightRef.current = true;
    setLoadingSessionId(sessionId);
    setError("");

    try {
      const studySession = await getStudySession(sessionId, token);

      if (mountedRef.current) {
        setActiveSession(studySession);
        setShowAnswer(false);
        setScreen("result");
      }
    } catch (loadError) {
      if (mountedRef.current) {
        setError(
          loadError instanceof Error
            ? loadError.message
            : "Lernergebnis konnte nicht geladen werden.",
        );
      }
    } finally {
      actionInFlightRef.current = false;
      if (mountedRef.current) setLoadingSessionId(null);
    }
  }

  async function startRound(restartActive = false) {
    if (actionInFlightRef.current) return;
    actionInFlightRef.current = true;
    const requestId = ++requestIdRef.current;
    setSubmitting(true);
    setError("");

    try {
      const studySession = await startStudySession(
        deck.id,
        token,
        restartActive,
      );

      if (mountedRef.current && requestIdRef.current === requestId) {
        setActiveSession(studySession);
        setShowAnswer(false);
        setScreen("study");
        setRestartOpen(false);
        await refreshHistory();
      }
    } catch (startError) {
      if (mountedRef.current && requestIdRef.current === requestId) {
        setError(
          startError instanceof Error
            ? startError.message
            : "Lernrunde konnte nicht gestartet werden.",
        );
      }
    } finally {
      actionInFlightRef.current = false;
      if (mountedRef.current) setSubmitting(false);
    }
  }

  async function continueRound() {
    if (!activeSession || actionInFlightRef.current) return;

    if (activeSession.answered_count === activeSession.total_count) {
      actionInFlightRef.current = true;
      setSubmitting(true);
      setError("");

      try {
        await finishRound(activeSession);
      } catch (completeError) {
        if (mountedRef.current) {
          setError(
            completeError instanceof Error
              ? completeError.message
              : "Lernrunde konnte nicht abgeschlossen werden.",
          );
        }
      } finally {
        actionInFlightRef.current = false;
        if (mountedRef.current) setSubmitting(false);
      }
      return;
    }

    setShowAnswer(false);
    setScreen("study");
  }

  async function finishRound(studySession: StudySessionDetail) {
    const completed = await completeStudySession(studySession.id, token);

    if (mountedRef.current) {
      setActiveSession(completed);
      setScreen("result");
      setShowAnswer(false);
      await refreshHistory();
    }
  }

  async function rateCard(known: boolean) {
    if (
      !activeSession ||
      !currentCard ||
      !showAnswer ||
      actionInFlightRef.current
    ) return;
    actionInFlightRef.current = true;
    const requestId = ++requestIdRef.current;
    setSubmitting(true);
    setError("");

    try {
      const updated = await answerStudyCard(
        activeSession.id,
        currentCard.id,
        known,
        token,
      );

      if (!mountedRef.current || requestIdRef.current !== requestId) return;

      if (updated.answered_count === updated.total_count) {
        await finishRound(updated);
      } else {
        setActiveSession(updated);
        setShowAnswer(false);
      }
    } catch (answerError) {
      if (mountedRef.current && requestIdRef.current === requestId) {
        setError(
          answerError instanceof Error
            ? answerError.message
            : "Bewertung konnte nicht gespeichert werden.",
        );
      }
    } finally {
      actionInFlightRef.current = false;
      if (mountedRef.current) setSubmitting(false);
    }
  }

  async function repeatUnknown() {
    if (!activeSession || actionInFlightRef.current) return;
    actionInFlightRef.current = true;
    const requestId = ++requestIdRef.current;
    setSubmitting(true);
    setError("");

    try {
      const review = await repeatUnknownStudyCards(activeSession.id, token);

      if (mountedRef.current && requestIdRef.current === requestId) {
        setActiveSession(review);
        setShowAnswer(false);
        setScreen("study");
        await refreshHistory();
      }
    } catch (repeatError) {
      if (mountedRef.current && requestIdRef.current === requestId) {
        setError(
          repeatError instanceof Error
            ? repeatError.message
            : "Wiederholungsrunde konnte nicht gestartet werden.",
        );
      }
    } finally {
      actionInFlightRef.current = false;
      if (mountedRef.current) setSubmitting(false);
    }
  }

  if (loading) {
    return (
      <div className="grid min-h-[30rem] place-items-center" role="status">
        <Loader2 className="size-7 animate-spin text-blue-600" aria-hidden="true" />
        <span className="sr-only">Lernfortschritt wird geladen</span>
      </div>
    );
  }

  if (screen === "study" && activeSession && currentCard) {
    return (
      <div className="mx-auto flex min-h-[30rem] max-w-3xl flex-col">
        {error && <p role="alert" className="mb-4 text-sm text-red-700">{error}</p>}
        <div className="mb-4 flex items-center justify-between gap-3">
          <div>
            <p className="text-sm font-semibold text-slate-900">
              {activeSession.mode === "review" ? "Wiederholungsrunde" : "Lernrunde"}
            </p>
            <p className="mt-0.5 text-xs text-slate-500">
              Karte {activeSession.answered_count + 1} von {activeSession.total_count}
            </p>
          </div>
          <Button variant="ghost" size="sm" onClick={() => setScreen("overview")} disabled={submitting}>
            <ArrowLeft className="size-4" aria-hidden="true" />
            Übersicht
          </Button>
        </div>

        <div className="mb-5">
          <div className="mb-2 flex justify-between text-xs font-medium text-slate-500">
            <span>{activeSession.answered_count} von {activeSession.total_count} bewertet</span>
            <span>{activeSession.progress_percent} %</span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-slate-200">
            <div
              className="h-full rounded-full bg-blue-600 transition-all"
              style={{ width: `${activeSession.progress_percent}%` }}
            />
          </div>
        </div>

        <button
          type="button"
          onClick={() => setShowAnswer((current) => !current)}
          disabled={submitting}
          className="flex min-h-72 flex-1 flex-col items-center justify-center rounded-2xl border border-blue-100 bg-white px-6 py-10 text-center shadow-sm transition hover:border-blue-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 disabled:opacity-70 sm:px-10"
        >
          {showAnswer ? (
            <>
              <p className="text-lg leading-8 text-slate-800 sm:text-xl">{currentCard.answer}</p>
              <div className="mt-6 flex flex-wrap justify-center gap-2">
                {currentCard.pages.map((page) => (
                  <span key={page} className="rounded-full border border-blue-200 bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-700">Seite {page}</span>
                ))}
              </div>
            </>
          ) : (
            <p className="text-xl font-semibold leading-9 text-slate-950 sm:text-2xl">{currentCard.question}</p>
          )}
          <span className="mt-8 flex items-center gap-2 text-xs font-medium text-slate-400">
            <RotateCw className="size-3.5" aria-hidden="true" />
            {showAnswer ? "Frage anzeigen" : "Antwort anzeigen"}
          </span>
        </button>

        <div className="mt-5 grid grid-cols-2 gap-3">
          <Button
            variant="outline"
            className="border-red-200 text-red-700 hover:bg-red-50"
            onClick={() => void rateCard(false)}
            disabled={!showAnswer || submitting}
          >
            {submitting ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <XCircle className="size-4" aria-hidden="true" />}
            Nicht gewusst
          </Button>
          <Button
            className="bg-emerald-600 hover:bg-emerald-700"
            onClick={() => void rateCard(true)}
            disabled={!showAnswer || submitting}
          >
            {submitting ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <CheckCircle2 className="size-4" aria-hidden="true" />}
            Gewusst
          </Button>
        </div>
      </div>
    );
  }

  if (screen === "result" && activeSession) {
    return (
      <div className="mx-auto max-w-2xl py-4 text-center">
        <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-emerald-100 text-emerald-700">
          <CheckCircle2 className="size-7" aria-hidden="true" />
        </span>
        <h5 className="mt-5 text-xl font-bold text-slate-950">Lernrunde abgeschlossen</h5>
        <p className="mt-2 text-sm text-slate-600">Du hast alle {activeSession.total_count} Karten bewertet.</p>
        <div className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
          <ResultValue label="Gewusst" value={activeSession.known_count} />
          <ResultValue label="Nicht gewusst" value={activeSession.unknown_count} />
          <ResultValue label="Bearbeitet" value={`${activeSession.progress_percent} %`} />
          <ResultValue label="Erfolgsquote" value={activeSession.success_rate === null ? "–" : `${activeSession.success_rate} %`} />
        </div>
        {error && <p role="alert" className="mt-4 text-sm text-red-700">{error}</p>}
        <div className="mt-7 flex flex-col justify-center gap-3 sm:flex-row">
          {activeSession.unknown_count > 0 && (
            <Button onClick={() => void repeatUnknown()} disabled={submitting}>
              {submitting ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <RefreshCw className="size-4" aria-hidden="true" />}
              Nicht gewusste wiederholen
            </Button>
          )}
          <Button variant="outline" onClick={() => void startRound()} disabled={submitting}>
            <Sparkles className="size-4" aria-hidden="true" />
            Neue Lernrunde
          </Button>
          <Button variant="ghost" onClick={onExit}>Zum Kartensatz</Button>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h5 className="font-semibold text-slate-950">Lernmodus</h5>
          <p className="mt-1 text-sm text-slate-500">Bewerte deinen Wissensstand und wiederhole schwierige Karten.</p>
        </div>
        <Button variant="ghost" size="sm" onClick={onExit}>
          <ArrowLeft className="size-4" aria-hidden="true" />
          Kartensatz
        </Button>
      </div>

      {error && (
        <div role="alert" className="mt-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-3 text-sm text-red-700">
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {error}
        </div>
      )}

      <div className="mt-6 rounded-xl border bg-white p-5 text-center shadow-sm">
        <BrainCircuit className="mx-auto size-9 text-blue-600" aria-hidden="true" />
        {activeSession?.status === "active" ? (
          <>
            <h6 className="mt-4 font-semibold text-slate-900">Laufende Lernrunde</h6>
            <p className="mt-2 text-sm text-slate-600">
              {activeSession.answered_count} von {activeSession.total_count} Karten sind bereits bewertet.
            </p>
            <div className="mt-5 flex flex-col justify-center gap-3 sm:flex-row">
              <Button onClick={() => void continueRound()} disabled={submitting}>Lernrunde fortsetzen</Button>
              <Button variant="outline" onClick={() => setRestartOpen(true)} disabled={submitting}>Neue vollständige Runde</Button>
            </div>
          </>
        ) : (
          <>
            <h6 className="mt-4 font-semibold text-slate-900">Neue Lernrunde starten</h6>
            <p className="mt-2 text-sm text-slate-600">Alle {deck.card_count} Karten werden in ihrer gespeicherten Reihenfolge gelernt.</p>
            <Button className="mt-5" onClick={() => void startRound()} disabled={submitting}>
              {submitting ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <Sparkles className="size-4" aria-hidden="true" />}
              Lernrunde starten
            </Button>
          </>
        )}
      </div>

      <div className="mt-6">
        <h6 className="text-sm font-semibold text-slate-800">Bisherige Lernrunden</h6>
        {history.length === 0 ? (
          <p className="mt-2 text-sm text-slate-500">Noch keine Lernergebnisse vorhanden.</p>
        ) : (
          <ul className="mt-3 space-y-2">
            {history.map((item) => (
              <li key={item.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border bg-white px-3.5 py-3 text-sm">
                <div>
                  <p className="font-medium text-slate-800">
                    {item.mode === "review" ? "Wiederholung" : "Vollständige Runde"} · {formatSessionDate(item.started_at)}
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    {item.status === "active" ? "Läuft" : item.status === "abandoned" ? "Abgebrochen" : "Abgeschlossen"}
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <div className="text-right text-xs text-slate-600">
                    <p>{item.known_count} gewusst · {item.unknown_count} nicht gewusst</p>
                    <p className="mt-1">Erfolg: {item.success_rate === null ? "–" : `${item.success_rate} %`}</p>
                  </div>
                  {item.status === "completed" && (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => void showResult(item.id)}
                      disabled={submitting || loadingSessionId !== null}
                    >
                      {loadingSessionId === item.id && (
                        <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                      )}
                      Ergebnis
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>

      <AlertDialog open={restartOpen} onOpenChange={(open) => !submitting && setRestartOpen(open)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Neue Lernrunde beginnen?</AlertDialogTitle>
            <AlertDialogDescription>
              Die laufende Runde bleibt als abgebrochen in der Historie erhalten. Bereits gespeicherte Bewertungen werden nicht gelöscht.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className={buttonVariants({ variant: "outline" })} disabled={submitting}>Abbrechen</AlertDialogCancel>
            <AlertDialogAction onClick={(event) => { event.preventDefault(); void startRound(true); }} disabled={submitting}>
              {submitting && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
              Neue Runde starten
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

function ResultValue({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-xl border bg-white p-4 shadow-sm">
      <p className="text-xl font-bold text-slate-950">{value}</p>
      <p className="mt-1 text-xs text-slate-500">{label}</p>
    </div>
  );
}
