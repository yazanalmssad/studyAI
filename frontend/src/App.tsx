import { useEffect, useState } from "react";

function App() {
  const [message, setMessage] = useState("Verbinde mit Backend...");

  useEffect(() => {
    fetch("http://127.0.0.1:8000/")
      .then((response) => {
        if (!response.ok) {
          throw new Error("Backend nicht erreichbar");
        }
        return response.json();
      })
      .then((data) => setMessage(data.message))
      .catch(() => setMessage("Fehler bei der Backend-Verbindung"));
  }, []);

  return (
    <div style={{ padding: "40px", textAlign: "center" }}>
      <h1>StudyAI 🎓</h1>
      <h2>{message}</h2>
    </div>
  );
}

export default App;