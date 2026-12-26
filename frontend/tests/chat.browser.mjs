import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { basename, join, resolve, sep } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { preview } from "vite";

// Die komplette React-Anwendung läuft im Browser. Dieser Fixture ersetzt
// alle API-Aufrufe, einschließlich der Anmeldung, bevor das Bundle startet.
function mockApi() {
  const date = "2026-12-26T14:00:00Z";
  const chats = [
    { id: 11, subject_id: 1, title: "Chat Alpha", created_at: date, updated_at: date },
    { id: 12, subject_id: 1, title: "Chat Beta", created_at: date, updated_at: date },
    { id: 21, subject_id: 2, title: "Chat Gamma", created_at: date, updated_at: date },
  ];
  const messages = new Map(chats.map((chat) => [chat.id, []]));
  const requests = [];
  const streams = [];
  let nextId = 100;
  const wire = (event, data) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;

  function persist(stream, content) {
    const shared = { chat_id: stream.id, created_at: date, sources: [] };
    const exchange = {
      user_message: { ...shared, id: ++nextId, role: "user", content: stream.body.content },
      assistant_message: {
        ...shared, id: ++nextId, role: "assistant", content,
        sources: [
          { type: "web", title: "Öffentliche Quelle", url: "https://example.org/study", text: "<img src=x onerror=alert(1)> Beleg" },
          { chunk_id: 4, document_id: 3, filename: "Übung.pdf", page: 2, text: "Text aus der PDF." },
          { type: "web", title: "Unsichere URL", url: "javascript:alert(1)", text: "Kein Link." },
        ],
      },
    };
    messages.get(stream.id).push(...Object.values(exchange));
    return exchange;
  }

  window.studyFixture = {
    requests,
    streams,
    finish(index, content) {
      const stream = streams[index];
      const exchange = persist(stream, content);
      if (!stream.aborted) {
        stream.enqueue("result", exchange);
        stream.close();
      }
    },
  };

  window.fetch = async (input, options = {}) => {
    const { pathname } = new URL(input, location.origin);
    const method = options.method ?? "GET";
    const authorization = new Headers(options.headers).get("Authorization");
    requests.push({ pathname, method, authorization });
    if (pathname === "/api/auth/login") return Response.json({ access_token: "mock-jwt", token_type: "bearer" });
    if (authorization !== "Bearer mock-jwt") return new Response(null, { status: 401 });
    if (pathname === "/api/subjects/") {
      return Response.json([{ id: 1, name: "Fach Eins", created_at: date }, { id: 2, name: "Fach Zwei", created_at: date }]);
    }
    if (pathname.startsWith("/api/documents/subject/")) return Response.json([]);
    const subject = pathname.match(/^\/api\/chats\/subject\/(\d+)$/);
    if (subject) return Response.json(chats.filter((chat) => chat.subject_id === Number(subject[1])));
    const detail = pathname.match(/^\/api\/chats\/(\d+)$/);
    if (detail) {
      const id = Number(detail[1]);
      return Response.json({ ...chats.find((chat) => chat.id === id), messages: messages.get(id) });
    }
    const match = pathname.match(/^\/api\/chats\/(\d+)\/messages\/stream$/);
    if (!match || method !== "POST") return Response.json({ detail: "Unerwarteter Fixture-Aufruf" }, { status: 404 });
    const stream = { id: Number(match[1]), body: JSON.parse(options.body), aborted: false };
    const body = new ReadableStream({
      start(controller) {
        const encoder = new TextEncoder();
        stream.enqueue = (event, data) => controller.enqueue(encoder.encode(wire(event, data)));
        stream.close = () => controller.close();
        options.signal.addEventListener("abort", () => {
          stream.aborted = true;
          if (stream.body.content === "Bitte abbrechen") persist(stream, "Nach dem Abbruch gespeichert.");
          controller.error(options.signal.reason);
        }, { once: true });
        for (const source_type of ["pdf", "web"]) {
          stream.enqueue("status", {
            stage: "source_validation", status: source_type === "pdf" ? "completed" : "running",
            message: source_type === "pdf" ? "PDF-Quellen überprüft." : "Webbelege werden überprüft.",
            metadata: { source_type },
          });
        }
      },
    });
    streams.push(stream);
    return new Response(body, { headers: { "Content-Type": "text/event-stream; charset=utf-8" } });
  };
}

async function until(check, label) {
  for (let i = 0; i < 160; i++) {
    const result = await check();
    if (result) return result;
    await delay(50);
  }
  throw new Error(`Zeitüberschreitung beim Prüfen von ${label}`);
}

const chromePath = process.env.STUDYAI_CHROME_PATH ??
  join(process.env.ProgramFiles || "C:/Program Files", "Google", "Chrome", "Application", "chrome.exe");
