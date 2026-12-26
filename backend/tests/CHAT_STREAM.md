# Vertrag für den Chat-Stream

`POST /api/chats/{chat_id}/messages/stream` nimmt dasselbe JSON wie `POST /api/chats/{chat_id}/messages` entgegen. `content` ist ein Text mit 1 bis 4.000 Zeichen und darf nach dem Trimmen nicht leer sein. `allow_web_search` ist ein JSON-Boolean mit dem Standardwert `false`. Der JWT steht im Header `Authorization: Bearer …`.

Die Zugriffs- und Request-Prüfung erfolgt vor dem Streaming. Fehler haben das übliche HTTP-JSON-Format. HTTP `401` steht für fehlende oder ungültige Anmeldung, `404` für einen fehlenden oder fremden Chat und `422` für ungültige Eingaben. Ein begonnener Stream hat HTTP `200`, `Content-Type: text/event-stream; charset=utf-8`, `Cache-Control: no-cache, no-store, no-transform` und `X-Accel-Buffering: no`.

## Ereignisse

Jedes Ereignis besteht aus `event: <typ>`, einer `data: <JSON>`-Zeile und einer Leerzeile. Die Daten sind UTF-8-kodiert. Bei ausbleibenden Ereignissen sendet der Server nach etwa 15 Sekunden einen SSE-Kommentar `: heartbeat`, gefolgt von einer Leerzeile.

```text
event: status
data: {"stage":"pdf_retrieval","status":"completed","message":"5 potenziell relevante Textabschnitte gefunden.","metadata":{"chunk_count":5}}

```

### `status`

`stage`, `status` und `message` sind Strings. `metadata` ist optional. Seine Felder werden nur übertragen, wenn sie im jeweiligen Ereignis verfügbar sind. Der Client kann `message` direkt anzeigen und sollte für Icons und Zustände die technischen Bezeichner verwenden.

| `stage` | Bedeutung | Mögliche Metadaten |
|---|---|---|
| `preparation` | Chatverlauf laden und Frage für den Aufruf vorbereiten | |
| `pdf_retrieval` | Embedding und Vektorsuche im Fach | `chunk_count`, `reason` |
| `context_evaluation` | Kontext und Teilfragen bewerten und PDF-Antwort im selben Gemini-Aufruf formulieren | `context_status`, `reason` |
| `web_decision` | Einen übersprungenen oder vor der Anfrage nicht verfügbaren Webschritt melden | `reason` |
| `web_search` | Eine tatsächlich durchgeführte Tavily-Anfrage | `hit_count` für die vom Dienst gelieferten Kandidaten, `reason` |
| `web_ranking` | Brauchbare Webtreffer bewerten und auswählen | `source_count` für die Auswahl, `reason` |
| `answer_generation` | Webergänzung formulieren, wenn verwertbare Quellen vorliegen | `reason` |
| `source_validation` | PDF-Referenzen zuordnen oder Webbelege prüfen | `source_type`, `source_count` für verwendete Quellen |
| `persistence` | Beide Nachrichten speichern und die Transaktion abschließen | |

`status` ist einer der Werte `running`, `completed`, `skipped`, `warning` oder `failed`. `warning` kann eine Fortsetzung oder einen Rückgriff auf die PDF-Antwort ankündigen. Insbesondere kennzeichnet `reason: "retry"` den tatsächlichen zweiten Versuch des betroffenen Gemini-Aufrufs. `failed` bezeichnet einen fehlgeschlagenen Schritt. Der Client wartet für den Abschluss auf `result` oder `error`.

`chunk_count`, `hit_count` und `source_count` sind ganze Zahlen ab null. `context_status` ist `sufficient`, `partial` oder `insufficient`. `source_type` ist `pdf` oder `web`. `reason` ist `disabled`, `unsuitable`, `clarification_required`, `no_pdf_hits`, `unavailable`, `not_enough_evidence` oder `retry`.

Ein abgedeckter PDF-Fall endet nach Kontextbewertung, PDF-Quellenvalidierung und Speicherung. Bei einer Mischantwort kann `source_validation` zuerst für PDF und später für Web erscheinen. Ohne fertig verarbeitete Treffer meldet das Retrieval eine Warnung und die vorhandene Antwort für diesen Fall wird gespeichert. Die Websuche und das Ranking werden nur gemeldet, wenn die jeweiligen Schritte stattfinden.

