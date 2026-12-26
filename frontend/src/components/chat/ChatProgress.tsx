import { Check, CircleAlert, Loader2, Minus, TriangleAlert } from "lucide-react";

import type { ChatProgressStep } from "@/services/chatSend";

const icons = {
  running: Loader2,
  completed: Check,
  skipped: Minus,
  warning: TriangleAlert,
  failed: CircleAlert,
};
const colors = {
  running: "text-blue-700 motion-safe:animate-spin",
  completed: "text-emerald-700",
  skipped: "text-slate-500",
  warning: "text-amber-700",
  failed: "text-red-700",
};
const labels = {
  running: "Läuft",
  completed: "Abgeschlossen",
  skipped: "Übersprungen",
  warning: "Hinweis",
  failed: "Fehlgeschlagen",
};

function Steps({ steps }: { steps: ChatProgressStep[] }) {
  return (
    <ol className="space-y-1.5 px-3 py-2.5 text-left text-xs leading-5 text-slate-700">
      {steps.map((step) => {
        const Icon = icons[step.status];
        return (
          <li key={step.key} className="flex items-start gap-2">
            <Icon className={`mt-0.5 size-3.5 shrink-0 ${colors[step.status]}`} aria-hidden="true" />
            <span>
              <span className="sr-only">{labels[step.status]} · </span>
              {step.message}
              {step.retryMessage && step.retryMessage !== step.message && (
                <span className="mt-1.5 block text-amber-800 dark:text-amber-300">{step.retryMessage}</span>
              )}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

export default function ChatProgress({ steps, complete }: { steps: ChatProgressStep[]; complete?: boolean }) {
  if (!steps.length) return null;
  return complete ? (
    <details className="mt-2 rounded-lg border bg-white/80 text-left">
      <summary className="cursor-pointer rounded-md px-3 py-2 text-xs font-medium text-slate-600 focus-visible:outline-2 focus-visible:outline-blue-500">
        Verarbeitung abgeschlossen
      </summary>
      <Steps steps={steps} />
    </details>
  ) : (
    <div className="mt-2 rounded-lg border bg-white/80">
      <Steps steps={steps} />
    </div>
  );
}
