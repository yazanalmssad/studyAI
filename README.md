# StudyAI – KI-gestützter Lernassistent

StudyAI ist ein Semesterprojekt im Modul **Angewandte LLMs** an der Berliner Hochschule für Technik (BHT). Die Webanwendung unterstützt Studierende bei der Arbeit mit eigenen Vorlesungsunterlagen: PDFs werden verarbeitet und über Retrieval-Augmented Generation (RAG) für Chat, Zusammenfassungen, Lernkarten und Übungsklausuren nutzbar gemacht.

Der aktuelle Stand umfasst Meilenstein 1 und die umgesetzten Funktionen aus Meilenstein 2.

## Funktionsumfang

### Benutzer, Fächer und Dokumente

- Registrierung und Login mit E-Mail-Adresse und Passwort
- Passwort-Hashing mit Argon2 und JWT-Bearer-Authentifizierung
- JWT ausschließlich im React-Arbeitsspeicher; keine Speicherung in `localStorage` oder `sessionStorage`
- Benutzerbezogene Studienfächer erstellen, umbenennen und löschen
- PDF-Upload bis 20 MB, Dokumentliste, Verarbeitungsstatus und Löschung
- Lokale Speicherung der PDF-Dateien in `backend/uploads/`
- Zugriff auf Fächer, Dokumente und Lerninhalte nur für den jeweils angemeldeten Benutzer

### PDF-Verarbeitung und RAG

- Automatische Verarbeitung nach dem Upload über FastAPI `BackgroundTasks`
- Statusfolge `pending → processing → completed` beziehungsweise `failed`
- Textextraktion mit PyMuPDF unter Erhalt der Seitenzahlen
- Aufteilung in Chunks mit standardmäßig maximal 1.500 Zeichen und 200 Zeichen Überlappung bei langen Absätzen
- 768-dimensionale Gemini-Embeddings mit `gemini-embedding-001`
- Speicherung der Chunks und Vektoren in PostgreSQL mit pgvector
- Kosinus-Ähnlichkeitssuche innerhalb eines Dokuments oder über alle fertig verarbeiteten PDFs eines Fachs
- Quellenbasierte Gemini-Antworten mit Dokumentname, Seite und tatsächlich gefundenem Datenbank-Chunk

### KI-Chat und Lernfunktionen

- Fachbezogener RAG-Chat über alle vollständig verarbeiteten Unterlagen
- Dauerhaft gespeicherte Chatverläufe mit Erstellen, Umbenennen, Öffnen und Löschen
- Begrenzter Gesprächskontext für Folgefragen; der Verlauf dient nicht als Wissensquelle
- Gespeicherte KI-Zusammenfassungen pro Dokument mit erneuter Generierung
- Gespeicherte KI-Lernkartensätze pro Dokument
- Lernmodus mit aktiven und abgeschlossenen Sitzungen, Selbsteinschätzung und Wiederholungsrunden für nicht gewusste Karten
- Fortschrittsanzeige für Lernkartensitzungen

### Klausurmodus und Bewertung

- Generierung fachbezogener Übungsklausuren aus den verarbeiteten Unterlagen
- Single-Choice-, Multiple-Choice- und offene Fragen
- Dauerhafte Speicherung der Klausur, unveränderlicher Fragen- und Lösungssnapshot sowie automatische Antwortspeicherung
- Endgültige Abgabe; danach können Antworten nicht mehr verändert werden
- Deterministische Bewertung von Choice-Fragen und strukturierte Gemini-Bewertung offener Antworten
- Dauerhaft gespeicherte Gesamt- und Einzelergebnisse mit Punkten, Prozentwert, Feedback, Stärken, Verbesserungsmöglichkeiten, Musterlösungen und Quellen
- Wiederholtes Öffnen gespeicherter Ergebnisse ohne erneuten Gemini-Aufruf
- Genau eine Bewertung pro Klausur; parallele Erstbewertungen werden serverseitig serialisiert

## Tech-Stack

