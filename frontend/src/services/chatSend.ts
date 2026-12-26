import { getChat, streamChatMessage, type ChatDetail, type ChatMessage, type MessageExchange } from "./api.ts";
import { ChatStreamError, type ChatStatus } from "./chatStream.ts";

interface SendCallbacks {
  onStart: () => void;
  onStatus: (status: ChatStatus) => void;
  onResult: (exchange: MessageExchange) => void;
  onFailure: (message: string, refreshing: boolean) => void;
  onRefresh: (chat: ChatDetail) => void;
  onRefreshFailure: () => void;
  onFinish: () => void;
}

interface SendAttempt {
  stream: AbortController;
  refresh: AbortController;
  refreshing: boolean;
}

export class ChatSender {
  private attempt: SendAttempt | null = null;

  stop() {
    if (!this.attempt?.refreshing) this.attempt?.stream.abort();
  }

  discard() {
    // Beim Verlassen des Chats verlieren auch verspätete Ergebnisse
    // und abgeschlossene GET-Requests ihre Berechtigung für die aktive Ansicht.
    const attempt = this.attempt;
    this.attempt = null;
    attempt?.stream.abort();
    attempt?.refresh.abort();
  }

  async send(
    chatId: number, content: string, token: string, allowWebSearch: boolean, callbacks: SendCallbacks,
  ) {
    if (this.attempt) return;
    const attempt = { stream: new AbortController(), refresh: new AbortController(), refreshing: false };
    this.attempt = attempt;
    const current = () => this.attempt === attempt;
    try {
      callbacks.onStart();
      const exchange = await streamChatMessage(chatId, content, token, allowWebSearch, attempt.stream.signal,
        (status) => {
          if (current() && !attempt.stream.signal.aborted) callbacks.onStatus(status);
        });
      if (current()) {
        attempt.stream.signal.throwIfAborted();
        callbacks.onResult(exchange);
      }
    } catch (error) {
      if (!current()) return;
      const stopped = attempt.stream.signal.aborted;
      const refreshing = stopped || (error instanceof ChatStreamError && error.refreshChat);
      const message = stopped
        ? "Empfang beendet. Die Antwort kann noch gespeichert werden."
        : error instanceof ChatStreamError ? error.message : "Die Nachricht konnte nicht gesendet werden.";
      attempt.refreshing = refreshing;
      callbacks.onFailure(message, refreshing);
      if (refreshing) {
        try {
          const history = await getChat(chatId, token, attempt.refresh.signal);
          if (current() && history.id === chatId) callbacks.onRefresh(history);
        } catch {
          if (current()) callbacks.onRefreshFailure();
        }
      }
    } finally {
      if (current()) {
        this.attempt = null;
        callbacks.onFinish();
      }
    }
  }
}

export function mergeChatMessages(messages: ChatMessage[], exchange: MessageExchange): ChatMessage[] {
  const saved = new Map(messages.map((message) => [message.id, message]));
  saved.set(exchange.user_message.id, exchange.user_message);
  saved.set(exchange.assistant_message.id, exchange.assistant_message);
  return [...saved.values()];
}

export interface ChatProgressStep extends ChatStatus {
  key: string;
  retryMessage?: string;
}

export function updateChatProgress(steps: ChatProgressStep[], status: ChatStatus): ChatProgressStep[] {
  const key = status.stage === "source_validation"
    ? `source_validation:${status.metadata?.source_type ?? "unknown"}`
    : status.stage;
  const previous = steps.find((step) => step.key === key);
  const step = {
    ...status,
    key,
    retryMessage: status.metadata?.reason === "retry" ? status.message : previous?.retryMessage,
  };
  return previous ? steps.map((item) => item.key === key ? step : item) : [...steps, step];
}
