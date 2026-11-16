
# StudyAI – KI-gestützter Lernassistent

Semesterprojekt im Modul Angewandte LLMs  
Berliner Hochschule für Technik (BHT)

## Projektbeschreibung

StudyAI ist eine Webanwendung zur Unterstützung von Studierenden bei der Klausurvorbereitung.

In Meilenstein 1 wurde die grundlegende Infrastruktur und Basisfunktionalität ohne KI-Integration umgesetzt.

## Technologien

- Frontend: React, TypeScript, Vite
- Backend: Python, FastAPI
- Datenbank: PostgreSQL 17 (Docker)
- ORM: SQLAlchemy
- Authentifizierung: JWT und Argon2
- Versionsverwaltung: Git / GitLab

## Umgesetzte Funktionen – Meilenstein 1

- Benutzerregistrierung und Login
- Passwort-Hashing mit Argon2
- JWT-basierte Authentifizierung
- Studienfächer erstellen, anzeigen, bearbeiten und löschen
- PDF-Dokumente hochladen, anzeigen und löschen
- Benutzerbezogene Zugriffsprüfung
- Speicherung in PostgreSQL
- Lokale Speicherung hochgeladener PDFs

## Voraussetzungen

- Python
- Node.js und npm
- Docker Desktop

## Installation und Start

### 1. PostgreSQL starten

Docker Desktop starten.

Wenn der Container bereits existiert:

```powershell
docker start studyai-postgres
```

Bei einer Neuinstallation zunächst PostgreSQL bereitstellen:

```powershell
docker run -d --name studyai-postgres -e POSTGRES_USER=studyai -e POSTGRES_PASSWORD=LOKALES_PASSWORT -e POSTGRES_DB=studyai_db -p 5433:5432 -v studyai_pgdata:/var/lib/postgresql/data postgres:17
```

`LOKALES_PASSWORT` durch ein selbst gewähltes Passwort ersetzen.

### 2. Backend vorbereiten

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Im Ordner `backend` eine `.env` erstellen:

```dotenv
DATABASE_URL=postgresql+psycopg://studyai:LOKALES_PASSWORT@localhost:5433/studyai_db
JWT_SECRET_KEY=EIN_ZUFAELLIGER_GEHEIMER_SCHLUESSEL
```

Einen sicheren JWT-Schlüssel erzeugen:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```

Den erzeugten Schlüssel in die `.env` eintragen.

Datenbanktabellen erstellen:

```powershell
.\.venv\Scripts\python.exe -c "from app.database import Base, engine; import app.models; Base.metadata.create_all(bind=engine)"
```

Backend starten:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

Backend: http://127.0.0.1:8000  
API-Dokumentation: http://127.0.0.1:8000/docs

### 3. Frontend vorbereiten

Ein zweites PowerShell-Terminal öffnen:

```powershell
cd frontend
npm install
npm.cmd run dev
```

Frontend: http://localhost:5174

## Tests

Folgende Funktionen wurden manuell getestet:

- Registrierung und Login
- Anmeldung mit falschem Passwort
- JWT-geschützte API-Endpunkte
- Fächer erstellen, abrufen, bearbeiten und löschen
- PDF-Upload und PDF-Löschung
- Benutzerbezogene Zugriffskontrolle
- Dauerhafte Speicherung in PostgreSQL

## Bekannte Einschränkungen

- Die Anwendung läuft derzeit lokal.
- JWTs werden im React-Arbeitsspeicher verwaltet; nach einem Neuladen ist eine erneute Anmeldung erforderlich.
- Die KI-Funktionalitäten werden in Meilenstein 2 implementiert.
- Automatisierte Tests und weitergehende Fehlerbehandlung sind noch ausbaufähig.

## Ausblick – Meilenstein 2

- Integration der Gemini API
- Verarbeitung und Analyse hochgeladener PDF-Dokumente
- Retrieval-Augmented Generation (RAG)
- Quellenbasierter Chat
- KI-gestützte Zusammenfassungen und Lernfunktionen
