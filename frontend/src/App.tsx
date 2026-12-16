import { useState, useEffect, useCallback } from "react";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { api, configureApi, discoverSidecar } from "./lib/api";
import ResumeStudio from "./components/ResumeStudio";
import InterviewGym from "./components/InterviewGym";
import { Moon, Sun } from "lucide-react";

type Tab = "resume" | "interview";

export default function App() {
  const [tab, setTab] = useState<Tab>("resume");
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [providers, setProviders] = useState<{ name: string; available: boolean }[]>([]);
  const [theme, setTheme] = useState<"warm" | "dark">(() => {
    return localStorage.getItem("blox-theme") === "dark" ? "dark" : "warm";
  });

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("blox-theme", theme);
  }, [theme]);

  const init = useCallback(async () => {
    try {
      // Packaged and development desktop shells report startup errors directly.
      // Browser development discovers the sidecar through Vite or common ports.
      const injected = (window as any).__BLOX__;
      if (injected?.port && injected?.token) {
        configureApi(injected.port, injected.token);
      } else {
        if (isTauri()) {
          const runtime = await invoke<{ port: number; token: string }>("get_runtime");
          configureApi(runtime.port, runtime.token);
        } else {
          const found = await discoverSidecar();
          if (!found) {
            setError(
              "Sidecar not reachable. Start it using the browser development instructions in the README."
            );
            return;
          }
        }
      }
      await api.health();
      const p = await api.providers();
      setProviders(p);
      setReady(true);
    } catch (e: any) {
      setError(e.message || "Failed to connect to sidecar");
    }
  }, []);

  useEffect(() => {
    init();
  }, [init]);

  if (error) {
    return (
      <div className="min-h-screen flex items-center justify-center p-8">
        <div className="max-w-md text-center space-y-4">
          <h1 className="text-2xl font-semibold">Blox</h1>
          <p className="text-muted-foreground">{error}</p>
          {!isTauri() && (
            <p className="text-sm text-muted-foreground">
              Run <code className="bg-muted px-1 rounded">uv run python run.py --port 8765</code>{" "}
              inside <code className="bg-muted px-1 rounded">sidecar/</code>.
            </p>
          )}
          <button
            onClick={() => {
              setError(null);
              init();
            }}
            className="px-4 py-2 bg-primary text-primary-foreground rounded-md text-sm"
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  if (!ready) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <p className="text-muted-foreground">Connecting to local sidecar…</p>
      </div>
    );
  }

  return (
    <div className="min-h-screen flex flex-col">
      <header className="app-header border-b border-border px-4 h-14 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-6">
          <span className="brand-mark font-semibold tracking-tight">blox</span>
          <nav className="flex gap-1">
            <TabButton active={tab === "resume"} onClick={() => setTab("resume")}>
              Resume Studio
            </TabButton>
            <TabButton active={tab === "interview"} onClick={() => setTab("interview")}>
              Interview Gym
            </TabButton>
          </nav>
        </div>
        <div className="flex items-center gap-3 text-xs text-muted-foreground">
          {providers.map((p) => (
            <span key={p.name} className="flex items-center gap-1">
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  p.available ? "bg-emerald-500" : "bg-zinc-600"
                }`}
              />
              {p.name}
            </span>
          ))}
          <button
            type="button"
            onClick={() => setTheme(theme === "warm" ? "dark" : "warm")}
            aria-label={`Switch to ${theme === "warm" ? "dark" : "warm"} theme`}
            title={`Switch to ${theme === "warm" ? "dark" : "warm"} theme`}
            className="theme-toggle ml-1"
          >
            {theme === "warm" ? <Moon size={16} /> : <Sun size={16} />}
          </button>
        </div>
      </header>

      <main className="flex-1 overflow-hidden">
        {tab === "resume" ? <ResumeStudio /> : <InterviewGym />}
      </main>
    </div>
  );
}

function TabButton({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      className={`px-3 py-1.5 text-sm rounded-md transition-colors ${
        active
          ? "bg-accent text-foreground"
          : "text-muted-foreground hover:text-foreground"
      }`}
    >
      {children}
    </button>
  );
}