| Bereich | Technologien |
| --- | --- |
| Frontend | React 19, TypeScript 5, Vite 8, Tailwind CSS 4, lokale shadcn/ui-Komponenten, Lucide React, React Markdown |
| Backend | Python 3.11+, FastAPI, Pydantic 2, SQLAlchemy 2, Uvicorn |
| Datenbank | PostgreSQL 17, pgvector, JSONB, Psycopg 3 |
| KI | Google Gemini über `google-genai`; `gemini-embedding-001` und `gemini-3.5-flash-lite` |
| Authentifizierung | Argon2-Passworthashing, signierte JWTs mit HS256 |
| PDF-Verarbeitung | PyMuPDF, eigenes seitenbezogenes Chunking |

Die konkret verwendeten Python- und Node-Paketversionen stehen in `backend/requirements.txt` beziehungsweise `frontend/package.json`.

## Projektstruktur

```text
study-ai/
├── backend/
│   ├── app/
│   │   ├── core/          # JWT-Abhängigkeiten und Sicherheit
│   │   ├── models/        # SQLAlchemy-Modelle
│   │   ├── routers/       # FastAPI-Endpunkte
│   │   ├── schemas/       # Pydantic-Request- und Response-Schemas
│   │   └── services/      # PDF, Embeddings, RAG und KI-Logik
│   ├── tests/             # Unit-, Persistenz- und Regressionstests
│   ├── uploads/           # Laufzeitverzeichnis für hochgeladene PDFs
│   ├── main.py            # FastAPI-Anwendung
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/    # Fachbereiche und lokale UI-Komponenten
│   │   ├── pages/         # Login und Fächerübersicht
│   │   └── services/      # Typisierte REST-API-Anbindung
│   └── package.json
└── README.md
```

## Voraussetzungen

- Python 3.11 oder neuer
- Node.js `^20.19.0` oder `>=22.12.0`
- npm
- Docker Desktop beziehungsweise eine kompatible Docker-Installation
- Ein Gemini-API-Schlüssel

Die folgenden Beispiele verwenden PowerShell unter Windows.

## Installation und Start

### 1. PostgreSQL 17 mit pgvector starten

Für eine neue lokale Datenbank kann das pgvector-Image verwendet werden:

```powershell
docker run -d --name studyai-postgres -e POSTGRES_USER=studyai -e POSTGRES_PASSWORD=<LOKALES_PASSWORT> -e POSTGRES_DB=studyai_db -p 5433:5432 -v studyai_pgdata:/var/lib/postgresql/data pgvector/pgvector:pg17
```

Einen bereits angelegten Container starten:

```powershell
docker start studyai-postgres
```

Die Vektorerweiterung einmalig in der Datenbank aktivieren:

```powershell
docker exec studyai-postgres psql -U studyai -d studyai_db -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

Ein gewöhnliches `postgres:17`-Image enthält pgvector nicht zwingend. Für einen bestehenden Container muss die Erweiterung dort installiert sein, bevor die Tabellen mit Vektorspalten angelegt werden.

### 2. Backend einrichten

```powershell
cd C:\study-ai\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Im Verzeichnis `backend/` wird eine nicht eingecheckte Datei `.env` mit diesen Variablennamen benötigt:

| Variable | Zweck |
| --- | --- |
| `DATABASE_URL` | SQLAlchemy-Verbindungsadresse für PostgreSQL über Psycopg |
| `JWT_SECRET_KEY` | Geheimer Schlüssel zum Signieren der JWTs |
| `GEMINI_API_KEY` | API-Schlüssel für Gemini-Textgenerierung und Embeddings |

