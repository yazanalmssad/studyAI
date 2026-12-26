import {
  Bot,
  CircleAlert,
  Globe,
  Loader2,
  MessageSquareText,
  Pencil,
  Plus,
  Send,
  Sparkles,
  Square,
  Trash2,
} from "lucide-react";
import {
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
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
import MarkdownContent from "@/components/MarkdownContent";
import ChatProgress from "@/components/chat/ChatProgress";
import ChatSources from "@/components/chat/ChatSources";
import { numberChatSources } from "@/lib/chatSources";
import { cn } from "@/lib/utils";
import {
  createChat,
  deleteChat,
  getChat,
  getSubjectChats,
  renameChat,
  type Chat,
  type ChatDetail,
  type ChatMessage,
} from "@/services/api";
import { ChatSender, mergeChatMessages, updateChatProgress, type ChatProgressStep } from "@/services/chatSend";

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

function UserMessage({ content, createdAt, steps }: {
  content: string;
  createdAt?: string;
  steps?: ChatProgressStep[];
}) {
  return (
    <article className="flex justify-end">
      <div className="max-w-[88%] min-w-0 text-right sm:max-w-[80%]">
        <p className="whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-blue-600 px-4 py-3 text-left leading-7 text-white shadow-sm">
          {content}
        </p>
        {steps && <ChatProgress steps={steps} complete={Boolean(createdAt)} />}
        {createdAt && (
          <time dateTime={createdAt} className="mt-1.5 block text-xs text-slate-400">
            {formatMessageTime(createdAt)}
          </time>
        )}
      </div>
    </article>
  );
}

function MessageBubble({ message, steps }: { message: ChatMessage; steps?: ChatProgressStep[] }) {
  if (message.role === "user") {
    return <UserMessage content={message.content} createdAt={message.created_at} steps={steps} />;
  }
  const sources = numberChatSources(message);
  return (
    <article className="flex gap-3">
      <span className="mt-1 grid size-8 shrink-0 place-items-center rounded-lg bg-blue-600 text-white">
        <Bot className="size-4" aria-hidden="true" />
      </span>
      <div className="max-w-[88%] min-w-0 sm:max-w-[80%]">
        <MarkdownContent content={message.content} sources={sources}
          className="break-words rounded-2xl rounded-bl-md border bg-white px-4 py-3 text-base text-slate-800 shadow-sm" />
        <ChatSources sources={sources} />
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
  const tooltipId = useId();
  const [sender] = useState(() => new ChatSender());

  const [chats, setChats] = useState<Chat[]>([]);
  const [activeChatId, setActiveChatId] = useState<number | null>(null);
  const [activeChat, setActiveChat] = useState<ChatDetail | null>(null);
  const [draft, setDraft] = useState("");
  const [loadingChats, setLoadingChats] = useState(true);
  const [loadingChat, setLoadingChat] = useState(true);
  const [sending, setSending] = useState(false);
  const [allowWebSearch, setAllowWebSearch] = useState(false);
  const [pending, setPending] = useState<{ content: string; steps: ChatProgressStep[] } | null>(null);
  const [failed, setFailed] = useState<{ content: string; steps: ChatProgressStep[] } | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const [progressByMessage, setProgressByMessage] = useState<Record<number, ChatProgressStep[]>>({});
  const [notice, setNotice] = useState("");
  const [historyVersion, setHistoryVersion] = useState(0);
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
      sender.discard();
    };
  }, [sender, subjectId, token]);

  useEffect(() => {
    let active = true;

    getSubjectChats(subjectId, token)
      .then((data) => {
        if (active) {
          setChats(data);
          activeChatIdRef.current = data[0]?.id ?? null;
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

    const request = new AbortController();
    const current = () => !request.signal.aborted && activeChatIdRef.current === activeChatId;

    getChat(activeChatId, token, request.signal)
      .then((data) => {
        if (current()) {
          setActiveChat(data);
          setError("");
        }
      })
      .catch((err) => {
        if (current()) {
          activeChatIdRef.current = null;
          setActiveChat(null);
          setActiveChatId(null);
          setError(err instanceof Error ? err.message : "Chat konnte nicht geladen werden.");
        }
      })
      .finally(() => {
        if (current()) setLoadingChat(false);
      });

    return () => {
      request.abort();
    };
  }, [activeChatId, token, historyVersion]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ block: "end" });
  }, [activeChat?.messages.length, loadingChat, announcement, sending]);

  function selectChat(chatId: number | null) {
    if (chatId === activeChatIdRef.current) return;
    sender.discard();
    activeChatIdRef.current = chatId;
    setActiveChatId(chatId);
    setActiveChat(null);
    setLoadingChat(chatId !== null);
    setSending(false);
    setPending(null);
    setFailed(null);
    setAnnouncement("");
    setProgressByMessage({});
    setDraft("");
    setNotice("");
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
      if (!mountedRef.current) return;
      setChats((current) => [created, ...current]);
      setNewTitle("");
      setCreateOpen(false);
      selectChat(created.id);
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

      if (activeChatIdRef.current === deleteTarget.id) {
        selectChat(remaining[0]?.id ?? null);
      }

      setDeleteTarget(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Chat konnte nicht gelöscht werden.");
    } finally {
      setActionLoading(false);
    }
  }

  function handleSend(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const content = draft.trim();
    const chatId = activeChatIdRef.current;
    if (!content || chatId === null || activeChat?.id !== chatId || loadingChat || sending) return;

    let steps: ChatProgressStep[] = [];
    void sender.send(chatId, content, token, allowWebSearch, {
      onStart: () => {
        setSending(true);
        setError("");
        setNotice("");
        setFailed(null);
        setPending({ content, steps });
        setAnnouncement("");
        setDraft("");
      },
      onStatus: (status) => {
        steps = updateChatProgress(steps, status);
        setPending({ content, steps });
        setAnnouncement(status.message);
      },
      onResult: (exchange) => {
        const activity = exchange.assistant_message.created_at;
        if (steps.length) {
          const completedSteps = steps;
          setProgressByMessage((current) => ({ ...current, [exchange.user_message.id]: completedSteps }));
        }
        setActiveChat((current) => current?.id === chatId
          ? { ...current, updated_at: activity, messages: mergeChatMessages(current.messages, exchange) }
          : current);
        setChats((current) => current
          .map((chat) => chat.id === chatId ? { ...chat, updated_at: activity } : chat)
          .sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at)));
        setPending(null);
        setAnnouncement("Antwort gespeichert.");
      },
      onFailure: (message, refreshing) => {
        setPending(null);
        setAnnouncement("");
        if (refreshing) setNotice(message);
        else {
          setError(message);
          if (steps.length) setFailed({ content, steps });
          setDraft(content);
        }
      },
      onRefresh: setActiveChat,
      onRefreshFailure: () => setNotice("Der Verlauf konnte noch nicht aktualisiert werden. Öffne den Chat erneut oder lade den Verlauf neu."),
      onFinish: () => setSending(false),
    });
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
                        aria-current={isActive ? "true" : undefined}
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
              </header>

              <div className="min-h-0 flex-1 overflow-y-auto px-4 py-5 sm:px-6">
                {(activeChat?.messages.length || pending || failed) ? (
                  <div className="space-y-6">
                    {activeChat?.messages.map((message) => (
                      <MessageBubble key={message.id} message={message} steps={progressByMessage[message.id]} />
                    ))}
                    {pending && <UserMessage key="pending" content={pending.content} steps={pending.steps} />}
                    {failed && <UserMessage key="failed" content={failed.content} steps={failed.steps} />}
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

                {notice && (
                  <div className="mt-4 flex flex-wrap items-center gap-2 rounded-lg border bg-white px-3 py-2 text-sm text-slate-600">
                    <p role="status" className="min-w-0 flex-1">{notice}</p>
                    <Button type="button" variant="ghost" size="sm" disabled={sending} onClick={() => {
                      setLoadingChat(true);
                      setHistoryVersion((version) => version + 1);
                      setNotice("");
                    }}>
                      Verlauf neu laden
                    </Button>
                  </div>
                )}
                <p role="status" className="sr-only">
                  {announcement}
                </p>
                <div ref={messagesEndRef} />
              </div>

              <div className="border-t bg-white p-3 sm:p-4">
                <form onSubmit={handleSend} className="space-y-2">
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
                    className="min-h-12 max-h-40 w-full resize-y rounded-xl border border-input bg-white px-3.5 py-3 text-base leading-6 text-slate-900 shadow-sm outline-none transition placeholder:text-slate-400 focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:opacity-60"
                  />
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="group relative">
                      <Button
                        type="button"
                        size="sm"
                        variant={allowWebSearch ? "secondary" : "outline"}
                        aria-pressed={allowWebSearch}
                        aria-describedby={tooltipId}
                        disabled={sending}
                        onClick={() => setAllowWebSearch((enabled) => !enabled)}
                        className={cn(allowWebSearch && "border border-blue-200 bg-blue-100 text-blue-950")}
                      >
                        <Globe className="size-4" aria-hidden="true" />
                        Websuche
                        <span className="text-xs opacity-80" aria-hidden="true">{allowWebSearch ? "An" : "Aus"}</span>
                      </Button>
                      <span
                        id={tooltipId}
                        role="tooltip"
                        className="pointer-events-none invisible absolute bottom-full left-0 z-10 mb-2 w-64 max-w-[75vw] rounded-lg border bg-popover px-3 py-2 text-xs leading-5 text-popover-foreground shadow-sm group-hover:visible group-focus-within:visible"
                      >
                        Ergänzt deine Vorlesungsunterlagen durch Webquellen, wenn die Informationen in deinen Unterlagen nicht ausreichen.
                      </span>
                    </div>
                    <div className="ml-auto flex items-center gap-2">
                      {pending && (
                        <Button type="button" size="sm" variant="outline" onClick={() => sender.stop()}>
                          <Square className="size-3.5" aria-hidden="true" />
                          Empfang beenden
                        </Button>
                      )}
                      <Button type="submit" size="icon" disabled={sending || !draft.trim()} aria-label="Nachricht senden">
                        {sending ? <Loader2 className="size-4 motion-safe:animate-spin" aria-hidden="true" /> : <Send className="size-4" aria-hidden="true" />}
                      </Button>
                    </div>
                  </div>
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
