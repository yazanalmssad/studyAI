import {
  ArrowRight,
  BookOpenCheck,
  CheckCircle2,
  FileText,
  GraduationCap,
  Loader2,
  LockKeyhole,
  Mail,
} from "lucide-react";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { loginUser, registerUser } from "@/services/api";

interface AuthPageProps {
  onLogin: (token: string) => void;
}

const benefits = [
  { icon: BookOpenCheck, text: "Studienfächer zentral organisieren" },
  { icon: FileText, text: "Vorlesungsunterlagen sicher verwalten" },
  { icon: CheckCircle2, text: "Strukturiert auf Klausuren vorbereiten" },
];

export default function AuthPage({ onLogin }: AuthPageProps) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (loading) return;

    try {
      setLoading(true);
      setError("");

      if (mode === "register") {
        await registerUser(email, password);
      }

      const result = await loginUser(email, password);
      onLogin(result.access_token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ein Fehler ist aufgetreten.");
    } finally {
      setLoading(false);
    }
  }

  function changeMode(nextMode: "login" | "register") {
    setMode(nextMode);
    setError("");
  }

  const isLogin = mode === "login";

  return (
    <main className="grid min-h-svh bg-white lg:grid-cols-[1.05fr_0.95fr]">
      <section className="relative hidden overflow-hidden bg-blue-700 px-12 py-10 text-white lg:flex lg:flex-col lg:justify-between xl:px-20">
        <div className="absolute -left-24 top-1/3 size-80 rounded-full bg-blue-400/20 blur-3xl" />
        <div className="absolute -right-20 -top-20 size-96 rounded-full bg-cyan-300/15 blur-3xl" />

        <div className="relative flex items-center gap-3">
          <span className="grid size-11 place-items-center rounded-xl bg-white/15 ring-1 ring-white/20">
            <GraduationCap className="size-6" aria-hidden="true" />
          </span>
          <span className="text-xl font-bold tracking-tight">StudyAI</span>
        </div>

        <div className="relative max-w-xl">
          <p className="mb-4 text-sm font-semibold uppercase tracking-[0.22em] text-blue-200">
            Deine Lernplattform
          </p>
          <h1 className="text-4xl font-bold leading-tight tracking-tight xl:text-5xl">
            Deine Unterlagen. Deine Fächer. Ein klarer Lernplan.
          </h1>
          <p className="mt-5 max-w-lg text-lg leading-8 text-blue-100">
            Organisiere deine Klausurvorbereitung an einem Ort und behalte auch in
            intensiven Lernphasen den Überblick.
          </p>

          <ul className="mt-10 space-y-4">
            {benefits.map(({ icon: Icon, text }) => (
              <li key={text} className="flex items-center gap-3 text-blue-50">
                <span className="grid size-9 place-items-center rounded-lg bg-white/10">
                  <Icon className="size-4.5" aria-hidden="true" />
                </span>
                <span className="font-medium">{text}</span>
              </li>
            ))}
          </ul>
        </div>

        <p className="relative text-sm text-blue-200">Semesterprojekt · Meilenstein 1</p>
      </section>

      <section className="flex min-h-svh items-center justify-center bg-slate-50 px-4 py-10 sm:px-8">
        <div className="w-full max-w-md">
          <div className="mb-8 flex items-center gap-3 lg:hidden">
            <span className="grid size-10 place-items-center rounded-xl bg-blue-600 text-white shadow-sm">
              <GraduationCap className="size-5" aria-hidden="true" />
            </span>
            <span className="text-xl font-bold tracking-tight text-slate-950">StudyAI</span>
          </div>

          <div className="mb-7">
            <p className="mb-2 text-sm font-semibold text-blue-600">
              {isLogin ? "Willkommen zurück" : "Konto erstellen"}
            </p>
            <h2 className="text-3xl font-bold tracking-tight text-slate-950">
              {isLogin ? "Bei StudyAI anmelden" : "Starte mit StudyAI"}
            </h2>
            <p className="mt-3 leading-7 text-slate-600">
              {isLogin
                ? "Melde dich an und setze deine Klausurvorbereitung fort."
                : "Erstelle ein Konto und organisiere deine Lernunterlagen."}
            </p>
          </div>

          <Card className="border-slate-200 shadow-xl shadow-slate-200/40">
            <CardContent className="p-5 sm:p-7">
              <div className="mb-6 grid grid-cols-2 rounded-lg bg-slate-100 p-1" aria-label="Anmeldemodus">
                <button
                  type="button"
                  onClick={() => changeMode("login")}
                  aria-pressed={isLogin}
                  className={`rounded-md px-3 py-2 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 ${
                    isLogin ? "bg-white text-slate-950 shadow-sm" : "text-slate-500 hover:text-slate-800"
                  }`}
                >
                  Anmelden
                </button>
                <button
                  type="button"
                  onClick={() => changeMode("register")}
                  aria-pressed={!isLogin}
                  className={`rounded-md px-3 py-2 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 ${
                    !isLogin ? "bg-white text-slate-950 shadow-sm" : "text-slate-500 hover:text-slate-800"
                  }`}
                >
                  Registrieren
                </button>
              </div>

              <form onSubmit={handleSubmit} className="space-y-5">
                <div className="space-y-2">
                  <Label htmlFor="email">E-Mail-Adresse</Label>
                  <div className="relative">
                    <Mail className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
                    <Input
                      id="email"
                      type="email"
                      value={email}
                      onChange={(event) => setEmail(event.target.value)}
                      autoComplete="email"
                      placeholder="name@hochschule.de"
                      className="pl-10"
                      required
                    />
                  </div>
                </div>

                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-3">
                    <Label htmlFor="password">Passwort</Label>
                    {!isLogin && <span className="text-xs text-slate-500">Mindestens 8 Zeichen</span>}
                  </div>
                  <div className="relative">
                    <LockKeyhole className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
                    <Input
                      id="password"
                      type="password"
                      value={password}
                      onChange={(event) => setPassword(event.target.value)}
                      autoComplete={isLogin ? "current-password" : "new-password"}
                      minLength={isLogin ? undefined : 8}
                      maxLength={128}
                      placeholder="Dein Passwort"
                      className="pl-10"
                      required
                    />
                  </div>
                </div>

                {error && (
                  <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700">
                    {error}
                  </div>
                )}

                <Button type="submit" size="lg" className="w-full" disabled={loading}>
                  {loading ? (
                    <>
                      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                      {isLogin ? "Anmeldung läuft …" : "Konto wird erstellt …"}
                    </>
                  ) : (
                    <>
                      {isLogin ? "Anmelden" : "Konto erstellen"}
                      <ArrowRight className="size-4" aria-hidden="true" />
                    </>
                  )}
                </Button>
              </form>
            </CardContent>
          </Card>

          <p className="mt-6 text-center text-sm text-slate-500">
            {isLogin ? "Noch kein Konto?" : "Bereits registriert?"}{" "}
            <button
              type="button"
              onClick={() => changeMode(isLogin ? "register" : "login")}
              className="font-semibold text-blue-600 underline-offset-4 hover:underline focus-visible:rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
            >
              {isLogin ? "Jetzt registrieren" : "Zur Anmeldung"}
            </button>
          </p>
        </div>
      </section>
    </main>
  );
}