Einen geeigneten JWT-Schlüssel kann man lokal erzeugen:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```

Das Projekt verwendet derzeit kein Migrationswerkzeug. Nach der ersten Einrichtung und nach dem Hinzufügen neuer Modelle werden fehlende Tabellen so angelegt:

```powershell
.\.venv\Scripts\python.exe -c "from app.database import Base, engine; import app.models; Base.metadata.create_all(bind=engine)"
```

`create_all()` legt fehlende Tabellen und Constraints an, ersetzt aber keine Schema-Migrationen für spätere Änderungen an bereits vorhandenen Tabellen.

Backend starten:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

- Backend: <http://127.0.0.1:8000>
- Swagger UI: <http://127.0.0.1:8000/docs>
- OpenAPI-Schema: <http://127.0.0.1:8000/openapi.json>

### 3. Frontend einrichten

In einem zweiten Terminal:

```powershell
cd C:\study-ai\frontend
npm.cmd install
npm.cmd run dev
```

Das Frontend läuft auf <http://localhost:5174>. Der Port ist in `frontend/package.json` mit `--strictPort` fest konfiguriert.

Produktions-Build und Vorschau:

```powershell
npm.cmd run build
npm.cmd run preview
```

## RAG-Ablauf und Gemini-Integration

1. Nach dem PDF-Upload speichert StudyAI die Datei lokal und das Dokument zunächst mit dem Status `pending`.
2. Ein FastAPI-Hintergrundtask setzt den Status auf `processing`, extrahiert den Text seitenweise und erzeugt Chunks.
3. Für jeden Chunk wird mit `gemini-embedding-001` ein 768-dimensionales Dokument-Embedding erzeugt und zusammen mit Text, Seite und Dokument-ID gespeichert.
4. Für eine Frage erzeugt StudyAI ein separates Query-Embedding und lässt PostgreSQL/pgvector die ähnlichsten Chunks anhand der Kosinus-Distanz suchen.
5. Nur diese Datenbanktreffer werden mit eindeutigen Quellenmarkierungen an `gemini-3.5-flash-lite` übergeben. Im Fachchat können zusätzlich wenige vorherige Nachrichten zum Verständnis der Folgefrage mitgegeben werden.
6. Die API liefert die Gemini-Antwort zusammen mit den tatsächlich aus PostgreSQL stammenden Quellen zurück. Quellen und Seitenzahlen werden nicht aus einer Modellantwort übernommen.

Die gleichen verarbeiteten Dokument-Chunks bilden die Grundlage für Zusammenfassungen, Lernkarten und Klausurfragen. Strukturierte KI-Ausgaben werden serverseitig mit Pydantic validiert, bevor sie gespeichert oder zurückgegeben werden.

## Wichtige API-Endpunkte

Alle fachlichen Endpunkte sind JWT-geschützt. Der Token wird als `Authorization: Bearer <JWT>` übertragen. Die vollständige und aktuelle Übersicht ist in Swagger unter `/docs` verfügbar.

| Methode und Pfad | Funktion |
| --- | --- |
| `POST /api/auth/register` | Benutzer registrieren |
| `POST /api/auth/login` | Anmelden und JWT erhalten |
| `GET/POST /api/subjects/` | Eigene Fächer laden oder erstellen |
| `PUT/DELETE /api/subjects/{subject_id}` | Fach umbenennen oder löschen |
| `POST /api/documents/{subject_id}` | PDF hochladen und Verarbeitung starten |
| `GET /api/documents/subject/{subject_id}` | Dokumente und Verarbeitungsstatus laden |
| `DELETE /api/documents/{document_id}` | Dokument und abhängige Inhalte löschen |
| `POST /api/ai/ask` | RAG-Frage zu einem Dokument |
| `POST /api/ai/ask-subject` | RAG-Frage zu allen fertigen PDFs eines Fachs |
| `POST /api/chats/` | Fachbezogenen Chat erstellen |
| `POST /api/chats/{chat_id}/messages` | Nachricht senden, RAG-Antwort und Quellen speichern |
| `POST /api/ai/summarize-document` | Dokumentzusammenfassung erzeugen und speichern |
| `GET /api/ai/document-summary/{document_id}` | Gespeicherte Zusammenfassung laden |
| `POST /api/flashcards/` | Lernkartensatz erzeugen und speichern |
| `POST /api/flashcards/{deck_id}/study-sessions` | Lernmodus starten |
| `POST /api/flashcards/study-sessions/{session_id}/answers` | Selbsteinschätzung einer Karte speichern |
| `POST /api/exams/` | Fachbezogene Klausur erzeugen und speichern |
| `PUT /api/exams/{exam_id}/answers/{question_id}` | Klausurantwort automatisch speichern |
| `POST /api/exams/{exam_id}/submit` | Klausur endgültig abgeben |
| `POST /api/exams/{exam_id}/grade` | Bewertung einmalig erzeugen und speichern |
| `GET /api/exams/{exam_id}/grade` | Gespeicherte Bewertung ohne Gemini-Aufruf laden |

`POST /api/exams/{exam_id}/grade-preview` besteht aus Kompatibilitätsgründen weiter, ist in OpenAPI jedoch als veraltet markiert und verwendet ebenfalls den persistenten Bewertungsablauf.

## Automatisierte Prüfungen

### Backend

Die stabile, vollständig gemockte Suite ohne echte Gemini-Aufrufe wird aus `backend/` ausgeführt:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_chats tests.test_document_background_status tests.test_exam_generation tests.test_exam_persistence tests.test_exam_grading tests.test_exam_grade_persistence tests.test_flashcard_persistence tests.test_flashcards tests.test_study_sessions tests.test_subject_rag tests.test_summarization
```

