# Webantworten prüfen

## Automatisierte Prüfung

Im Verzeichnis `backend` in PowerShell ausführen.

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_chat_web tests.test_web_search tests.test_web_evidence tests.test_chats
```

Die Tests ersetzen Gemini und Tavily durch kontrollierte Antworten. Sie prüfen den Webprompt ohne PDF-Auszüge und Chatverlauf, die Zahl der Aufrufe, Belegstellen, Quellenreihenfolge und die Kompatibilität gespeicherter Nachrichten. Nur der fachbezogene Chat mit aktivierter Websuche kann eine Ergänzung anfordern.

Python vergleicht jeden Beleg mit dem Text des zugehörigen ausgewählten Treffers. Einfache Zahlen-, Einheiten- und Wiederholungsprüfungen erkennen bestimmte Fehler. Die Tests belegen das Verhalten bei diesen Eingaben. Sie messen weder die fachliche Qualität des Live-Modells noch die Richtigkeit beliebiger mathematischer Aussagen.

## Manuelle Prüfung mit Swagger

Backend mit `--log-level debug` starten und in Swagger anmelden. Im eigenen Chat mit fertig verarbeiteten PDFs über `POST /api/chats/{chat_id}/messages` jeweils `allow_web_search` auf `true` setzen. Diese Versuche können API-Kontingent verbrauchen.

1. Bei „Was sind Embeddings und wie funktioniert der HNSW-Algorithmus?“ sollte das Beispiel aus einer PDF mit „Auto“ und „Pkw“ nur im PDF-Teil stehen. Wenn HNSW in den Unterlagen fehlt, prüfe die Ergänzung gegen die Webauszüge.
2. Bei „Wie funktioniert der PageRank-Algorithmus von Google?“ die Definition des Dämpfungsfaktors in der tatsächlich zitierten Quelle lesen. Steht dort d für die Wahrscheinlichkeit, einem Link zu folgen, muss 1 − d den zufälligen Wechsel beschreiben. Bei d = 0,85 sind das 85 % und 15 %. Gleiche Zahlen allein reichen für die Beurteilung nicht aus.
3. Über `GET /api/chats/{chat_id}` die Zuordnung erneut prüfen. PDF und Web zählen getrennt ab 1 in der Reihenfolge ihrer ersten Verwendung. Die internen Zitate werden nicht gespeichert.

Die Debug-Zeilen `provenance=candidates`, `selected`, `cited` und `verified` zeigen die Herkunft der gültigen Kandidaten, der Auswahl, der strukturell lesbaren Modellverweise und der akzeptierten Quellen. Die Zuordnung zu Forschung, offiziellen Anbietern oder Marketing ist eine Heuristik. Die Kategorien sind kein Nachweis einer wissenschaftlichen Begutachtung.
