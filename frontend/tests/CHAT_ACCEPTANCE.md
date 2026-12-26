# Browser-Abnahme für den StudyAI-Chat

## Automatisierte Prüfung

Im Verzeichnis `frontend` mit Node 22.18 oder neuer ausführen.

```powershell
npm.cmd test
npm.cmd run lint
npm.cmd run build
npm.cmd run test:browser
```

Die Node-Tests verwenden den eingebauten Test-Runner und simulieren fragmentierte HTTP-Antworten. Der getrennte Browsertest öffnet das gebaute Frontend in lokal installiertem Headless Chrome. Er prüft die Oberfläche mit gemockter Anmeldung, gemocktem HTTP und kontrollierten SSE-Fragmenten. `STUDYAI_CHROME_PATH` kann auf eine andere Chrome-Installation zeigen. Beide Testvarianten verwenden synthetische Daten und senden keine Anfragen an das StudyAI-Backend oder die KI-Dienste.

## Manuelle Abnahme

1. Das Backend in `backend` mit `.\.venv\Scripts\python.exe -m uvicorn main:app --reload` starten. Das Frontend in `frontend` mit `npm.cmd run dev` starten und `http://localhost:5174` öffnen.
2. Anmelden, ein Fach mit fertigen PDFs öffnen und zu **KI-Chat** wechseln. **Websuche Aus** ist der Anfangszustand. Eine durch die PDF beantwortbare Frage stellen. Die gesendete Frage soll sofort sichtbar werden. Darunter erscheinen empfangene Schritte. Nach dem Ergebnis lassen sich diese erneut aufklappen.
3. **Websuche** per Mausklick oder Tastatur aktivieren. Vor dem Senden soll keine Suche starten. Eine Frage mit einem PDF-Thema und einem fehlenden Fachthema stellen. Falls die Voraussetzungen für die Websuche erfüllt sind, erscheinen Websuche und Ranking während des Empfangs. Die Antwort kann PDF- und Webquellen enthalten.
4. Einen Verweis wie **[PDF 1]** oder **[Web 1]** anwählen. Die passende Quelle soll aufgehen und den Tastaturfokus erhalten. Beim Webbeleg **Webseite öffnen** wählen und den neuen Tab prüfen. Einen alten Chat mit **[Quelle 1]** öffnen und dessen PDF-Auszug prüfen.
5. Während eines weiteren laufenden Aufrufs **Empfang beenden** wählen. Der Chat lädt den Verlauf einmal nach. Wenn das Backend noch arbeitet, später den Chat erneut öffnen oder **Verlauf neu laden** wählen. Den Ablauf mit Chatwechsel, Fachwechsel und Abmelden wiederholen. Status und Antwort des zuvor geöffneten Chats dürfen in der neuen Ansicht nicht auftauchen.
6. Im Netzwerkpanel ist der Nachrichtenversand ein POST auf `/messages/stream`. Bei einem unterbrochenen Stream darf nur der Chatverlauf angefragt werden. Die Chatnachricht sollte nach einem erneuten Laden höchstens einmal vorhanden sein.

Die manuelle Abnahme mit dem laufenden Backend kann Gemini- und Tavily-Kontingent verbrauchen. Ob und welche Webquellen erscheinen, hängt von PDF-Kontext, Datenschutzprüfung, Trefferlage und Providerverfügbarkeit ab.
