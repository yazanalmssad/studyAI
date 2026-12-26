import { BookOpen, ChevronRight, ExternalLink, Globe } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { safeSourceUrl, type NumberedChatSource } from "@/lib/chatSources";
import type { ChatWebSource } from "@/services/api";

function WebExcerpt({ text }: { text: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      skipHtml
      disallowedElements={["img"]}
      components={{ a: ({ children }) => <span>{children}</span> }}
    >
      {text}
    </ReactMarkdown>
  );
}

function WebSource({ id, label, source }: { id: string; label: string; source: ChatWebSource }) {
  const url = safeSourceUrl(source.url);

  return (
    <details id={id} className="group min-w-0 scroll-m-3 rounded-lg border bg-card text-sm text-card-foreground">
      <summary className="cursor-pointer list-none rounded-lg px-3 py-2.5 focus-visible:outline-2 focus-visible:outline-ring">
        <span className="flex items-center gap-2 text-xs text-muted-foreground">
          <span className="inline-flex shrink-0 items-center gap-1 rounded bg-accent px-1.5 py-0.5 font-semibold text-accent-foreground">
            <Globe className="size-3.5" aria-hidden="true" />
            [{label}]
          </span>
          {url && <span className="truncate">{url.hostname}</span>}
        </span>
        <span className="mt-1 block break-words font-semibold">{source.title}</span>
        <div className="mt-1 line-clamp-4 break-words text-xs leading-5 text-muted-foreground group-open:hidden [&_*]:inline [&_*]:text-inherit">
          <WebExcerpt text={source.text} />
        </div>
        <span className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-primary">
          <ChevronRight className="size-3.5 group-open:rotate-90" aria-hidden="true" />
          <span className="group-open:hidden">Mehr anzeigen</span>
          <span className="hidden group-open:inline">Weniger anzeigen</span>
        </span>
      </summary>
      <div className="space-y-2 border-t bg-muted/40 px-3 py-3">
        <div className="space-y-2 overflow-x-auto break-words leading-6 [&_h1]:font-semibold [&_h2]:font-semibold [&_h3]:font-semibold [&_h4]:font-semibold [&_h5]:font-semibold [&_h6]:font-semibold [&_ol]:list-decimal [&_ol]:pl-5 [&_pre]:overflow-x-auto [&_ul]:list-disc [&_ul]:pl-5">
          <WebExcerpt text={source.text} />
        </div>
        {url && (
          <a href={url.href} target="_blank" rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-primary underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-ring">
            Originalquelle öffnen
            <ExternalLink className="size-3.5" aria-hidden="true" />
          </a>
        )}
      </div>
    </details>
  );
}

export default function ChatSources({ sources }: { sources: NumberedChatSource[] }) {
  if (!sources.length) return null;

  return (
    <div className="mt-3 space-y-2 text-left">
      <p className="flex items-center gap-2 text-sm font-semibold text-slate-700">
        <BookOpen className="size-4 text-blue-600" aria-hidden="true" />
        Quellen
      </p>
      {sources.map(({ id, label, source }) => {
        if (source.type === "web") return <WebSource key={id} id={id} label={label} source={source} />;
        return (
          <details id={id} key={id} className="group min-w-0 scroll-m-3 rounded-lg border bg-white text-sm">
            <summary className="flex cursor-pointer list-none items-start gap-2 rounded-md px-3 py-2.5 font-medium text-slate-700 focus-visible:outline-2 focus-visible:outline-blue-500">
              <BookOpen className="mt-0.5 size-4 shrink-0 text-blue-700" aria-hidden="true" />
              <span className="min-w-0 flex-1 break-words">
                <span className="text-blue-700">[{label}]</span>{" "}
                {source.filename} · Seite {source.page}
              </span>
              <ChevronRight className="mt-0.5 size-4 shrink-0 text-slate-400 group-open:rotate-90" aria-hidden="true" />
            </summary>
            <div className="space-y-2 border-t bg-slate-50 px-3 py-3 leading-6 text-slate-600">
              <p className="whitespace-pre-wrap break-words">{source.text}</p>
            </div>
          </details>
        );
      })}
    </div>
  );
}
