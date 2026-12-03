import {
  Bot,
  BookOpen,
  CircleAlert,
  Loader2,
  MessageSquareText,
  Pencil,
  Plus,
  Send,
  Sparkles,
  Trash2,
} from "lucide-react";
import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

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
  createChat,
  deleteChat,
  getChat,
  getSubjectChats,
  renameChat,
  sendChatMessage,
  type Chat,
  type ChatDetail,
  type ChatMessage,
} from "@/services/api";

interface ChatSectionProps {
  subjectId: number;
  subjectName: string;
  token: string;
}

function formatChatDate(date: string) {
  return new Intl.DateTimeFormat("de-DE", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(date));
}

function formatMessageTime(date: string) {
  return new Intl.DateTimeFormat("de-DE", {
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(date));
}

function MarkdownMessage({ content }: { content: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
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
        a: ({ children, href }) => (
          <a
            href={href}
            target="_blank"
            rel="noreferrer"
            className="font-medium text-blue-700 underline decoration-blue-300 underline-offset-2 hover:decoration-blue-600"
          >
            {children}
          </a>
        ),
        pre: ({ children }) => (
          <pre className="my-3 overflow-x-auto rounded-lg bg-slate-950 p-4 text-sm leading-6 text-slate-100">
            {children}
          </pre>
        ),
        code: ({ children, className }) => (
          <code
            className={cn(
              className,
              "rounded bg-slate-100 px-1.5 py-0.5 font-mono text-sm text-slate-900",
              className?.startsWith("language-") && "bg-transparent p-0 text-inherit",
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
  );
}

function MessageBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === "user";

  return (
    <article className={cn("flex gap-3", isUser && "justify-end")}>
      {!isUser && (
        <span className="mt-1 grid size-8 shrink-0 place-items-center rounded-lg bg-blue-600 text-white">
          <Bot className="size-4" aria-hidden="true" />
        </span>
      )}

      <div className={cn("max-w-[88%] sm:max-w-[80%]", isUser && "text-right")}>
        <div
          className={cn(
            "rounded-2xl px-4 py-3 text-left text-base shadow-sm",
            isUser
              ? "rounded-br-md bg-blue-600 text-white"
              : "rounded-bl-md border bg-white text-slate-800",
          )}
        >
          {isUser ? (
            <p className="whitespace-pre-wrap leading-7">{message.content}</p>
          ) : (
            <MarkdownMessage content={message.content} />
          )}
        </div>

        {!isUser && message.sources.length > 0 && (
          <div className="mt-3 space-y-2 text-left">
            <p className="flex items-center gap-2 text-sm font-semibold text-slate-700">
              <BookOpen className="size-4 text-blue-600" aria-hidden="true" />
              Quellen
            </p>
            {message.sources.map((source, index) => (
              <details key={`${source.chunk_id}-${index}`} className="group rounded-lg border bg-white text-sm">
                <summary className="cursor-pointer list-none px-3 py-2.5 font-medium text-slate-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500">
                  <span className="text-blue-700">[Quelle {index + 1}]</span>{" "}
                  {source.filename} · Seite {source.page}
                </summary>
                <p className="border-t bg-slate-50 px-3 py-3 leading-6 text-slate-600">
                  {source.text}
                </p>
              </details>
            ))}
          </div>
        )}

        <time dateTime={message.created_at} className="mt-1.5 block text-xs text-slate-400">
          {formatMessageTime(message.created_at)}
        </time>
      </div>
    </article>
  );
}

export default function ChatSection({ subjectId, subjectName, token }: ChatSectionProps) {
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const mountedRef = useRef(true);
  const activeChatIdRef = useRef<number | null>(null);

  const [chats, setChats] = useState<Chat[]>([]);
  const [activeChatId, setActiveChatId] = useState<number | null>(null);
  const [activeChat, setActiveChat] = useState<ChatDetail | null>(null);
  const [draft, setDraft] = useState("");
  const [loadingChats, setLoadingChats] = useState(true);
  const [loadingChat, setLoadingChat] = useState(true);
  const [sending, setSending] = useState(false);
  const [actionLoading, setActionLoading] = useState(false);
  const [error, setError] = useState("");

  const [createOpen, setCreateOpen] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [renameTarget, setRenameTarget] = useState<Chat | null>(null);
  const [renameTitle, setRenameTitle] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<Chat | null>(null);

  useEffect(() => {
    mountedRef.current = true;

    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    activeChatIdRef.current = activeChatId;
  }, [activeChatId]);

  useEffect(() => {
    let active = true;

    getSubjectChats(subjectId, token)
      .then((data) => {
        if (active) {
          setChats(data);
          setActiveChatId(data[0]?.id ?? null);
          setError("");
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Chats konnten nicht geladen werden.");
        }
      })
      .finally(() => {
        if (active) setLoadingChats(false);
      });

    return () => {
      active = false;
    };
  }, [subjectId, token]);

  useEffect(() => {
    if (activeChatId === null) return;

    let active = true;

    getChat(activeChatId, token)
      .then((data) => {
        if (active) {
          setActiveChat(data);
          setError("");
        }
      })
      .catch((err) => {
        if (active) {
          setActiveChat(null);
          setActiveChatId(null);
          setError(err instanceof Error ? err.message : "Chat konnte nicht geladen werden.");
        }
      })
      .finally(() => {
        if (active) setLoadingChat(false);
      });

    return () => {
      active = false;
    };
  }, [activeChatId, token]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ block: "end" });
  }, [activeChat?.messages.length, loadingChat, sending]);

  function selectChat(chatId: number) {
    if (chatId === activeChatId || sending) return;
    setActiveChatId(chatId);
    setActiveChat(null);
    setLoadingChat(true);
    setError("");
  }

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const title = newTitle.trim();
    if (!title || actionLoading) return;

    try {
      setActionLoading(true);
      setError("");
      const created = await createChat(subjectId, title, token);
      setChats((current) => [created, ...current]);
      setNewTitle("");
      setCreateOpen(false);
      setActiveChatId(created.id);
      setActiveChat(null);
      setLoadingChat(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Chat konnte nicht erstellt werden.");
    } finally {
      setActionLoading(false);
    }
  }

  function openRenameDialog(chat: Chat) {
    setRenameTarget(chat);
    setRenameTitle(chat.title);
  }

  async function handleRename(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const title = renameTitle.trim();
    if (!renameTarget || !title || title === renameTarget.title || actionLoading) return;

    try {
      setActionLoading(true);
      setError("");
      const updated = await renameChat(renameTarget.id, title, token);
      setChats((current) =>
        current
          .map((chat) => (chat.id === updated.id ? updated : chat))
          .sort(
            (left, right) =>
              new Date(right.updated_at).getTime() - new Date(left.updated_at).getTime(),
          ),
      );
      setActiveChat((current) => (current?.id === updated.id ? { ...current, ...updated } : current));
      setRenameTarget(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Chat konnte nicht umbenannt werden.");
    } finally {
      setActionLoading(false);
    }
  }

  async function handleDelete() {
    if (!deleteTarget || actionLoading) return;

    try {
      setActionLoading(true);
      setError("");
      await deleteChat(deleteTarget.id, token);
      const remaining = chats.filter((chat) => chat.id !== deleteTarget.id);
      setChats(remaining);

      if (activeChatId === deleteTarget.id) {
        const nextChatId = remaining[0]?.id ?? null;
        setActiveChatId(nextChatId);
        setActiveChat(null);
        setLoadingChat(nextChatId !== null);
      }

      setDeleteTarget(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Chat konnte nicht gelöscht werden.");
    } finally {
      setActionLoading(false);
    }
  }

  async function handleSend(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const content = draft.trim();
    const targetChatId = activeChatId;
    if (!content || targetChatId === null || sending) return;

    try {
      setSending(true);
      setError("");
      const exchange = await sendChatMessage(targetChatId, content, token);

      // Bei einem Fach- oder Chatwechsel darf die Antwort nicht in der
      // inzwischen geöffneten Unterhaltung erscheinen.
      if (!mountedRef.current || activeChatIdRef.current !== targetChatId) return;

      setActiveChat((current) => {
        if (!current || current.id !== targetChatId) return current;
        return {
          ...current,
          messages: [
            ...current.messages,
            exchange.user_message,
            exchange.assistant_message,
          ],
        };
      });
      setDraft("");

      const activityDate = exchange.assistant_message.created_at;
      setChats((current) => {
        const updated = current.map((chat) =>
          chat.id === targetChatId ? { ...chat, updated_at: activityDate } : chat,
        );
        return updated.sort(
          (left, right) =>
            new Date(right.updated_at).getTime() - new Date(left.updated_at).getTime(),
        );
      });
    } catch (err) {
      if (mountedRef.current && activeChatIdRef.current === targetChatId) {
        setError(err instanceof Error ? err.message : "Nachricht konnte nicht gesendet werden.");
      }
    } finally {
      if (mountedRef.current) setSending(false);
    }
  }

  function handleComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  return (
    <section aria-labelledby={`chat-heading-${subjectId}`} className="overflow-hidden rounded-xl border bg-white shadow-sm">
      {error && (
        <div role="alert" className="flex items-start gap-2 border-b border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {error}
        </div>
      )}
      <div className="grid min-h-[38rem] lg:grid-cols-[18rem_minmax(0,1fr)]">
        <aside className="flex max-h-64 flex-col border-b bg-slate-50 lg:max-h-[44rem] lg:border-b-0 lg:border-r">
          <div className="flex items-center justify-between gap-3 border-b p-4">
            <div className="min-w-0">
              <h4 id={`chat-heading-${subjectId}`} className="font-semibold text-slate-950">KI-Chats</h4>
              <p className="truncate text-xs text-slate-500">{subjectName}</p>
            </div>
            <Button size="icon-sm" onClick={() => setCreateOpen(true)} aria-label="Neuen Chat erstellen">
              <Plus className="size-4" aria-hidden="true" />
            </Button>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-2">
            {loadingChats ? (
              <div className="space-y-2 p-2" aria-label="Chats werden geladen">
                {[0, 1, 2].map((item) => (
                  <div key={item} className="h-14 animate-pulse rounded-lg bg-slate-200" />
                ))}
              </div>
            ) : chats.length === 0 ? (
              <div className="px-3 py-8 text-center">
                <MessageSquareText className="mx-auto size-6 text-slate-400" aria-hidden="true" />
                <p className="mt-3 text-sm font-medium text-slate-700">Noch kein Chat</p>
                <p className="mt-1 text-xs leading-5 text-slate-500">Erstelle deinen ersten Lernchat.</p>
                <Button size="sm" className="mt-4" onClick={() => setCreateOpen(true)}>
                  <Plus className="size-4" aria-hidden="true" />
                  Neuer Chat
                </Button>
              </div>
            ) : (
              <ul className="space-y-1">
                {chats.map((chat) => {
                  const isActive = chat.id === activeChatId;

                  return (
                    <li key={chat.id} className={cn("group flex items-center rounded-lg", isActive && "bg-blue-100")}>
                      <button
                        type="button"
                        onClick={() => selectChat(chat.id)}
                        disabled={sending}
                        className={cn(
                          "min-w-0 flex-1 rounded-lg px-3 py-2.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500",
                          isActive ? "text-blue-950" : "text-slate-700 hover:bg-slate-100",
                        )}
                      >
                        <span className="block truncate text-sm font-semibold">{chat.title}</span>
                        <span className="mt-0.5 block text-xs text-slate-500">{formatChatDate(chat.updated_at)}</span>
                      </button>
                      <div className="mr-1 flex shrink-0 items-center">
                        <Button
                          variant="ghost"
                          size="icon-sm"
                          onClick={() => openRenameDialog(chat)}
                          disabled={actionLoading || sending}
                          aria-label={`${chat.title} umbenennen`}
                        >
                          <Pencil className="size-3.5" aria-hidden="true" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon-sm"
                          onClick={() => setDeleteTarget(chat)}
                          disabled={actionLoading || sending}
                          className="hover:bg-red-50 hover:text-red-600"
                          aria-label={`${chat.title} löschen`}
                        >
                          <Trash2 className="size-3.5" aria-hidden="true" />
                        </Button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </aside>

        <div className="flex min-h-[34rem] min-w-0 flex-col bg-slate-50/60">
          {activeChatId === null ? (
            <div className="flex flex-1 items-center justify-center px-6 py-12 text-center">
              <div className="max-w-sm">
                <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-blue-100 text-blue-700">
                  <Sparkles className="size-6" aria-hidden="true" />
                </span>
                <h5 className="mt-5 text-lg font-semibold text-slate-950">Starte einen neuen Lernchat</h5>
                <p className="mt-2 text-sm leading-6 text-slate-600">
                  Stelle Fragen zu allen fertig verarbeiteten PDFs dieses Fachs.
                </p>
                <Button className="mt-5" onClick={() => setCreateOpen(true)}>
                  <Plus className="size-4" aria-hidden="true" />
                  Neuer Chat
                </Button>
              </div>
            </div>
          ) : loadingChat ? (
            <div className="flex flex-1 items-center justify-center" aria-label="Chat wird geladen">
              <Loader2 className="size-6 animate-spin text-blue-600" aria-hidden="true" />
            </div>
          ) : (
            <>
              <header className="border-b bg-white px-4 py-3 sm:px-5">
                <h5 className="truncate font-semibold text-slate-950">{activeChat?.title}</h5>
                <p className="mt-0.5 text-xs text-slate-500">Antworten aus deinen verarbeiteten Unterlagen</p>
              </header>

              <div className="min-h-0 flex-1 overflow-y-auto px-4 py-5 sm:px-6" aria-live="polite">
                {activeChat && activeChat.messages.length > 0 ? (
                  <div className="space-y-6">
                    {activeChat.messages.map((message) => (
                      <MessageBubble key={message.id} message={message} />
                    ))}
                  </div>
                ) : (
                  <div className="flex min-h-72 items-center justify-center text-center">
                    <div className="max-w-md">
                      <span className="mx-auto grid size-12 place-items-center rounded-xl bg-blue-100 text-blue-700">
                        <Bot className="size-5" aria-hidden="true" />
                      </span>
                      <h6 className="mt-4 font-semibold text-slate-900">Womit kann ich dir helfen?</h6>
                      <p className="mt-2 text-sm leading-6 text-slate-600">
                        Frage StudyAI nach Zusammenhängen, Definitionen oder Klausurthemen aus deinen PDFs.
                      </p>
                    </div>
                  </div>
                )}

                {sending && (
                  <div className="mt-6 flex items-center gap-3 text-sm text-slate-600" role="status">
                    <span className="grid size-8 place-items-center rounded-lg bg-blue-100 text-blue-700">
                      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                    </span>
                    StudyAI durchsucht deine Unterlagen …
                  </div>
                )}
                <div ref={messagesEndRef} />
              </div>

              <div className="border-t bg-white p-3 sm:p-4">
                <form onSubmit={handleSend} className="flex items-end gap-2">
                  <Label htmlFor={`chat-message-${subjectId}`} className="sr-only">Nachricht an StudyAI</Label>
                  <textarea
                    id={`chat-message-${subjectId}`}
                    value={draft}
                    onChange={(event) => setDraft(event.target.value)}
                    onKeyDown={handleComposerKeyDown}
                    placeholder="Frage zu deinen Unterlagen …"
                    maxLength={4000}
                    rows={2}
                    disabled={sending}
                    className="min-h-12 max-h-40 flex-1 resize-y rounded-xl border border-input bg-white px-3.5 py-3 text-base leading-6 text-slate-900 shadow-sm outline-none transition placeholder:text-slate-400 focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:opacity-60"
                  />
                  <Button type="submit" size="icon" disabled={sending || !draft.trim()} aria-label="Nachricht senden">
                    {sending ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <Send className="size-4" aria-hidden="true" />}
                  </Button>
                </form>
                <p className="mt-2 text-xs text-slate-400">Enter zum Senden · Shift + Enter für eine neue Zeile</p>
              </div>
            </>
          )}
        </div>
      </div>

      <Dialog open={createOpen} onOpenChange={(open) => !actionLoading && setCreateOpen(open)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Neuen Chat erstellen</DialogTitle>
            <DialogDescription>Vergib einen eindeutigen Titel für diesen Lernchat.</DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreate} className="space-y-5">
            <div className="space-y-2">
              <Label htmlFor="new-chat-title">Chat-Titel</Label>
              <Input
                id="new-chat-title"
                value={newTitle}
                onChange={(event) => setNewTitle(event.target.value)}
                placeholder="z. B. Klausurvorbereitung"
                maxLength={200}
                autoFocus
                required
              />
            </div>
            <DialogFooter>
              <DialogClose asChild>
                <Button variant="outline" disabled={actionLoading}>Abbrechen</Button>
              </DialogClose>
              <Button type="submit" disabled={actionLoading || !newTitle.trim()}>
                {actionLoading && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
                Chat erstellen
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={renameTarget !== null} onOpenChange={(open) => !open && !actionLoading && setRenameTarget(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Chat umbenennen</DialogTitle>
            <DialogDescription>Der neue Titel wird dauerhaft gespeichert.</DialogDescription>
          </DialogHeader>
          <form onSubmit={handleRename} className="space-y-5">
            <div className="space-y-2">
              <Label htmlFor="rename-chat-title">Chat-Titel</Label>
              <Input
                id="rename-chat-title"
                value={renameTitle}
                onChange={(event) => setRenameTitle(event.target.value)}
                maxLength={200}
                autoFocus
                required
              />
            </div>
            <DialogFooter>
              <DialogClose asChild>
                <Button variant="outline" disabled={actionLoading}>Abbrechen</Button>
              </DialogClose>
              <Button
                type="submit"
                disabled={actionLoading || !renameTitle.trim() || renameTitle.trim() === renameTarget?.title}
              >
                {actionLoading && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
                Änderungen speichern
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <AlertDialog open={deleteTarget !== null} onOpenChange={(open) => !open && !actionLoading && setDeleteTarget(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Chat wirklich löschen?</AlertDialogTitle>
            <AlertDialogDescription>
              „{deleteTarget?.title}“ und der gesamte Nachrichtenverlauf werden dauerhaft gelöscht.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className={buttonVariants({ variant: "outline" })} disabled={actionLoading}>
              Abbrechen
            </AlertDialogCancel>
            <AlertDialogAction
              className={buttonVariants({ variant: "destructive" })}
              onClick={(event) => {
                event.preventDefault();
                void handleDelete();
              }}
              disabled={actionLoading}
            >
              {actionLoading && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
              Chat löschen
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}
