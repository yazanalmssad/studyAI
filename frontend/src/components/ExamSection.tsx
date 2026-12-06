import {
  ArrowLeft,
  Award,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  ClipboardCheck,
  Clock3,
  FileQuestion,
  Loader2,
  Save,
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
import MarkdownContent from "@/components/MarkdownContent";
import { cn } from "@/lib/utils";
import {
  createExam,
  deleteExam,
  getExam,
  getExamGrade,
  getSubjectExams,
  gradeExam,
  saveExamAnswer,
  submitExam,
  type ExamAnswerInput,
  type ExamDetail,
  type ExamDifficulty,
  type ExamGrade,
  type ExamQuestionGrade,
  type ExamQuestion,
  type ExamQuestionType,
  type ExamSummary,
} from "@/services/api";

interface ExamSectionProps {
  subjectId: number;
  subjectName: string;
  token: string;
}

type LocalAnswer = ExamAnswerInput;
type SaveStatus = "idle" | "dirty" | "saving" | "saved" | "error";

const difficultyLabels: Record<ExamDifficulty, string> = {
  easy: "Einfach",
  medium: "Mittel",
  hard: "Schwer",
};

const questionTypeLabels: Record<ExamQuestionType, string> = {
  single_choice: "Single Choice",
  multiple_choice: "Multiple Choice",
  open: "Offene Frage",
};

function formatExamDate(date: string) {
  return new Intl.DateTimeFormat("de-DE", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(date));
}

function initialAnswer(question: ExamQuestion): LocalAnswer {
  return {
    selected_answers: question.answer?.selected_answers ?? [],
    text_answer: question.answer?.text_answer ?? null,
  };
}

function isAnswered(question: ExamQuestion, answer: LocalAnswer | undefined) {
  if (!answer) return false;
  return question.type === "open"
    ? Boolean(answer.text_answer?.trim())
    : answer.selected_answers.length > 0;
}

export default function ExamSection({
  subjectId,
  subjectName,
  token,
}: ExamSectionProps) {
  const mountedRef = useRef(true);
  const actionInFlightRef = useRef(false);
  const gradingInFlightRef = useRef(false);
  const gradeRequestRef = useRef(0);
  const examRef = useRef<ExamDetail | null>(null);
  const answersRef = useRef<Record<number, LocalAnswer>>({});
  const saveStatusRef = useRef<Record<number, SaveStatus>>({});
  const versionsRef = useRef<Record<number, number>>({});
  const debounceTimersRef = useRef(
    new Map<number, ReturnType<typeof setTimeout>>(),
  );
  const saveQueuesRef = useRef(new Map<number, Promise<boolean>>());
  const queuedVersionsRef = useRef(new Map<number, number>());

  const [exams, setExams] = useState<ExamSummary[]>([]);
  const [activeExam, setActiveExam] = useState<ExamDetail | null>(null);
  const [answers, setAnswers] = useState<Record<number, LocalAnswer>>({});
  const [saveStatuses, setSaveStatuses] = useState<Record<number, SaveStatus>>({});
  const [questionIndex, setQuestionIndex] = useState(0);
  const [questionCount, setQuestionCount] = useState<5 | 10 | 15 | 20>(10);
  const [difficulty, setDifficulty] = useState<ExamDifficulty>("medium");
  const [questionTypes, setQuestionTypes] = useState<ExamQuestionType[]>([
    "single_choice",
    "multiple_choice",
    "open",
  ]);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [openingId, setOpeningId] = useState<number | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [examGrade, setExamGrade] = useState<ExamGrade | null>(null);
  const [gradeLoading, setGradeLoading] = useState(false);
  const [grading, setGrading] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<ExamSummary | null>(null);
  const [submitDialogOpen, setSubmitDialogOpen] = useState(false);
  const [error, setError] = useState("");

  const currentQuestion = activeExam?.questions[questionIndex] ?? null;
  const answeredCount = activeExam
    ? activeExam.questions.filter((question) =>
        isAnswered(question, answers[question.id])
      ).length
    : 0;
  const unansweredCount = activeExam
    ? activeExam.question_count - answeredCount
    : 0;
  const progressPercent = activeExam?.question_count
    ? Math.round((answeredCount / activeExam.question_count) * 100)
    : 0;

  function setQuestionSaveStatus(questionId: number, status: SaveStatus) {
    saveStatusRef.current = {
      ...saveStatusRef.current,
      [questionId]: status,
    };
    setSaveStatuses(saveStatusRef.current);
  }

  function initializeExam(exam: ExamDetail) {
    gradeRequestRef.current += 1;
    const loadedAnswers = Object.fromEntries(
      exam.questions.map((question) => [question.id, initialAnswer(question)]),
    );
    const statuses = Object.fromEntries(
      exam.questions.map((question) => [
        question.id,
        question.answer ? "saved" : "idle",
      ]),
    ) as Record<number, SaveStatus>;

    examRef.current = exam;
    answersRef.current = loadedAnswers;
    saveStatusRef.current = statuses;
    versionsRef.current = Object.fromEntries(
      exam.questions.map((question) => [question.id, 0]),
    );
    setActiveExam(exam);
    setAnswers(loadedAnswers);
    setSaveStatuses(statuses);
    setQuestionIndex(0);
    setExamGrade(null);
    setGradeLoading(false);
    setGrading(false);
    setError("");
  }

  async function loadStoredGrade(examId: number) {
    const requestId = ++gradeRequestRef.current;
    setGradeLoading(true);

    try {
      const loadedGrade = await getExamGrade(examId, token);

      if (
        mountedRef.current
        && gradeRequestRef.current === requestId
        && examRef.current?.id === examId
      ) {
        setExamGrade(loadedGrade);
      }
    } catch (gradeError) {
      if (
        mountedRef.current
        && gradeRequestRef.current === requestId
        && examRef.current?.id === examId
      ) {
        setError(
          gradeError instanceof Error
            ? gradeError.message
            : "Bewertung konnte nicht geladen werden.",
        );
      }
    } finally {
      if (
        mountedRef.current
        && gradeRequestRef.current === requestId
        && examRef.current?.id === examId
      ) {
        setGradeLoading(false);
      }
    }
  }

  async function loadExamList() {
    try {
      const loadedExams = await getSubjectExams(subjectId, token);
      if (mountedRef.current) setExams(loadedExams);
      return true;
    } catch (loadError) {
      if (mountedRef.current) {
        setError(
          loadError instanceof Error
            ? loadError.message
            : "Klausuren konnten nicht aktualisiert werden.",
        );
      }
      return false;
    }
  }

  useEffect(() => {
    mountedRef.current = true;
    let active = true;
    const debounceTimers = debounceTimersRef.current;
    const saveQueues = saveQueuesRef.current;

    getSubjectExams(subjectId, token)
      .then((loadedExams) => {
        if (active) setExams(loadedExams);
      })
      .catch((loadError) => {
        if (active) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : "Klausuren konnten nicht geladen werden.",
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      mountedRef.current = false;
      gradeRequestRef.current += 1;

      for (const timer of debounceTimers.values()) {
        clearTimeout(timer);
      }

      // Beim Tabwechsel wird ein noch entprellter Text trotzdem an das Backend gesendet.
      const exam = examRef.current;

      if (exam?.status === "in_progress") {
        for (const question of exam.questions) {
          if (saveStatusRef.current[question.id] === "dirty") {
            const previous = saveQueues.get(question.id)
              ?? Promise.resolve(true);
            const finalSave = previous
              .catch(() => false)
              .then(() => saveExamAnswer(
                exam.id,
                question.id,
                answersRef.current[question.id],
                token,
              ))
              .then(() => true)
              .catch(() => false);
            saveQueues.set(question.id, finalSave);
          }
        }
      }
    };
  }, [subjectId, token]);

  async function persistAnswer(
    examId: number,
    question: ExamQuestion,
    answer: LocalAnswer,
    version: number,
  ): Promise<boolean> {
    const previous = saveQueuesRef.current.get(question.id) ?? Promise.resolve(true);
    const operation = previous
      .catch(() => false)
      .then(async () => {
        if (
          mountedRef.current
          && versionsRef.current[question.id] === version
        ) {
          setQuestionSaveStatus(question.id, "saving");
        }

        try {
          const savedAnswer = await saveExamAnswer(
            examId,
            question.id,
            answer,
            token,
          );

          if (
            mountedRef.current
            && versionsRef.current[question.id] === version
          ) {
            setQuestionSaveStatus(question.id, "saved");
            setActiveExam((current) => {
              if (!current) return current;

              const questions = current.questions.map((item) =>
                item.id === question.id
                  ? { ...item, answer: savedAnswer }
                  : item
              );
              const updated = { ...current, questions };
              examRef.current = updated;
              return updated;
            });
          }

          return true;
        } catch (saveError) {
          if (
            mountedRef.current
            && versionsRef.current[question.id] === version
          ) {
            setQuestionSaveStatus(question.id, "error");
            setError(
              saveError instanceof Error
                ? saveError.message
                : "Antwort konnte nicht gespeichert werden.",
            );
          }

          return false;
        }
      });

    saveQueuesRef.current.set(question.id, operation);
    queuedVersionsRef.current.set(question.id, version);
    void operation.finally(() => {
      if (saveQueuesRef.current.get(question.id) === operation) {
        saveQueuesRef.current.delete(question.id);
        queuedVersionsRef.current.delete(question.id);
      }
    });
    return operation;
  }

  function updateAnswer(
    question: ExamQuestion,
    answer: LocalAnswer,
    immediate: boolean,
  ) {
    if (!activeExam || activeExam.status === "submitted") return;

    const version = (versionsRef.current[question.id] ?? 0) + 1;
    versionsRef.current[question.id] = version;
    answersRef.current = { ...answersRef.current, [question.id]: answer };
    setAnswers(answersRef.current);
    setQuestionSaveStatus(question.id, "dirty");
    setError("");

    const existingTimer = debounceTimersRef.current.get(question.id);
    if (existingTimer) clearTimeout(existingTimer);

    if (immediate) {
      debounceTimersRef.current.delete(question.id);
      void persistAnswer(activeExam.id, question, answer, version);
      return;
    }

    debounceTimersRef.current.set(
      question.id,
      setTimeout(() => {
        debounceTimersRef.current.delete(question.id);
        void persistAnswer(activeExam.id, question, answer, version);
      }, 700),
    );
  }

  async function flushQuestion(question: ExamQuestion): Promise<boolean> {
    const timer = debounceTimersRef.current.get(question.id);

    if (timer) {
      clearTimeout(timer);
      debounceTimersRef.current.delete(question.id);
    }

    const queued = saveQueuesRef.current.get(question.id);
    const status = saveStatusRef.current[question.id];
    const currentVersion = versionsRef.current[question.id];

    if (queued && queuedVersionsRef.current.get(question.id) === currentVersion) {
      return queued;
    }

    if (status === "dirty" || status === "error") {
      return persistAnswer(
        activeExam!.id,
        question,
        answersRef.current[question.id],
        currentVersion,
      );
    }

    return queued ? queued : true;
  }

  async function flushAllAnswers() {
    if (!activeExam || activeExam.status === "submitted") return true;
    const results = await Promise.all(activeExam.questions.map(flushQuestion));
    return results.every(Boolean);
  }

  async function handleGenerate() {
    if (actionInFlightRef.current || questionTypes.length === 0) return;
    actionInFlightRef.current = true;
    setGenerating(true);
    setError("");

    try {
      const created = await createExam(
        {
          subject_id: subjectId,
          question_count: questionCount,
          difficulty,
          question_types: questionTypes,
        },
        token,
      );

      if (mountedRef.current) {
        initializeExam(created);
        await loadExamList();
      }
    } catch (generateError) {
      if (mountedRef.current) {
        setError(
          generateError instanceof Error
            ? generateError.message
            : "Klausur konnte nicht erstellt werden.",
        );
      }
    } finally {
      actionInFlightRef.current = false;
      if (mountedRef.current) setGenerating(false);
    }
  }

  async function handleOpen(examId: number) {
    if (actionInFlightRef.current) return;
    actionInFlightRef.current = true;
    setOpeningId(examId);
    setError("");

    try {
      const loaded = await getExam(examId, token);
      if (mountedRef.current) {
        initializeExam(loaded);

        if (loaded.status === "submitted") {
          await loadStoredGrade(loaded.id);
        }
      }
    } catch (openError) {
      if (mountedRef.current) {
        setError(
          openError instanceof Error
            ? openError.message
            : "Klausur konnte nicht geöffnet werden.",
        );
      }
    } finally {
      actionInFlightRef.current = false;
      if (mountedRef.current) setOpeningId(null);
    }
  }

  async function returnToOverview() {
    if (actionInFlightRef.current) return;
    actionInFlightRef.current = true;
    const saved = await flushAllAnswers();
    actionInFlightRef.current = false;

    if (!saved) return;

    examRef.current = null;
    gradeRequestRef.current += 1;
    setActiveExam(null);
    setExamGrade(null);
    setGradeLoading(false);
    setQuestionIndex(0);
    await loadExamList();
  }

  async function navigateTo(index: number) {
    if (!activeExam || !currentQuestion || actionInFlightRef.current) return;
    const boundedIndex = Math.max(0, Math.min(activeExam.questions.length - 1, index));
    if (boundedIndex === questionIndex) return;

    actionInFlightRef.current = true;
    const saved = await flushQuestion(currentQuestion);
    actionInFlightRef.current = false;

    if (saved && mountedRef.current) setQuestionIndex(boundedIndex);
  }

  async function prepareSubmit() {
    if (!activeExam || actionInFlightRef.current) return;
    actionInFlightRef.current = true;
    setSubmitting(true);
    const saved = await flushAllAnswers();
    actionInFlightRef.current = false;
    setSubmitting(false);

    if (saved && mountedRef.current) setSubmitDialogOpen(true);
  }

  async function handleSubmit() {
    if (!activeExam || actionInFlightRef.current) return;
    actionInFlightRef.current = true;
    setSubmitting(true);
    setError("");

    try {
      const saved = await flushAllAnswers();

      if (!saved) {
        setSubmitDialogOpen(false);
        return;
      }

      const submittedExam = await submitExam(activeExam.id, token);

      if (mountedRef.current) {
        initializeExam(submittedExam);
        setSubmitDialogOpen(false);
        await loadExamList();
      }
    } catch (submitError) {
      if (mountedRef.current) {
        setError(
          submitError instanceof Error
            ? submitError.message
            : "Klausur konnte nicht abgegeben werden.",
        );
      }
    } finally {
      actionInFlightRef.current = false;
      if (mountedRef.current) setSubmitting(false);
    }
  }

  async function handleGrade() {
    const exam = examRef.current;

    if (
      !exam
      || exam.status !== "submitted"
      || gradingInFlightRef.current
      || actionInFlightRef.current
    ) return;

    const requestId = ++gradeRequestRef.current;
    gradingInFlightRef.current = true;
    actionInFlightRef.current = true;
    setGrading(true);
    setError("");

    try {
      const createdGrade = await gradeExam(exam.id, token);

      if (
        mountedRef.current
        && gradeRequestRef.current === requestId
        && examRef.current?.id === exam.id
      ) {
        setExamGrade(createdGrade);
      }
    } catch (gradeError) {
      if (
        mountedRef.current
        && gradeRequestRef.current === requestId
        && examRef.current?.id === exam.id
      ) {
        setError(
          gradeError instanceof Error
            ? gradeError.message
            : "Klausur konnte nicht bewertet werden.",
        );
      }
    } finally {
      gradingInFlightRef.current = false;
      actionInFlightRef.current = false;

      if (
        mountedRef.current
        && gradeRequestRef.current === requestId
        && examRef.current?.id === exam.id
      ) {
        setGrading(false);
      }
    }
  }

  async function handleDelete() {
    if (!deleteTarget || actionInFlightRef.current) return;
    actionInFlightRef.current = true;
    setDeleting(true);
    setError("");

    try {
      await deleteExam(deleteTarget.id, token);

      if (mountedRef.current) {
        setExams((current) => current.filter((exam) => exam.id !== deleteTarget.id));
        setDeleteTarget(null);
      }
    } catch (deleteError) {
      if (mountedRef.current) {
        setError(
          deleteError instanceof Error
            ? deleteError.message
            : "Klausur konnte nicht gelöscht werden.",
        );
      }
    } finally {
      actionInFlightRef.current = false;
      if (mountedRef.current) setDeleting(false);
    }
  }

  function toggleQuestionType(questionType: ExamQuestionType) {
    setQuestionTypes((current) =>
      current.includes(questionType)
        ? current.filter((item) => item !== questionType)
        : [...current, questionType],
    );
  }

  if (loading) {
    return (
      <div className="grid min-h-96 place-items-center rounded-xl border bg-white" role="status">
        <Loader2 className="size-7 animate-spin text-blue-600" aria-hidden="true" />
        <span className="sr-only">Klausuren werden geladen</span>
      </div>
    );
  }

  if (activeExam && examGrade) {
    return (
      <ExamGradeResults
        grade={examGrade}
        onBack={() => void returnToOverview()}
      />
    );
  }

  if (activeExam && currentQuestion) {
    const readOnly = activeExam.status === "submitted";
    const answer = answers[currentQuestion.id] ?? initialAnswer(currentQuestion);
    const saveStatus = saveStatuses[currentQuestion.id] ?? "idle";

    return (
      <section className="overflow-hidden rounded-xl border bg-white shadow-sm">
        <header className="border-b bg-slate-50 px-4 py-4 sm:px-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex min-w-0 items-center gap-3">
              <Button variant="ghost" size="icon-sm" onClick={() => void returnToOverview()} aria-label="Zur Klausurübersicht">
                <ArrowLeft className="size-4" aria-hidden="true" />
              </Button>
              <div className="min-w-0">
                <h4 className="truncate font-semibold text-slate-950">{activeExam.title}</h4>
                <p className="mt-0.5 text-xs text-slate-500">
                  {difficultyLabels[activeExam.difficulty]} · {activeExam.question_count} Fragen
                </p>
              </div>
            </div>
            <span className={cn(
              "rounded-full px-3 py-1 text-xs font-semibold",
              readOnly
                ? "bg-emerald-100 text-emerald-700"
                : "bg-amber-100 text-amber-700",
            )}>
              {readOnly ? "Abgegeben" : "In Bearbeitung"}
            </span>
          </div>
        </header>

        {error && (
          <div role="alert" className="flex items-start gap-2 border-b border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
            <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <span className="flex-1">{error}</span>
            {saveStatus === "error" && !readOnly && (
              <Button variant="outline" size="sm" onClick={() => void flushQuestion(currentQuestion)}>
                Erneut versuchen
              </Button>
            )}
          </div>
        )}

        {readOnly && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-900 sm:px-6">
            <div>
              <p className="font-medium">Die Klausur wurde abgegeben und ist schreibgeschützt.</p>
              <p className="mt-0.5 text-xs text-blue-700">
                Starte die Bewertung, um Punkte, Musterlösungen und persönliches Feedback zu erhalten.
              </p>
            </div>
            {gradeLoading ? (
              <span className="flex items-center gap-2 text-sm font-medium" role="status">
                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                Bewertung wird geprüft …
              </span>
            ) : (
              <Button onClick={() => void handleGrade()} disabled={grading}>
                {grading ? (
                  <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                ) : (
                  <Award className="size-4" aria-hidden="true" />
                )}
                {grading ? "Klausur wird bewertet …" : "Klausur bewerten"}
              </Button>
            )}
          </div>
        )}

        <div className="grid xl:grid-cols-[15rem_minmax(0,1fr)]">
          <aside className="border-b bg-slate-50 p-4 xl:border-b-0 xl:border-r">
            <div className="flex items-center justify-between text-xs font-medium text-slate-600">
              <span>{answeredCount} von {activeExam.question_count} beantwortet</span>
              <span>{progressPercent} %</span>
            </div>
            <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-200">
              <div className="h-full rounded-full bg-blue-600 transition-all" style={{ width: `${progressPercent}%` }} />
            </div>
            <div className="mt-5 grid grid-cols-5 gap-2 xl:grid-cols-4">
              {activeExam.questions.map((question, index) => {
                const answered = isAnswered(question, answers[question.id]);
                return (
                  <button
                    key={question.id}
                    type="button"
                    onClick={() => void navigateTo(index)}
                    aria-label={`Frage ${index + 1}${answered ? ", beantwortet" : ", unbeantwortet"}`}
                    aria-current={index === questionIndex ? "step" : undefined}
                    className={cn(
                      "grid aspect-square place-items-center rounded-lg border text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500",
                      index === questionIndex
                        ? "border-blue-600 bg-blue-600 text-white"
                        : answered
                          ? "border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100"
                          : "bg-white text-slate-600 hover:bg-slate-100",
                    )}
                  >
                    {index + 1}
                  </button>
                );
              })}
            </div>
          </aside>

          <div className="min-w-0 p-4 sm:p-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-blue-700">
                  Frage {questionIndex + 1} von {activeExam.question_count}
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  {questionTypeLabels[currentQuestion.type]} · {currentQuestion.max_points} Maximalpunkte
                </p>
              </div>
              {!readOnly && <SaveIndicator status={saveStatus} />}
            </div>

            <h5 className="mt-5 text-lg font-semibold leading-8 text-slate-950 sm:text-xl">
              {currentQuestion.question}
            </h5>

            {currentQuestion.type === "open" ? (
              <textarea
                value={answer.text_answer ?? ""}
                onChange={(event) => updateAnswer(
                  currentQuestion,
                  { selected_answers: [], text_answer: event.target.value },
                  false,
                )}
                disabled={readOnly || submitting}
                maxLength={10_000}
                rows={10}
                placeholder="Formuliere hier deine Antwort …"
                className="mt-6 w-full resize-y rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm leading-6 text-slate-900 outline-none transition placeholder:text-slate-400 focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-50 disabled:text-slate-600"
              />
            ) : (
              <fieldset className="mt-6 space-y-3" disabled={readOnly || submitting}>
                <legend className="sr-only">Antwortmöglichkeiten</legend>
                {currentQuestion.options.map((option, optionIndex) => {
                  const selected = answer.selected_answers.includes(optionIndex);
                  return (
                    <label
                      key={optionIndex}
                      className={cn(
                        "flex cursor-pointer items-start gap-3 rounded-xl border px-4 py-3.5 text-sm transition",
                        selected
                          ? "border-blue-400 bg-blue-50 text-blue-950"
                          : "border-slate-200 bg-white text-slate-700 hover:border-slate-300 hover:bg-slate-50",
                        readOnly && "cursor-default",
                      )}
                    >
                      <input
                        type={currentQuestion.type === "single_choice" ? "radio" : "checkbox"}
                        name={`question-${currentQuestion.id}`}
                        checked={selected}
                        onChange={() => {
                          const selectedAnswers = currentQuestion.type === "single_choice"
                            ? [optionIndex]
                            : selected
                              ? answer.selected_answers.filter((index) => index !== optionIndex)
                              : [...answer.selected_answers, optionIndex].sort();
                          updateAnswer(
                            currentQuestion,
                            { selected_answers: selectedAnswers, text_answer: null },
                            true,
                          );
                        }}
                        className="mt-0.5 size-4 accent-blue-600"
                      />
                      <span><span className="mr-2 font-semibold">{String.fromCharCode(65 + optionIndex)}.</span>{option}</span>
                    </label>
                  );
                })}
              </fieldset>
            )}

            <div className="mt-6 flex flex-wrap gap-2 text-xs text-slate-500">
              {currentQuestion.sources.map((source) => (
                <span key={`${source.document_id}-${source.pages.join("-")}`} className="rounded-full border bg-slate-50 px-2.5 py-1">
                  {source.filename} · S. {source.pages.join(", ")}
                </span>
              ))}
            </div>

            <div className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t pt-5">
              <Button variant="outline" onClick={() => void navigateTo(questionIndex - 1)} disabled={questionIndex === 0 || submitting}>
                <ChevronLeft className="size-4" aria-hidden="true" />
                Zurück
              </Button>
              <div className="flex gap-3">
                {!readOnly && (
                  <Button variant="outline" onClick={() => void prepareSubmit()} disabled={submitting}>
                    {submitting ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <ClipboardCheck className="size-4" aria-hidden="true" />}
                    Klausur abgeben
                  </Button>
                )}
                <Button onClick={() => void navigateTo(questionIndex + 1)} disabled={questionIndex === activeExam.questions.length - 1 || submitting}>
                  Weiter
                  <ChevronRight className="size-4" aria-hidden="true" />
                </Button>
              </div>
            </div>
          </div>
        </div>

        <AlertDialog open={submitDialogOpen} onOpenChange={(open) => !submitting && setSubmitDialogOpen(open)}>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Klausur endgültig abgeben?</AlertDialogTitle>
              <AlertDialogDescription>
                {unansweredCount > 0
                  ? `${unansweredCount} Frage${unansweredCount === 1 ? " ist" : "n sind"} noch unbeantwortet. `
                  : "Alle Fragen sind beantwortet. "}
                Nach der Abgabe können Antworten nicht mehr verändert werden.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel className={buttonVariants({ variant: "outline" })} disabled={submitting}>Weiter bearbeiten</AlertDialogCancel>
              <AlertDialogAction onClick={(event) => { event.preventDefault(); void handleSubmit(); }} disabled={submitting}>
                {submitting && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
                Endgültig abgeben
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </section>
    );
  }

  return (
    <section className="overflow-hidden rounded-xl border bg-white shadow-sm">
      <header className="border-b px-4 py-4 sm:px-5">
        <div className="flex items-start gap-3">
          <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-blue-100 text-blue-700">
            <ClipboardCheck className="size-5" aria-hidden="true" />
          </span>
          <div>
            <h4 className="font-semibold text-slate-950">Klausurmodus</h4>
            <p className="mt-1 text-sm text-slate-500">Erstelle und bearbeite Übungsklausuren für {subjectName}.</p>
          </div>
        </div>
      </header>

      {error && (
        <div role="alert" className="flex items-start gap-2 border-b border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {error}
        </div>
      )}

      <div className="grid xl:grid-cols-[22rem_minmax(0,1fr)]">
        <div className="border-b bg-slate-50 p-4 sm:p-5 xl:border-b-0 xl:border-r">
          <h5 className="font-semibold text-slate-900">Neue Klausur</h5>
          <p className="mt-1 text-xs leading-5 text-slate-500">Die Generierung kann abhängig vom Umfang der Unterlagen etwas dauern.</p>

          <div className="mt-5 space-y-4">
            <label className="block text-sm font-medium text-slate-700">
              Fragenanzahl
              <select
                value={questionCount}
                onChange={(event) => setQuestionCount(Number(event.target.value) as 5 | 10 | 15 | 20)}
                disabled={generating}
                className="mt-1.5 w-full rounded-lg border bg-white px-3 py-2 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
              >
                {[5, 10, 15, 20].map((count) => <option key={count} value={count}>{count} Fragen</option>)}
              </select>
            </label>

            <label className="block text-sm font-medium text-slate-700">
              Schwierigkeit
              <select
                value={difficulty}
                onChange={(event) => setDifficulty(event.target.value as ExamDifficulty)}
                disabled={generating}
                className="mt-1.5 w-full rounded-lg border bg-white px-3 py-2 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
              >
                {Object.entries(difficultyLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>

            <fieldset>
              <legend className="text-sm font-medium text-slate-700">Fragetypen</legend>
              <div className="mt-2 space-y-2">
                {(Object.keys(questionTypeLabels) as ExamQuestionType[]).map((questionType) => (
                  <label key={questionType} className="flex items-center gap-2 rounded-lg border bg-white px-3 py-2 text-sm text-slate-700">
                    <input
                      type="checkbox"
                      checked={questionTypes.includes(questionType)}
                      onChange={() => toggleQuestionType(questionType)}
                      disabled={generating}
                      className="size-4 accent-blue-600"
                    />
                    {questionTypeLabels[questionType]}
                  </label>
                ))}
              </div>
            </fieldset>

            {questionTypes.length === 0 && <p className="text-xs text-red-600">Wähle mindestens einen Fragetyp aus.</p>}

            <Button className="w-full" onClick={() => void handleGenerate()} disabled={generating || questionTypes.length === 0}>
              {generating ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <Sparkles className="size-4" aria-hidden="true" />}
              {generating ? "Klausur wird generiert …" : "Klausur generieren"}
            </Button>
          </div>
        </div>

        <div className="min-w-0 p-4 sm:p-5">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h5 className="font-semibold text-slate-900">Gespeicherte Klausuren</h5>
              <p className="mt-1 text-xs text-slate-500">{exams.length} Klausuren</p>
            </div>
          </div>

          {exams.length === 0 ? (
            <div className="grid min-h-72 place-items-center text-center">
              <div className="max-w-sm">
                <FileQuestion className="mx-auto size-10 text-slate-400" aria-hidden="true" />
                <h6 className="mt-4 font-semibold text-slate-800">Noch keine Klausur</h6>
                <p className="mt-2 text-sm leading-6 text-slate-500">Konfiguriere links deine erste Übungsklausur.</p>
              </div>
            </div>
          ) : (
            <ul className="mt-4 space-y-3">
              {exams.map((exam) => (
                <li key={exam.id} className="rounded-xl border bg-white p-4 shadow-sm">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h6 className="truncate font-semibold text-slate-900">{exam.title}</h6>
                      <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
                        <span className="flex items-center gap-1"><Clock3 className="size-3.5" aria-hidden="true" />{formatExamDate(exam.created_at)}</span>
                        <span>{exam.question_count} Fragen</span>
                        <span>{difficultyLabels[exam.difficulty]}</span>
                      </p>
                    </div>
                    <span className={cn(
                      "rounded-full px-2.5 py-1 text-xs font-semibold",
                      exam.status === "submitted"
                        ? "bg-emerald-100 text-emerald-700"
                        : "bg-amber-100 text-amber-700",
                    )}>
                      {exam.status === "submitted" ? "Abgegeben" : "In Bearbeitung"}
                    </span>
                  </div>
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t pt-3">
                    <p className="text-xs text-slate-500">{exam.answered_count} von {exam.question_count} beantwortet</p>
                    <div className="flex gap-2">
                      <Button variant="outline" size="sm" onClick={() => void handleOpen(exam.id)} disabled={openingId !== null || deleting}>
                        {openingId === exam.id && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
                        {exam.status === "submitted" ? "Ansehen" : exam.answered_count > 0 ? "Fortsetzen" : "Starten"}
                      </Button>
                      <Button variant="ghost" size="icon-sm" onClick={() => setDeleteTarget(exam)} disabled={openingId !== null || deleting} aria-label={`${exam.title} löschen`} className="hover:bg-red-50 hover:text-red-600">
                        <Trash2 className="size-4" aria-hidden="true" />
                      </Button>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <AlertDialog open={deleteTarget !== null} onOpenChange={(open) => !open && !deleting && setDeleteTarget(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Klausur wirklich löschen?</AlertDialogTitle>
            <AlertDialogDescription>
              „{deleteTarget?.title}“ und alle gespeicherten Antworten werden dauerhaft gelöscht.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className={buttonVariants({ variant: "outline" })} disabled={deleting}>Abbrechen</AlertDialogCancel>
            <AlertDialogAction className={buttonVariants({ variant: "destructive" })} onClick={(event) => { event.preventDefault(); void handleDelete(); }} disabled={deleting}>
              {deleting && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
              Klausur löschen
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}

function formatPoints(value: number) {
  return new Intl.NumberFormat("de-DE", {
    maximumFractionDigits: 2,
  }).format(value);
}

function ExamGradeResults({
  grade,
  onBack,
}: {
  grade: ExamGrade;
  onBack: () => void;
}) {
  const percentage = Math.max(0, Math.min(100, grade.percentage));

  return (
    <section className="overflow-hidden rounded-xl border bg-white shadow-sm">
      <header className="border-b bg-slate-50 px-4 py-4 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <Button variant="ghost" size="icon-sm" onClick={onBack} aria-label="Zur Klausurübersicht">
              <ArrowLeft className="size-4" aria-hidden="true" />
            </Button>
            <div className="min-w-0">
              <h4 className="truncate font-semibold text-slate-950">{grade.title}</h4>
              <p className="mt-0.5 text-xs text-slate-500">
                Bewertet am {formatExamDate(grade.graded_at)}
              </p>
            </div>
          </div>
          <span className="rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-700">
            Bewertung abgeschlossen
          </span>
        </div>
      </header>

      <div className="p-4 sm:p-6">
        <div className="rounded-2xl border border-blue-200 bg-blue-50 p-5 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-5">
            <div>
              <div className="flex items-center gap-2 text-blue-800">
                <Award className="size-5" aria-hidden="true" />
                <h5 className="font-semibold">Gesamtergebnis</h5>
              </div>
              <p className="mt-3 text-3xl font-bold tracking-tight text-slate-950">
                {formatPoints(grade.awarded_points)} von {formatPoints(grade.max_points)} Punkten
              </p>
            </div>
            <div className="rounded-xl bg-white px-5 py-3 text-center shadow-sm ring-1 ring-blue-100">
              <p className="text-3xl font-bold text-blue-700">{formatPoints(grade.percentage)} %</p>
              <p className="mt-1 text-xs font-medium text-slate-500">
                {grade.graded_question_count} Fragen bewertet
              </p>
            </div>
          </div>
          <div className="mt-5 h-2.5 overflow-hidden rounded-full bg-blue-100" aria-label={`${formatPoints(grade.percentage)} Prozent erreicht`}>
            <div className="h-full rounded-full bg-blue-600" style={{ width: `${percentage}%` }} />
          </div>
        </div>

        <div className="mt-6 space-y-5">
          {grade.questions.map((question, index) => (
            <QuestionGradeCard key={question.question_id} question={question} index={index} />
          ))}
        </div>
      </div>
    </section>
  );
}

function QuestionGradeCard({
  question,
  index,
}: {
  question: ExamQuestionGrade;
  index: number;
}) {
  const selectedAnswers = new Set(question.student_answer.selected_answers);
  const correctAnswers = new Set(question.correct_answers);

  return (
    <article className="overflow-hidden rounded-xl border bg-white">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b bg-slate-50 px-4 py-4 sm:px-5">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-wide text-blue-700">
            Frage {index + 1} · {questionTypeLabels[question.type]}
          </p>
          <h6 className="mt-2 font-semibold leading-6 text-slate-950">{question.question}</h6>
        </div>
        <span className="shrink-0 rounded-full bg-blue-100 px-3 py-1 text-sm font-bold text-blue-800">
          {formatPoints(question.awarded_points)} / {formatPoints(question.max_points)} Punkte
        </span>
      </header>

      <div className="space-y-5 p-4 sm:p-5">
        {question.type === "open" ? (
          <div className="grid gap-4 lg:grid-cols-2">
            <ResultTextBlock
              title="Deine Antwort"
              content={question.student_answer.text_answer?.trim() || "Nicht beantwortet."}
            />
            <ResultTextBlock title="Musterlösung" content={question.sample_answer} accent />
          </div>
        ) : (
          <div>
            <p className="text-sm font-semibold text-slate-800">Antwortoptionen</p>
            <div className="mt-3 space-y-2">
              {question.options.map((option, optionIndex) => {
                const selected = selectedAnswers.has(optionIndex);
                const correct = correctAnswers.has(optionIndex);

                return (
                  <div
                    key={optionIndex}
                    className={cn(
                      "flex flex-wrap items-start justify-between gap-2 rounded-lg border px-3 py-3 text-sm",
                      correct
                        ? "border-emerald-200 bg-emerald-50 text-emerald-950"
                        : selected
                          ? "border-red-200 bg-red-50 text-red-900"
                          : "border-slate-200 text-slate-600",
                    )}
                  >
                    <span>
                      <span className="mr-2 font-semibold">{String.fromCharCode(65 + optionIndex)}.</span>
                      {option}
                    </span>
                    <span className="flex flex-wrap gap-1.5">
                      {correct && <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-semibold text-emerald-700">Richtig</span>}
                      {selected && <span className={cn("rounded-full px-2 py-0.5 text-xs font-semibold", correct ? "bg-blue-100 text-blue-700" : "bg-red-100 text-red-700")}>Deine Auswahl</span>}
                    </span>
                  </div>
                );
              })}
            </div>
            {selectedAnswers.size === 0 && (
              <p className="mt-2 text-xs text-slate-500">Du hast keine Antwort ausgewählt.</p>
            )}
            <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50/60 p-3">
              <p className="text-xs font-semibold uppercase tracking-wide text-emerald-700">Musterlösung</p>
              <MarkdownContent content={question.sample_answer} className="mt-1 text-sm text-slate-700" />
            </div>
          </div>
        )}

        <div className="rounded-lg border border-blue-200 bg-blue-50/60 p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-blue-700">Feedback</p>
          <MarkdownContent content={question.feedback} className="mt-1 text-sm text-slate-700" />
        </div>

        {(question.strengths.length > 0 || question.improvements.length > 0) && (
          <div className="grid gap-4 md:grid-cols-2">
            {question.strengths.length > 0 && (
              <FeedbackList title="Stärken" items={question.strengths} tone="positive" />
            )}
            {question.improvements.length > 0 && (
              <FeedbackList title="Verbesserungsmöglichkeiten" items={question.improvements} tone="neutral" />
            )}
          </div>
        )}

        {question.sources.length > 0 && (
          <div className="flex flex-wrap gap-2 border-t pt-4 text-xs text-slate-500">
            {question.sources.map((source) => (
              <span key={`${source.document_id}-${source.filename}-${source.pages.join("-")}`} className="rounded-full border bg-slate-50 px-2.5 py-1">
                {source.filename} · S. {source.pages.join(", ")}
              </span>
            ))}
          </div>
        )}
      </div>
    </article>
  );
}

function ResultTextBlock({
  title,
  content,
  accent = false,
}: {
  title: string;
  content: string;
  accent?: boolean;
}) {
  return (
    <div className={cn("rounded-lg border p-4", accent ? "border-emerald-200 bg-emerald-50/60" : "bg-slate-50")}>
      <p className={cn("text-xs font-semibold uppercase tracking-wide", accent ? "text-emerald-700" : "text-slate-500")}>{title}</p>
      <MarkdownContent content={content} className="mt-1 text-sm text-slate-700" />
    </div>
  );
}

function FeedbackList({
  title,
  items,
  tone,
}: {
  title: string;
  items: string[];
  tone: "positive" | "neutral";
}) {
  return (
    <div className={cn("rounded-lg border p-4", tone === "positive" ? "border-emerald-200 bg-emerald-50/60" : "border-amber-200 bg-amber-50/60")}>
      <p className={cn("text-sm font-semibold", tone === "positive" ? "text-emerald-800" : "text-amber-800")}>{title}</p>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-6 text-slate-700">
        {items.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}
      </ul>
    </div>
  );
}

function SaveIndicator({ status }: { status: SaveStatus }) {
  if (status === "saving" || status === "dirty") {
    return (
      <span className="flex items-center gap-1.5 text-xs font-medium text-amber-700" role="status">
        <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
        Speichert …
      </span>
    );
  }

  if (status === "error") {
    return (
      <span className="flex items-center gap-1.5 text-xs font-medium text-red-700">
        <CircleAlert className="size-3.5" aria-hidden="true" />
        Nicht gespeichert
      </span>
    );
  }

  if (status === "saved") {
    return (
      <span className="flex items-center gap-1.5 text-xs font-medium text-emerald-700">
        <CheckCircle2 className="size-3.5" aria-hidden="true" />
        Gespeichert
      </span>
    );
  }

  return (
    <span className="flex items-center gap-1.5 text-xs text-slate-400">
      <Save className="size-3.5" aria-hidden="true" />
      Noch unbeantwortet
    </span>
  );
}
