import type { ChatMessage, ChatSource, MessageExchange } from "./api.ts";

const stages = [
  "preparation", "pdf_retrieval", "context_evaluation", "web_decision", "web_search",
  "web_ranking", "answer_generation", "source_validation", "persistence",
] as const;
const states = ["running", "completed", "skipped", "warning", "failed"] as const;
const contexts = ["sufficient", "partial", "insufficient"] as const;
const sourceTypes = ["pdf", "web"] as const;
const reasons = [
  "disabled", "unsuitable", "clarification_required", "no_pdf_hits", "unavailable",
  "not_enough_evidence", "retry",
] as const;
const errorCodes = ["generation_unavailable", "chat_not_found", "storage_error", "internal_error"] as const;

export interface ChatStatusMetadata {
  chunk_count?: number;
  hit_count?: number;
  source_count?: number;
  context_status?: (typeof contexts)[number];
  source_type?: (typeof sourceTypes)[number];
  reason?: (typeof reasons)[number];
}

export interface ChatStatus {
  stage: (typeof stages)[number];
  status: (typeof states)[number];
  message: string;
  metadata?: ChatStatusMetadata;
}

interface ChatStreamFailure {
  code: (typeof errorCodes)[number];
  message: string;
}

export type ChatStreamEvent =
  | { event: "status"; data: ChatStatus }
  | { event: "result"; data: MessageExchange }
  | { event: "error"; data: ChatStreamFailure };

export class ChatStreamError extends Error {
  readonly refreshChat: boolean;