### `result`

Das JSON ist exakt das bisherige `MessageExchangeResponse` mit `user_message` und `assistant_message`. Jede Nachricht hat `id`, `chat_id`, `role`, `content`, `sources` und `created_at`. PDF-Quellen haben `type: "pdf"`, `chunk_id`, `document_id`, `filename`, `page` und `text`. Webquellen haben `type: "web"`, `title`, `url` und `text`.

`persistence/completed` und `result` werden nach erfolgreichem Commit gesendet. Ein Rückgriff auf eine PDF-Teilantwort bei einem Webausfall endet regulär mit `result`.

### `error`

Dieses Ereignis beendet einen bereits begonnenen Stream bei einem unbehebbaren Fehler.

```text
event: error
data: {"code":"generation_unavailable","message":"Die Antwort konnte nicht erstellt werden."}

```

Mögliche Fehlercodes sind `generation_unavailable`, `chat_not_found`, `storage_error` und `internal_error`. Der HTTP-Status bleibt nach Beginn des Streams `200`. Bei bestehender Verbindung kommt genau ein abschließendes `result` oder `error`.

## Integration in React

Den Request per `fetch()` mit POST, JSON-Body und Bearer-Header senden. Bei einem HTTP-Fehler zuerst die JSON-Fehlermeldung lesen. Bei HTTP `200` den `ReadableStream` mit einem UTF-8-Decoder lesen, unvollständige Zeilen und Ereignisse bis zum nächsten Chunk puffern und vollständige Ereignisse an der Leerzeile trennen. SSE-Kommentare ignorieren. Eine HTTP-Chunkgrenze kann an beliebiger Stelle liegen.

Ein Client-Abbruch per `AbortController` beendet den Empfang. Die bereits gestartete Verarbeitung läuft auf dem Server weiter und speichert das Nachrichtenpaar einmal. Endet die Verbindung ohne Terminalereignis, den Chat anschließend über `GET /api/chats/{chat_id}` aktualisieren. Ein erneuter POST gilt als neue Nachricht und kann zusätzliche Provideraufrufe und Einträge auslösen. Daher den POST bei Verbindungsverlust nicht automatisch wiederholen.

## Windows-PowerShell

Zuerst im Verzeichnis `backend` das Backend starten.

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

In einer zweiten PowerShell einen JWT aus der eigenen StudyAI-Anmeldung und die ID eines eigenen Chats eingeben. Die Beispielanfrage mit aktivierter Websuche kann Live-Kontingent verbrauchen.

```powershell
$studyChatId = [int](Read-Host 'ID des eigenen Chats')
$studySecureToken = Read-Host 'JWT aus deiner StudyAI-Anmeldung' -AsSecureString
$env:STUDYAI_TEMP_JWT = [System.Net.NetworkCredential]::new('', $studySecureToken).Password
try {
    $studyRequest = @{ content = 'Was sind Embeddings und wie funktioniert HNSW?'; allow_web_search = $true }
    $studyRequest | ConvertTo-Json -Compress | curl.exe --no-buffer --silent --show-error --include `
        --request POST "http://127.0.0.1:8000/api/chats/$studyChatId/messages/stream" `
        --header "Authorization: Bearer $env:STUDYAI_TEMP_JWT" `
        --header 'Content-Type: application/json' --data-binary '@-'
} finally {
    Remove-Item Env:STUDYAI_TEMP_JWT
    Remove-Variable studySecureToken
}
```

## Automatisierte Prüfung

```powershell
.\.venv\Scripts\python.exe -m unittest -v tests.test_chat_stream
```

Die Tests verwenden SQLite und gemockte externe Dienste. Die HTTP-Tests verbinden sich mit einem lokalen Uvicorn-Server. Sie prüfen den Empfang vor einer Providerfreigabe und vor einem blockierten Commit, parallele Streams, Heartbeats und die getrennte Bereinigung nach einem Verbindungsabbruch.