Python-Syntaxprüfung:

```powershell
.\.venv\Scripts\python.exe -m compileall -q app tests
```

### Frontend

```powershell
cd C:\study-ai\frontend
npm.cmd run lint
npm.cmd run build
```

### Einschränkungen älterer Testskripte

Einige frühe Dateien in `backend/tests/` sind manuelle Integrationsskripte und keine vollständig isolierten Unit-Tests:

- `test_embedding.py` führt bereits beim Import einen echten Gemini-Embedding-Aufruf aus.
- `test_pdf.py` erwartet `backend/test-rag.pdf`; die vorhandene Beispieldatei liegt unter `backend/tests/test-rag.pdf`.
- `test_chunking.py` führt beim Import Code aus und erzeugt Konsolenausgaben.
- `test_document_processing.py`, `test_retrieval.py` und `test_rag.py` benötigen beim direkten oder pytest-basierten Aufruf eine laufende Datenbank, vorbereitete Daten und teilweise echte Gemini-Aufrufe.

Deshalb ist eine pauschale `unittest discover`- oder pytest-Ausführung derzeit nicht vollständig hermetisch. Für reproduzierbare automatische Prüfungen sollte die oben aufgeführte gemockte Suite verwendet werden.

## Bekannte Einschränkungen

- StudyAI ist derzeit für eine lokale Entwicklungs- und Demonstrationsumgebung ausgelegt.
- JWTs sind 30 Minuten gültig und werden nur im React-Arbeitsspeicher gehalten; nach einem Neuladen ist eine erneute Anmeldung erforderlich.
- PDF-Dateien liegen lokal im Backend-Dateisystem. Für mehrere Backend-Instanzen wäre gemeinsamer Objektspeicher erforderlich.
- Die PDF-Verarbeitung verwendet FastAPI `BackgroundTasks` und keine externe Job-Queue. Ein Prozessabbruch kann laufende Aufgaben unterbrechen.
- Das Datenbankschema wird aktuell über SQLAlchemy `create_all()` angelegt; versionierte Migrationen sind noch nicht eingerichtet.
- KI-Funktionen benötigen Netzwerkzugriff und ein gültiges Gemini-Kontingent. Modellfehler werden behandelt, können die jeweilige Generierung aber verhindern.
- Pro Klausur wird genau eine gespeicherte Bewertung geführt; Neubewertungen und Notenschlüssel sind nicht Bestandteil des aktuellen Stands.

## Sicherheit und Datenhaltung

- Passwörter werden ausschließlich gehasht gespeichert.
- Alle benutzerbezogenen Abfragen prüfen die Eigentümerschaft serverseitig.
- Interne Klausurlösungen werden vor der Abgabe nicht über öffentliche Klausur-Schemas ausgeliefert.
- Gemini-API-Schlüssel und Datenbankzugangsdaten verbleiben im Backend und gehören ausschließlich in `backend/.env`.
- `.env`, Uploads und lokale Zugangsdaten dürfen nicht in die Versionsverwaltung aufgenommen werden.