assert.ok(existsSync(chromePath), "Chrome fehlt. Setze STUDYAI_CHROME_PATH auf die Browserdatei.");
assert.ok(existsSync("dist/index.html"), "Zuerst npm run build ausführen.");
const profile = await mkdtemp(join(tmpdir(), "studyai-browser-"));
const html = (await readFile("dist/index.html", "utf8"))
  .replace("<head>", `<head><script>(${mockApi})()</script>`);
const vite = await preview({
  preview: { host: "127.0.0.1", port: 0, strictPort: true, open: false },
  plugins: [{
    name: "studyai-chat-test-fixture",
    configurePreviewServer(server) {
      server.middlewares.use((request, response, next) => {
        if (request.url !== "/") return next();
        response.setHeader("Content-Type", "text/html; charset=utf-8");
        response.setHeader("Content-Security-Policy", "connect-src 'self'");
        response.end(html);
      });
    },
  }],
});
const browser = spawn(chromePath, [
  "--headless", "--no-first-run", "--disable-background-networking", "--disable-component-update",
  "--disable-gpu", "--disable-software-rasterizer",
  "--disable-sync", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "about:blank",
], { windowsHide: true, stdio: ["ignore", "ignore", "pipe"] });
const exited = new Promise((done) => {
  browser.once("close", done);
  browser.once("error", done);
});
let browserError;
browser.on("error", (error) => { browserError = error; });
let browserLog = "";
browser.stderr.on("data", (chunk) => { browserLog = (browserLog + chunk).slice(-2000); });
let socket;
let send;
let inspect;

