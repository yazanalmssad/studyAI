# StudyAI-Frontend

Das Frontend von StudyAI ist eine responsive React-/TypeScript-Anwendung für die Arbeit mit Studienfächern, PDF-Unterlagen und den KI-gestützten Lernfunktionen des FastAPI-Backends.

Die vollständige Projektbeschreibung einschließlich PostgreSQL-/pgvector-Einrichtung, Backend-Konfiguration, RAG-Ablauf, API-Endpunkten und Testhinweisen steht in der [Projekt-README](../README.md).

## Technologien

- React 19 und TypeScript 5
- Vite 8
- Tailwind CSS 4
- Lokale shadcn/ui-Komponenten auf Basis von Radix UI
- Lucide React Icons
- React Markdown mit GitHub-Flavored Markdown

## Bereiche

- Registrierung und Login
- Fächer- und PDF-Verwaltung mit Verarbeitungsstatus
- Fachbezogener RAG-Chat mit gespeicherten Verläufen
- Gespeicherte KI-Zusammenfassungen
- Lernkarten, Lernmodus und Fortschritt
- Übungsklausuren mit automatischer Antwortspeicherung
- Gespeicherte Klausurbewertungen mit Gesamt- und Einzelergebnissen

Der JWT wird nur im React-Arbeitsspeicher gehalten und bei API-Aufrufen im Bearer-Header übertragen.

## Entwicklung

Voraussetzungen: Node.js `^20.19.0` oder `>=22.12.0` und ein laufendes StudyAI-Backend auf `http://127.0.0.1:8000`.

```powershell
cd C:\study-ai\frontend
npm.cmd install
npm.cmd run dev
```

Der Entwicklungsserver verwendet fest Port 5174:

- Frontend: <http://localhost:5174>
- Backend: <http://127.0.0.1:8000>
- Swagger UI: <http://127.0.0.1:8000/docs>

## Qualitätssicherung

```powershell
npm.cmd run lint
npm.cmd run build
```

Eine Produktionsvorschau des Builds startet mit:

```powershell
npm.cmd run preview
```

## Wichtige Verzeichnisse

```text
src/
├── components/       # Funktionsbereiche und UI-Komponenten
│   └── ui/           # Lokale shadcn/ui-Bausteine
├── pages/            # Authentifizierung und Fächerübersicht
├── services/api.ts   # Typisierte Kommunikation mit der FastAPI-REST-API
├── App.tsx
└── index.css         # Tailwind-CSS und globale Styles
```

Die API-Basisadresse ist aktuell in `src/services/api.ts` auf das lokale Backend festgelegt.
