import { GraduationCap, LogOut } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import AuthPage from "@/pages/AuthPage";
import SubjectsPage from "@/pages/SubjectsPage";

function App() {
  // Der JWT bleibt bewusst nur im React-Arbeitsspeicher.
  const [token, setToken] = useState<string | null>(null);

  if (!token) {
    return <AuthPage onLogin={setToken} />;
  }

  return (
    <div className="min-h-svh bg-slate-50">
      <header className="sticky top-0 z-40 border-b border-slate-200/80 bg-white/90 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3" aria-label="StudyAI">
            <span className="grid size-10 place-items-center rounded-xl bg-blue-600 text-white shadow-sm shadow-blue-200">
              <GraduationCap className="size-5" aria-hidden="true" />
            </span>
            <div>
              <p className="text-base font-bold tracking-tight text-slate-950">StudyAI</p>
              <p className="hidden text-xs text-slate-500 sm:block">Deine Lernzentrale</p>
            </div>
          </div>

          <Button variant="ghost" size="sm" onClick={() => setToken(null)}>
            <LogOut className="size-4" aria-hidden="true" />
            Abmelden
          </Button>
        </div>
      </header>

      <SubjectsPage token={token} />
    </div>
  );
}

export default App;
