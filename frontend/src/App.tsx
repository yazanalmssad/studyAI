
import { useState } from "react";

import AuthPage from "./pages/AuthPage";
import SubjectsPage from "./pages/SubjectsPage";

function App() {
  // JWT des angemeldeten Benutzers im React-Arbeitsspeicher speichern.
  // Nach einem Neuladen der Webseite muss man sich erneut anmelden.
  const [token, setToken] = useState<string | null>(null);

  // Wird nach erfolgreicher Anmeldung aufgerufen.
  function handleLogin(accessToken: string) {
    setToken(accessToken);
  }

  // Beim Logout den Token aus dem Arbeitsspeicher entfernen.
  function handleLogout() {
    setToken(null);
  }

  // Ohne JWT zeigen wir die Login- und Registrierungsseite.
  if (!token) {
    return <AuthPage onLogin={handleLogin} />;
  }

  // Nach erfolgreicher Anmeldung die Fächerverwaltung anzeigen.
  return (
    <div>
      <header
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          padding: "16px 24px",
          borderBottom: "1px solid #ddd",
        }}
      >
        <strong>StudyAI 🎓</strong>

        <button type="button" onClick={handleLogout}>
          Abmelden
        </button>
      </header>

      {/* JWT an die Fächerverwaltung weitergeben. */}
<SubjectsPage token={token} />
    </div>
  );
}

export default App;