  constructor(message: string, refreshChat: boolean) {
    super(message);
    this.name = "ChatStreamError";
    this.refreshChat = refreshChat;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isOneOf<T extends string>(value: unknown, options: readonly T[]): value is T {
  return typeof value === "string" && options.some((option) => option === value);
}

function isCount(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

function isStatus(value: unknown): value is ChatStatus {
  if (!isRecord(value) || !isOneOf(value.stage, stages) ||
      !isOneOf(value.status, states) || typeof value.message !== "string" || !value.message.trim()) {
    return false;
  }
  const metadata = value.metadata;
  return metadata === undefined || (isRecord(metadata) &&
    [metadata.chunk_count, metadata.hit_count, metadata.source_count].every((n) => n === undefined || isCount(n)) &&
    (metadata.context_status === undefined || isOneOf(metadata.context_status, contexts)) &&
    (metadata.source_type === undefined || isOneOf(metadata.source_type, sourceTypes)) &&
    (metadata.reason === undefined || isOneOf(metadata.reason, reasons)));
}

function isSource(value: unknown): value is ChatSource {
  if (!isRecord(value) || typeof value.text !== "string") return false;
  if (value.type === "web") {
    return typeof value.title === "string" && typeof value.url === "string";
  }
  return (value.type === "pdf" || value.type === undefined) &&
    isCount(value.chunk_id) && isCount(value.document_id) && isCount(value.page) &&
    typeof value.filename === "string";
}

function isMessage(value: unknown, role: ChatMessage["role"]): value is ChatMessage {
  return isRecord(value) && value.role === role && isCount(value.id) && isCount(value.chat_id) &&
    typeof value.content === "string" && typeof value.created_at === "string" &&
    Number.isFinite(Date.parse(value.created_at)) &&
    Array.isArray(value.sources) && value.sources.every(isSource);
}

function invalidStream() {
  return new ChatStreamError("Die Chatübertragung hatte ein ungültiges Format. Der Verlauf wird aktualisiert.", true);
}

function decodeEvent(event: string, lines: string[]): ChatStreamEvent {
  let value: unknown;
  try {
    value = JSON.parse(lines.join("\n"));
  } catch {
    throw invalidStream();
  }
  if (event === "status" && isStatus(value)) return { event, data: value };
  if (event === "result" && isRecord(value) && isMessage(value.user_message, "user") &&
      isMessage(value.assistant_message, "assistant") && value.user_message.id !== value.assistant_message.id &&
      value.user_message.chat_id === value.assistant_message.chat_id) {
    return { event, data: { user_message: value.user_message, assistant_message: value.assistant_message } };
  }
  if (event === "error" && isRecord(value) && isOneOf(value.code, errorCodes) &&
      typeof value.message === "string") {
    return { event, data: { code: value.code, message: value.message } };
  }
  throw invalidStream();
}

// UTF-8-Zeichen, Zeilen und Ereignisse können unabhängig
// voneinander über mehrere Netzwerk-Chunks verteilt sein.
export async function* readChatEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<ChatStreamEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let pending = "";
  let event = "";
  let data: string[] = [];

  try {
    for (;;) {
      const { done, value } = await reader.read();
      try {
        pending += decoder.decode(value, { stream: !done });
      } catch {
        throw invalidStream();
      }

      let end: number;
      while ((end = pending.indexOf("\n")) !== -1) {
        const line = pending.slice(0, end).replace(/\r$/, "");
        pending = pending.slice(end + 1);
        if (!line) {
          if (data.length) yield decodeEvent(event, data);
          event = "";
          data = [];
        } else if (!line.startsWith(":")) {
          const separator = line.indexOf(":");
          const field = separator < 0 ? line : line.slice(0, separator);
          const entry = separator < 0 ? "" : line.slice(separator + 1).replace(/^ /, "");
          if (field === "event") event = entry;
          if (field === "data") data.push(entry);
        }
      }
      if (done) return;
    }
  } finally {
    // Nach einem Terminalereignis, Parserfehler oder Abbruch den Empfang freigeben.
    void reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}

const httpMessages: Partial<Record<number, string>> = {
  401: "Deine Sitzung ist abgelaufen. Melde dich erneut an.",
  403: "Du hast keinen Zugriff auf diesen Chat.",
  404: "Dieser Chat wurde nicht gefunden.",
  422: "Die Nachricht konnte nicht verarbeitet werden. Prüfe deine Eingabe.",
  429: "Das Anfragelimit ist erreicht. Versuche es später erneut.",
  500: "Beim Verarbeiten der Nachricht ist ein Fehler aufgetreten.",
  502: "Der KI-Dienst konnte die Nachricht nicht verarbeiten. Versuche es später erneut.",
  503: "Der KI-Dienst ist gerade nicht verfügbar oder sein Anfragelimit ist erreicht.",
};
const terminalMessages: Record<ChatStreamFailure["code"], string> = {
  generation_unavailable: "Die Antwort konnte nicht erstellt werden. Der KI-Dienst ist möglicherweise nicht verfügbar oder sein Anfragelimit ist erreicht.",
  chat_not_found: "Dieser Chat wurde nicht gefunden.",
  storage_error: "Die Chatnachrichten konnten nicht gespeichert werden.",
  internal_error: "Beim Verarbeiten der Nachricht ist ein Fehler aufgetreten.",
};

export async function receiveChatExchange(
  response: Response,
  chatId: number,
  onStatus: (status: ChatStatus) => void,
  signal: AbortSignal,
): Promise<MessageExchange> {
  if (signal.aborted) {
    void response.body?.cancel().catch(() => undefined);
    signal.throwIfAborted();
  }
  if (!response.ok) {
    void response.body?.cancel().catch(() => undefined);
    throw new ChatStreamError(httpMessages[response.status] ?? "Die Nachricht konnte nicht gesendet werden.",
      response.status >= 500);
  }
  const mediaType = response.headers.get("content-type")?.split(";", 1)[0].trim().toLowerCase();
  if (!response.body || mediaType !== "text/event-stream") {
    void response.body?.cancel().catch(() => undefined);
    throw invalidStream();
  }

  for await (const frame of readChatEvents(response.body)) {
    signal.throwIfAborted();
    switch (frame.event) {
      case "status":
        onStatus(frame.data);
        break;
      case "error":
        throw new ChatStreamError(terminalMessages[frame.data.code], false);
      case "result":
        if (frame.data.user_message.chat_id !== chatId) throw invalidStream();
        return frame.data;
    }
  }
  signal.throwIfAborted();
  throw new ChatStreamError("Die Chatverbindung endete vor dem Ergebnis. Der Verlauf wird aktualisiert.", true);
}
