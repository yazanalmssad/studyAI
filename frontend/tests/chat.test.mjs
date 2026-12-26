import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { streamChatMessage } from "../src/services/api.ts";
import { ChatSender, mergeChatMessages, updateChatProgress } from "../src/services/chatSend.ts";
import { ChatStreamError, readChatEvents, receiveChatExchange } from "../src/services/chatStream.ts";
import { numberChatSources, remarkChatCitations, safeSourceUrl } from "../src/lib/chatSources.ts";

const pdf = { type: "pdf", chunk_id: 8, document_id: 4, filename: "Übung.pdf", page: 2, text: "Größe und Länge" };
const web = { type: "web", title: "Lernplattform", url: "https://example.org/study", text: "Ein Webbeleg." };
const running = { stage: "pdf_retrieval", status: "running", message: "Deine Bücher werden durchsucht." };
const warning = { stage: "web_search", status: "warning", message: "Die ergänzende Websuche ist derzeit nicht verfügbar." };

function exchange(chatId = 1, sources = [pdf]) {
  const shared = { chat_id: chatId, created_at: "2026-12-26T12:00:00Z" };
  return {
    user_message: { ...shared, id: chatId * 10, role: "user", content: "Was ist RAG?", sources: [] },
    assistant_message: { ...shared, id: chatId * 10 + 1, role: "assistant", content: "Eine Antwort.", sources },
  };
}

function statusFrame(status) {
  return frame("status", status);
}

function frame(event, data) {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
}

function byteStream(chunks) {
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk);
      controller.close();
    },
  });
}

function sse(text) {
  return new Response(text, { headers: { "Content-Type": "text/event-stream; charset=utf-8" } });
}

test("SSE-Fragmente erhalten UTF-8, CRLF, LF, mehrzeiliges JSON und mehrere Ereignisse", async () => {
  const wire = ": heartbeat\r\n\r\n" +
    'event: status\r\ndata: {"stage":"pdf_retrieval",\r\ndata: "status":"running","message":"Deine Bücher werden durchsucht."}\r\n\r\n' +
    statusFrame(warning) + frame("result", exchange());
  const bytes = new TextEncoder().encode(wire);

  for (const chunks of [[bytes], [...bytes].map((byte) => Uint8Array.of(byte))]) {
    const seen = [];
    for await (const event of readChatEvents(byteStream(chunks))) seen.push(event);
    assert.deepEqual(seen, [
      { event: "status", data: running },
      { event: "status", data: warning },
      { event: "result", data: exchange() },
    ]);
  }
});

for (const [mode, sources, enabled] of [
  ["reine PDF-Antwort", [pdf], false],
  ["kombinierte Antwort", [pdf, web], true],
  ["reine Webantwort", [web], true],
]) {
  test(`SSE-POST mit JWT, Webfreigabe und ${mode}`, async (t) => {
    const reply = exchange(7, sources);
    const mock = t.mock.method(globalThis, "fetch", async (url, options) => {
      assert.equal(url, "http://127.0.0.1:8000/api/chats/7/messages/stream");
      assert.equal(options.method, "POST");
      const requestHeaders = new Headers(options.headers);
      assert.equal(requestHeaders.get("Authorization"), "Bearer fixture-jwt");
      assert.equal(requestHeaders.get("Accept"), "text/event-stream");
      assert.deepEqual(JSON.parse(options.body), { content: "Was ist RAG?", allow_web_search: enabled });
      return sse(statusFrame(running) + frame("result", reply));
    });
    const events = [];
    const result = await streamChatMessage(7, "Was ist RAG?", "fixture-jwt", enabled,
      new AbortController().signal, (status) => events.push(status));
    assert.deepEqual(events, [running]);
    assert.deepEqual(result, reply);
    assert.equal(mock.mock.callCount(), 1);
  });
}

test("ein Warnstatus unterbricht die folgende gültige PDF-Teilantwort nicht", async () => {
  const events = [];
  const result = await receiveChatExchange(sse(statusFrame(warning) + frame("result", exchange())),
    1, (status) => events.push(status), new AbortController().signal);
  assert.deepEqual(events, [warning]);
  assert.deepEqual(result, exchange());
});

test("terminaler SSE-Fehler gibt nur eine öffentliche Nachricht zurück", async () => {
  const body = frame("error", { code: "generation_unavailable", message: "SECRET provider traceback" });
  await assert.rejects(receiveChatExchange(sse(body), 1, () => {}, new AbortController().signal),
    (error) => error instanceof ChatStreamError && !error.refreshChat &&
      /Anfragelimit/.test(error.message) && !error.message.includes("SECRET"));
});

