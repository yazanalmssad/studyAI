# Webantworten prüfen

## Automatisierte Prüfung

Im Verzeichnis `backend` in PowerShell ausführen.

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_web_chat_regression tests.test_chat_web tests.test_web_search tests.test_web_evidence tests.test_chats tests.test_subject_rag
```

Die Tests ersetzen Gemini und Tavily durch kontrollierte Antworten. Die 14 Swagger-Fälle nutzen fünf synthetische PDF-Abschnitte, echte FastAPI-Routen und JWT-Prüfung mit SQLite im Arbeitsspeicher. SQLite führt auch die Retrieval-Filter aus. Der Test ersetzt die pgvector-Distanz, damit dieselben fünf Abschnitte reproduzierbar zur Verfügung stehen.

Python vergleicht jeden Beleg mit dem Text des zugehörigen ausgewählten Treffers. Einfache Zahlen-, Einheiten- und Wiederholungsprüfungen erkennen bestimmte Fehler. Die Tests belegen das Verhalten bei diesen Eingaben. Sie messen weder die fachliche Qualität des Live-Modells noch die Richtigkeit beliebiger mathematischer Aussagen.

## Getrennte Live-Prüfung

Im Verzeichnis `backend` mit der bestehenden lokalen Konfiguration ausführen.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.live_web_chat --live
```

Diese Prüfung sendet die synthetischen Testfragen der Fälle 2, 3, 4, 5, 6, 10 und 13 an Gemini und Tavily. Sie gibt die erzeugten Antworten und gekürzte Quellenauszüge aus. Die Strukturprüfung erfasst unter anderem Quellen, fehlende Aufgaben und das Rechenergebnis. Prüfe zusätzlich, ob die Belegstelle die fachliche Erklärung tatsächlich trägt. Der Lauf zählt HTTP-Versuche einschließlich Wiederholungsversuchen und nutzt die fünf synthetischen Chunks mit einem lokalen Vektor. Der Aufruf lässt sich mit `--cases`, `--text-budget` und `--tavily-budget` auf verbleibende Fälle und Kontingente beschränken.

## Abdeckung und Grenzen

Eine Basic-Suche liefert bis zu zehn kurze Kandidaten. Das lokale Re-Ranking reserviert unter den bis zu fünf ausgewählten Quellen Platz für verschiedene offene Themen, wenn passende Kandidaten vorliegen. Jede noch offene Aufgabe behält eine Kennung und eine Liste passender Quellenindizes. Fehlt nach der Belegprüfung eine Aufgabe, weist die Antwort darauf hin.

Ein Sprachcode steuert den sichtbaren Antworttext. Originalzitate behalten ihre Quellsprache. Das Backend kann den Wortlaut, Quellenindizes und einige numerische Beziehungen prüfen. Die fachliche Zuordnung von Aussagen und die Zerlegung unstrukturierter Fragen bleiben modellabhängig. Die lokale Rechnung unterstützt die euklidische Distanz für zwei benannte Vektoren, wenn ein zugeordneter Auszug die Rechenregel belegt. Bei anderen Aufgaben oder fehlenden Formeln kann die Berechnung offen bleiben.

Für einen Gemini-Textaufruf greift bei HTTP 503 oder einem vorübergehenden Transportfehler höchstens ein SDK-Retry mit kurzer Verzögerung. Er wiederholt denselben Aufruf. Tavily und die Embedding-Erstellung werden dabei nicht erneut ausgeführt.

## Manuelle Prüfung mit Swagger

Backend mit `--log-level debug` starten und in Swagger anmelden. Im eigenen Chat mit fertig verarbeiteten PDFs über `POST /api/chats/{chat_id}/messages` jeweils `allow_web_search` auf `true` setzen. Diese Versuche können API-Kontingent verbrauchen.

1. Bei „Was sind Embeddings und wie funktioniert der HNSW-Algorithmus?“ sollte das Beispiel aus einer PDF mit „Auto“ und „Pkw“ nur im PDF-Teil stehen. Wenn HNSW in den Unterlagen fehlt, prüfe die Ergänzung gegen die Webauszüge.
2. Bei „Wie funktioniert der PageRank-Algorithmus von Google?“ die Definition des Dämpfungsfaktors in der tatsächlich zitierten Quelle lesen. Steht dort d für die Wahrscheinlichkeit, einem Link zu folgen, muss 1 − d den zufälligen Wechsel beschreiben. Bei d = 0,85 sind das 85 % und 15 %. Gleiche Zahlen allein reichen für die Beurteilung nicht aus.
3. Über `GET /api/chats/{chat_id}` die Zuordnung erneut prüfen. PDF und Web zählen getrennt ab 1 in der Reihenfolge ihrer ersten Verwendung. Die internen Zitate werden nicht gespeichert.

Die Debug-Zeilen `provenance=candidates`, `selected`, `cited` und `verified` zeigen die Herkunft der gültigen Kandidaten, der Auswahl, der strukturell lesbaren Modellverweise und der akzeptierten Quellen. Die Zuordnung zu Forschung, offiziellen Anbietern oder Marketing ist eine Heuristik. Die Kategorien sind kein Nachweis einer wissenschaftlichen Begutachtung.