try {
  const [debugPort, endpoint] = await until(async () => {
    if (browserError) throw browserError;
    if (browser.exitCode !== null) throw new Error("Chrome wurde vor dem Test beendet.");
    try {
      return (await readFile(join(profile, "DevToolsActivePort"), "utf8")).trim().split(/\r?\n/);
    } catch {
      return null;
    }
  }, "Browserstart");
  socket = new WebSocket(`ws://127.0.0.1:${debugPort}${endpoint}`);
  const commands = new Map();
  let sequence = 0;
  await new Promise((done, reject) => {
    socket.addEventListener("open", done, { once: true });
    socket.addEventListener("error", reject, { once: true });
  });
  socket.addEventListener("message", ({ data }) => {
    const response = JSON.parse(data);
    const command = commands.get(response.id);
    if (!command) return;
    commands.delete(response.id);
    if (response.error) command.reject(new Error(response.error.message));
    else command.done(response.result);
  });
  send = (method, params = {}, sessionId) => new Promise((done, reject) => {
    const id = ++sequence;
    commands.set(id, { done, reject });
    socket.send(JSON.stringify({ id, method, params, sessionId }));
    setTimeout(() => {
      if (commands.delete(id)) reject(new Error(`Browserkommando ohne Antwort: ${method}`));
    }, 12000).unref();
  });
  const { targetId } = await send("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
  const command = (method, params) => send(method, params, sessionId);
  const evaluate = async (expression) => {
    const response = await command("Runtime.evaluate", { expression, returnByValue: true });
    if (response.exceptionDetails) throw new Error(response.exceptionDetails.exception?.description);
    return response.result.value;
  };
  inspect = evaluate;
  const wait = (expression) => until(() => evaluate(expression), expression);
  const click = async (selector) => {
    const query = `document.querySelector(${JSON.stringify(selector)})`;
    await wait(`Boolean(${query}) && !${query}.disabled`);
    await evaluate(`${query}.click()`);
  };
  const fill = async (selector, value) => {
    await evaluate(`(() => {
      const input = document.querySelector(${JSON.stringify(selector)});
      Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input), "value").set.call(input, ${JSON.stringify(value)});
      input.dispatchEvent(new Event("input", { bubbles: true }));
    })()`);
  };
  const sendMessage = async (value) => {
    await fill("textarea", value);
    await click('button[aria-label="Nachricht senden"]');
  };

  await command("Page.navigate", { url: `http://127.0.0.1:${vite.httpServer.address().port}` });
  await wait('Boolean(document.querySelector("input[type=email]"))');
  assert.equal(await evaluate("typeof studyFixture"), "object");
  await fill("input[type=email]", "fixture@example.org");
  await fill("input[type=password]", "fixture-password");
  await click('form button[type="submit"]');
  await click('[aria-controls="subject-content-1"]');
  await evaluate('[...document.querySelectorAll("[role=tab]")].find((tab) => tab.textContent.includes("KI-Chat")).click()');
  await wait('Boolean(document.querySelector("textarea"))');

  const toggle = 'button[aria-describedby][aria-pressed]';
  assert.equal(await evaluate(`document.querySelector('${toggle}').getAttribute("aria-pressed")`), "false");
  await click(toggle);
  assert.equal(await evaluate("studyFixture.streams.length"), 0);
  await sendMessage("Bitte kombinieren");
  await wait('document.body.innerText.includes("Webbelege werden überprüft.")');
  assert.equal(await evaluate("studyFixture.streams[0].body.allow_web_search"), true);
  assert.equal(await evaluate('document.querySelector(\'button[aria-label="Nachricht senden"]\').disabled'), true);
  await evaluate('studyFixture.finish(0, "### Kombinierte Antwort\\n\\nText [PDF 1] [Web 1] [Web 2]")');
  await wait('document.body.innerText.includes("Kombinierte Antwort")');
  assert.equal(await evaluate('[...document.querySelectorAll("article p")].filter((p) => p.textContent === "Bitte kombinieren").length'), 1);
  await click('button[aria-controls$="-web-1"]');
  const source = await evaluate(`(() => {
    const detail = document.querySelector('details[id$="-web-1"]');
    const link = detail.querySelector("a");
    return { open: detail.open, href: link.href, rel: link.rel, target: link.target, html: Boolean(detail.querySelector("img")) };
  })()`);
  assert.deepEqual(source, { open: true, href: "https://example.org/study", rel: "noopener noreferrer", target: "_blank", html: false });
  await click('button[aria-controls$="-pdf-1"]');
  assert.equal(await evaluate('document.querySelector(\'details[id$="-pdf-1"]\').open'), true);
  assert.equal(await evaluate('document.querySelector(\'details[id$="-web-2"] a\') === null'), true);
  await evaluate('[...document.querySelectorAll("summary")].find((el) => el.textContent.includes("Verarbeitung abgeschlossen")).click()');
  await wait('document.body.innerText.includes("PDF-Quellen überprüft.")');

  await sendMessage("Bitte abbrechen");
  await wait("studyFixture.streams.length === 2");
  await evaluate('[...document.querySelectorAll("button")].find((el) => el.textContent.trim() === "Empfang beenden").click()');
  await wait('document.body.innerText.includes("Nach dem Abbruch gespeichert.")');
  assert.equal(await evaluate("studyFixture.streams[1].aborted"), true);
  assert.equal(await evaluate("studyFixture.requests.filter((r) => r.method === 'POST' && r.pathname.includes('/messages')).length"), 2);

  await sendMessage("Vor dem Chatwechsel");
  await wait("studyFixture.streams.length === 3");
  await evaluate('[...document.querySelectorAll("button")].find((el) => el.textContent.includes("Chat Beta")).click()');
  await wait("studyFixture.streams[2].aborted");
  await evaluate('studyFixture.finish(2, "Diese Antwort gehört zu Chat Alpha.")');
  await wait('Boolean(document.querySelector("textarea"))');
  assert.equal(await evaluate('document.body.innerText.includes("Diese Antwort gehört zu Chat Alpha.")'), false);

  await sendMessage("Vor dem Fachwechsel");
  await wait("studyFixture.streams.length === 4");
  await click('[aria-controls="subject-content-2"]');
  await wait("studyFixture.streams[3].aborted");
  await evaluate('[...document.querySelectorAll("[role=tab]")].find((tab) => tab.textContent.includes("KI-Chat")).click()');
  await wait('Boolean(document.querySelector("textarea"))');
  assert.equal(await evaluate(`document.querySelector('${toggle}').getAttribute("aria-pressed")`), "false");
  assert.equal(await evaluate('document.body.innerText.includes("Vor dem Fachwechsel")'), false);
  assert.equal(await evaluate("studyFixture.requests.filter((r) => r.pathname.endsWith('/stream')).every((r) => r.authorization === 'Bearer mock-jwt')"), true);
  assert.equal(await evaluate("localStorage.length + sessionStorage.length"), 0);
  console.log("Chrome-Prüfung mit gemocktem HTTP erfolgreich: Live-Status, Quellen, Empfangsabbruch und Chat-/Fachwechsel.");
} catch (error) {
  if (browserLog) console.error(browserLog);
  if (inspect && socket?.readyState === WebSocket.OPEN) {
    console.error(await inspect(`({
      alerts: [...document.querySelectorAll('[role=alert]')].map((el) => el.innerText),
      requests: window.studyFixture?.requests.map(({ method, pathname }) => [method, pathname]),
      body: document.body.innerText.slice(0, 1000)
    })`).catch(() => undefined));
  }
  throw error;
} finally {
  if (send && socket?.readyState === WebSocket.OPEN) {
    await send("Browser.close").catch(() => undefined);
    socket.close();
  }
  if (browser.exitCode === null) browser.kill();
  await exited;
  await vite.close();
  const safeProfile = resolve(profile);
  assert.ok(safeProfile.startsWith(resolve(tmpdir()) + sep) && basename(safeProfile).startsWith("studyai-browser-"));
  await rm(safeProfile, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
}