for (const [code, message] of [
  [401, /Sitzung/], [403, /Zugriff/], [404, /gefunden/], [422, /Eingabe/],
  [429, /Anfragelimit/], [500, /Fehler/], [502, /KI-Dienst/], [503, /Anfragelimit/],
]) {
  test(`HTTP ${code} wird in eine öffentliche Chatfehlermeldung übersetzt`, async () => {
    const response = new Response('{"detail":"SECRET"}', { status: code });
    await assert.rejects(receiveChatExchange(response, 1, () => {}, new AbortController().signal),
      (error) => message.test(error.message) && !error.message.includes("SECRET"));
  });
}

test("abgeschnittene, ungültige oder fremde SSE-Daten lösen eine Verlaufssynchronisierung aus", async () => {
  for (const wire of [
    statusFrame(running), 'event: result\ndata: {"data":',
    "event: status\ndata: nope\n\n", statusFrame({ ...running, metadata: { chunk_count: "5" } }),
    frame("result", exchange(2)), frame("result", { user_message: {}, assistant_message: {} }),
  ]) {
    await assert.rejects(receiveChatExchange(sse(wire), 1, () => {}, new AbortController().signal),
      (error) => error instanceof ChatStreamError && error.refreshChat);
  }
});

function capture() {
  const calls = [];
  const callbacks = {
    onStart: () => calls.push(["start"]),
    onStatus: (value) => calls.push(["status", value]),
    onResult: (value) => calls.push(["result", value]),
    onFailure: (message, refresh) => calls.push(["failure", refresh, message]),
    onRefresh: (chat) => calls.push(["refresh", chat]),
    onRefreshFailure: () => calls.push(["refreshFailure"]),
    onFinish: () => calls.push(["finish"]),
  };
  return { calls, callbacks };
}

function heldStream(signal) {
  let controller;
  const body = new ReadableStream({
    start(value) {
      controller = value;
      signal.addEventListener("abort", () => { controller.error(signal.reason); }, { once: true });
    },
  });
  return {
    response: new Response(body, { headers: { "Content-Type": "text/event-stream" } }),
    push: (text) => controller.enqueue(new TextEncoder().encode(text)),
    close: () => controller.close(),
  };
}

test("mehrmaliges Senden startet nur einen POST und gespeicherte IDs werden zusammengeführt", async (t) => {
  let held;
  const fetchMock = t.mock.method(globalThis, "fetch", async (_url, options) => {
    held = heldStream(options.signal);
    return held.response;
  });
  const sender = new ChatSender();
  const { calls, callbacks } = capture();
  const pending = sender.send(1, "Frage", "token", false, callbacks);
  await sender.send(1, "Frage", "token", false, callbacks);
  assert.equal(fetchMock.mock.callCount(), 1);
  held.push(frame("result", exchange()));
  await pending;
  assert.deepEqual(calls.map(([event]) => event), ["start", "result", "finish"]);
  const reply = exchange();
  assert.deepEqual(mergeChatMessages(mergeChatMessages([], reply), reply), Object.values(reply));
});

for (const transition of ["Chatwechsel", "Fachwechsel oder Logout"]) {
  test(`${transition} verwirft den alten Empfang und übernimmt keine verspätete Antwort`, async (t) => {
    let finishOld;
    let oldSignal;
    const fetchMock = t.mock.method(globalThis, "fetch", (url, options) => {
      if (url.includes("/1/")) {
        oldSignal = options.signal;
        // Ein verzögert eintreffendes Ergebnis trotz bereits erfolgtem Abbruch.
        return new Promise((resolve) => { finishOld = resolve; });
      }
      return Promise.resolve(sse(frame("result", exchange(2))));
    });
    const sender = new ChatSender();
    const old = capture();
    const oldPromise = sender.send(1, "Alt", "token", true, old.callbacks);
    sender.discard();
    assert.equal(oldSignal.aborted, true);
    const next = capture();
    const nextSender = transition === "Chatwechsel" ? sender : new ChatSender();
    await nextSender.send(2, "Neu", "token", false, next.callbacks);
    finishOld(sse(statusFrame(running) + frame("result", exchange(1))));
    await oldPromise;
    assert.deepEqual(old.calls, [["start"]]);
    assert.equal(next.calls[1][1].assistant_message.chat_id, 2);
    assert.equal(fetchMock.mock.callCount(), 2);
  });
}

