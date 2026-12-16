import { useState, useEffect, useCallback } from "react";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { api, configureApi, discoverSidecar, setProviderSelection, ProviderOption } from "./lib/api";
import ResumeStudio from "./components/ResumeStudio";
import InterviewGym from "./components/InterviewGym";
import { ChevronDown, Moon, Sun } from "lucide-react";

type Tab = "resume" | "interview";

const PROVIDER_DEFAULT_MODELS: Record<string, string> = {
  ollama: "qwen2.5:7b",
  groq: "llama-3.3-70b-versatile",
  openrouter: "meta-llama/llama-3.2-3b-instruct:free",
  gemini: "gemini-2.0-flash",
};

export default function App() {
  const [tab, setTab] = useState<Tab>("resume");
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [providers, setProviders] = useState<ProviderOption[]>([]);
  const [providerChoice, setProviderChoice] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("blox-provider") || "null") || { provider: "", model: "" };
    } catch {
      return { provider: "", model: "" };
    }
  });
  const [providerMenuOpen, setProviderMenuOpen] = useState(false);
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
      const response = await api.providers();
      // Keep the UI compatible with a sidecar that still returns the older
      // {name, available} provider shape while its process is being restarted.
      const p = response.map((item) => {
        const defaultModel = item.default_model || PROVIDER_DEFAULT_MODELS[item.name] || "default";
        const models = Array.isArray(item.models) ? item.models : [defaultModel];
        return { ...item, models, default_model: defaultModel };
      });
      setProviders(p);
      const saved = providerChoice.provider && p.find((item) => item.name === providerChoice.provider);
      const chosen = saved || p.find((item) => item.available) || p[0];
      if (chosen) {
        const model = saved && chosen.models.includes(providerChoice.model)
          ? providerChoice.model
          : chosen.models.includes(chosen.default_model) || chosen.models.length === 0
            ? chosen.default_model
            : chosen.models[0];
        const next = { provider: chosen.name, model };
        setProviderChoice(next);
        setProviderSelection(next.provider, next.model);
      }
      setReady(true);
    } catch (e: any) {
      setError(e.message || "Failed to connect to sidecar");
    }
  }, []);

  const selectedProvider = providers.find((provider) => provider.name === providerChoice.provider);
  const updateProvider = (name: string) => {
    const nextProvider = providers.find((provider) => provider.name === name);
    if (!nextProvider) return;
    const next = { provider: name, model: nextProvider.models.includes(nextProvider.default_model) || !nextProvider.models.length ? nextProvider.default_model : nextProvider.models[0] };
    setProviderChoice(next);
    setProviderSelection(next.provider, next.model);
  };
  const updateModel = (model: string) => {
    const next = { ...providerChoice, model };
    setProviderChoice(next);
    setProviderSelection(next.provider, next.model);
  };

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
    <div className="h-screen flex flex-col overflow-hidden">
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
          {selectedProvider && (
            <div className="relative">
              <button type="button" onClick={() => setProviderMenuOpen(!providerMenuOpen)}
                className="provider-trigger" aria-expanded={providerMenuOpen} aria-label="Choose AI provider and model">
                <span className={`provider-dot ${selectedProvider.available ? "is-ready" : ""}`} />
                <span>{selectedProvider.name}</span><span className="provider-divider" />
                <span className="max-w-36 truncate">{providerChoice.model}</span><ChevronDown size={14} />
              </button>
              {providerMenuOpen && (
                <div className="provider-menu">
                  <label>Provider
                    <select value={providerChoice.provider} onChange={(e) => updateProvider(e.target.value)}>
                      {providers.map((provider) => <option key={provider.name} value={provider.name}>{provider.name}{provider.available ? " · ready" : " · unavailable"}</option>)}
                    </select>
                  </label>
                  <label>Model
                    <select value={providerChoice.model} onChange={(e) => updateModel(e.target.value)}>
                      {(selectedProvider.models.length ? selectedProvider.models : [selectedProvider.default_model]).map((model) => <option key={model} value={model}>{model}</option>)}
                    </select>
                  </label>
                </div>
              )}
            </div>
          )}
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

      <main className="flex-1 min-h-0 overflow-hidden">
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
