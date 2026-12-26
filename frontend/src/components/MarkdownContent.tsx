import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { cn } from "@/lib/utils";
import { remarkChatCitations, type NumberedChatSource } from "@/lib/chatSources";

interface MarkdownContentProps {
  content: string;
  className?: string;
  sources?: NumberedChatSource[];
}

export default function MarkdownContent({ content, className, sources }: MarkdownContentProps) {
  return (
    <div className={className}>
      <ReactMarkdown
        remarkPlugins={sources?.length ? [remarkGfm, [remarkChatCitations, sources]] : [remarkGfm]}
        components={{
          h1: ({ children }) => <h1 className="mb-3 mt-5 text-xl font-bold first:mt-0">{children}</h1>,
          h2: ({ children }) => <h2 className="mb-2 mt-5 text-lg font-bold first:mt-0">{children}</h2>,
          h3: ({ children }) => <h3 className="mb-2 mt-4 font-semibold first:mt-0">{children}</h3>,
          p: ({ children }) => <p className="my-2 leading-7 first:mt-0 last:mb-0">{children}</p>,
          ul: ({ children }) => <ul className="my-3 list-disc space-y-1 pl-5">{children}</ul>,
          ol: ({ children }) => <ol className="my-3 list-decimal space-y-1 pl-5">{children}</ol>,
          blockquote: ({ children }) => (
            <blockquote className="my-3 border-l-4 border-blue-200 pl-4 text-slate-600">{children}</blockquote>
          ),
          a: ({ children, href }) => {
            const source = sources?.find((item) => href === `#${item.id}`);
            if (source) {
              return (
                <button
                  type="button"
                  aria-controls={source.id}
                  className="inline rounded bg-blue-50 px-1 text-sm font-medium text-blue-700 underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-blue-600"
                  onClick={() => {
                    const panel = document.getElementById(source.id);
                    if (!(panel instanceof HTMLDetailsElement)) return;
                    panel.open = true;
                    panel.querySelector("summary")?.focus({ preventScroll: true });
                    panel.scrollIntoView({ block: "nearest" });
                  }}
                >
                  {children}
                </button>
              );
            }
            return (
              <a
                href={href}
                target="_blank"
                rel="noopener noreferrer"
                className="font-medium text-blue-700 underline decoration-blue-300 underline-offset-2 hover:decoration-blue-600"
              >
                {children}
              </a>
            );
          },
          pre: ({ children }) => (
            <pre className="my-3 overflow-x-auto rounded-lg bg-slate-950 p-4 text-sm leading-6 text-slate-100">
              {children}
            </pre>
          ),
          code: ({ children, className: codeClassName }) => (
            <code
              className={cn(
                codeClassName,
                "rounded bg-slate-100 px-1.5 py-0.5 font-mono text-sm text-slate-900",
                codeClassName?.startsWith("language-") && "bg-transparent p-0 text-inherit",
              )}
            >
              {children}
            </code>
          ),
          table: ({ children }) => (
            <div className="my-4 overflow-x-auto rounded-lg border">
              <table className="w-full border-collapse text-left text-sm">{children}</table>
            </div>
          ),
          th: ({ children }) => <th className="border-b bg-slate-50 px-3 py-2 font-semibold">{children}</th>,
          td: ({ children }) => <td className="border-b px-3 py-2 align-top last:border-b-0">{children}</td>,
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