for (const disconnect of ["manuell", "Netzwerkfehler", "vorzeitiges Stream-Ende"]) {
  test(`Abbruch ${disconnect} lädt genau einmal per GET und wiederholt keinen POST`, async (t) => {
    let held;
    const seen = [];
    const history = { id: 1, messages: Object.values(exchange()) };
    t.mock.method(globalThis, "fetch", async (url, options) => {
      seen.push([url, options.method ?? "GET"]);
      if (url.endsWith("/stream")) {
        if (disconnect === "Netzwerkfehler") throw new Error("offline");
        held = heldStream(options.signal);
        return held.response;
      }
      return Response.json(history);
    });

    const sender = new ChatSender();
    const { calls, callbacks } = capture();
    const pending = sender.send(1, "Frage", "token", true, callbacks);
    if (disconnect === "manuell") sender.stop();
    if (disconnect === "vorzeitiges Stream-Ende") held.close();
    await pending;
    assert.deepEqual(seen.map(([, method]) => method), ["POST", "GET"]);
    assert.deepEqual(calls.map(([event]) => event), ["start", "failure", "refresh", "finish"]);
    assert.deepEqual(calls[2][1], history);
  });
}

test("getrennte Quellenvalidierungen und Retry bleiben einer Stufe zugeordnet", () => {
  const validation = { stage: "source_validation", status: "running", message: "Quellen werden überprüft." };
  let steps = updateChatProgress([], { ...validation, metadata: { source_type: "pdf" } });
  steps = updateChatProgress(steps, { ...validation, status: "completed", metadata: { source_type: "pdf" } });
  steps = updateChatProgress(steps, { ...validation, metadata: { source_type: "web" } });
  const generation = { stage: "answer_generation", status: "running", message: "Wir formulieren die Antwort." };
  steps = updateChatProgress(steps, generation);
  steps = updateChatProgress(steps, { ...generation, status: "warning", message: "Die Anfrage wird erneut versucht.", metadata: { reason: "retry" } });
  steps = updateChatProgress(steps, { ...generation, status: "completed" });
  assert.deepEqual(steps.map(({ key, status }) => [key, status]), [
    ["source_validation:pdf", "completed"],
    ["source_validation:web", "running"],
    ["answer_generation", "completed"],
  ]);
  assert.equal(steps[2].retryMessage, "Die Anfrage wird erneut versucht.");
});

test("Markdown-Links folgen unabhängigen PDF- und Webnummern, Legacy-Quellen und Originalformatierung", () => {
  const { type: _discard, ...oldPdf } = pdf;
  const sources = numberChatSources(exchange(1, [web, oldPdf, { ...web, url: "https://example.org/2" }, pdf]).assistant_message);
  assert.deepEqual(sources.map(({ label }) => label), ["Web 1", "PDF 1", "Web 2", "PDF 2"]);
  const markup = renderToStaticMarkup(createElement(ReactMarkdown, { remarkPlugins: [remarkGfm, [remarkChatCitations, sources]] },
    "## Überschrift [PDF 2]\n\n- **Text [Quelle 1]** [Web 2] [Web 7]\n\n`[Web 1]` [Link](https://example.org)\n\n```txt\n[PDF 1]\n```"));
  assert.match(markup, /<h2>Überschrift <a href="#chat-1-message-11-pdf-2">/);
  assert.match(markup, /<strong>Text <a href="#chat-1-message-11-pdf-1">\[Quelle 1\]<\/a><\/strong>/);
  assert.match(markup, /<a href="#chat-1-message-11-web-2">\[Web 2\]<\/a> \[Web 7\]/);
  assert.match(markup, /<code>\[Web 1\]<\/code> <a href="https:\/\/example.org">Link<\/a>/);
  assert.match(markup, /<pre><code class="language-txt">\[PDF 1\]/);
});

test("unsichere Weblinks werden blockiert", () => {
  for (const address of ["javascript:alert(1)", "data:text/html,test", "file:///C:/test", "//example.org",
    "ttps://example.org", "https://user:password@example.org", "https://"]) {
    assert.equal(safeSourceUrl(address), null);
  }
  assert.equal(safeSourceUrl("https://example.org/file").hostname, "example.org");
  assert.equal(safeSourceUrl("http://example.org").protocol, "http:");
});
