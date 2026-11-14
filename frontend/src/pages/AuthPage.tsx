
import { useState, type FormEvent } from "react";
import { loginUser, registerUser } from "../services/api";

// Daten, die nach erfolgreicher Anmeldung benötigt werden.
interface AuthPageProps {
  onLogin: (token: string) => void;
}

export default function AuthPage({ onLogin }: AuthPageProps) {
  // Zwischen Anmeldung und Registrierung wechseln.
  const [mode, setMode] = useState<"login" | "register">("login");

  // Eingaben des Benutzers.
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  // Status für Ladeanzeige und Fehlermeldungen.
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Formular für Login oder Registrierung abschicken.
  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (loading) return;

    try {
      setLoading(true);
      setError("");

      // Bei der Registrierung zuerst ein neues Konto erstellen.
      if (mode === "register") {
        await registerUser(email, password);
      }

      // Danach anmelden und den JWT vom Backend erhalten.
      const result = await loginUser(email, password);

      // Den Token an die übergeordnete App-Komponente übergeben.
      onLogin(result.access_token);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Ein Fehler ist aufgetreten."
      );
    } finally {
      setLoading(false);
    }
  }

  // Wechselt zwischen Login und Registrierung.
  function changeMode() {
    setMode((current) => current === "login" ? "register" : "login");
    setError("");
  }

  return (
    <main
      style={{
        maxWidth: 420,
        margin: "80px auto",
        padding: 24,
        border: "1px solid #ddd",
        borderRadius: 12,
      }}
    >
      <h1>StudyAI 🎓</h1>

      <h2>
        {mode === "login" ? "Anmelden" : "Registrieren"}
      </h2>

      <p>
        {mode === "login"
          ? "Melde dich an, um deine Studienfächer zu verwalten."
          : "Erstelle ein neues StudyAI-Benutzerkonto."}
      </p>

      {/* Login- und Registrierungsformular */}
      <form onSubmit={handleSubmit}>
        <div style={{ marginBottom: 16 }}>
          <label htmlFor="email">E-Mail-Adresse</label>

          <input
            id="email"
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            autoComplete="email"
            required
            style={{
              display: "block",
              width: "100%",
              boxSizing: "border-box",
              padding: 10,
              marginTop: 6,
            }}
          />
        </div>

        <div style={{ marginBottom: 16 }}>
          <label htmlFor="password">Passwort</label>

          <input
            id="password"
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            autoComplete={
              mode === "login" ? "current-password" : "new-password"
            }
            minLength={mode === "register" ? 8 : undefined}
            required
            style={{
              display: "block",
              width: "100%",
              boxSizing: "border-box",
              padding: 10,
              marginTop: 6,
            }}
          />
        </div>

        {/* Fehlermeldung bei ungültigen Zugangsdaten */}
        {error && (
          <p role="alert" style={{ color: "red" }}>
            {error}
          </p>
        )}

        <button
          type="submit"
          disabled={loading}
          style={{ width: "100%", padding: 12 }}
        >
          {loading
            ? "Bitte warten..."
            : mode === "login"
              ? "Anmelden"
              : "Registrieren"}
        </button>
      </form>

      {/* Umschalten zwischen Anmeldung und Registrierung */}
      <p style={{ marginTop: 20, textAlign: "center" }}>
        {mode === "login"
          ? "Noch kein Konto?"
          : "Bereits registriert?"}
        {" "}
        <button type="button" onClick={changeMode}>
          {mode === "login" ? "Registrieren" : "Anmelden"}
        </button>
      </p>
    </main>
  );
}
