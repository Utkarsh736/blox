/**
 * Local sidecar client. Reads runtime token + port from the discovery file
 * (written by the Python process) or falls back to env for dev.
 */

export type ResumeSummary = {
  id: number;
  kind: string;
  source_filename?: string;
  parent_id?: number;
  created_at?: string;
  has_json: boolean;
};

export type JDSummary = {
  id: number;
  title?: string;
  company?: string;
  created_at?: string;
};

export type SessionSummary = {
  id: number;
  round_type: string;
  mode: string;
  status: string;
  difficulty?: string;
  started_at?: string;
  ended_at?: string;
  has_score: boolean;
};

export type Message = {
  id?: number;
  role: string;
  content: string;
  decision?: any;
  created_at?: string;
};

let baseUrl = "http://127.0.0.1:8765";
let token = "";

/** Call once at app start (Tauri will invoke this after spawning sidecar). */
export function configureApi(port: number, launchToken: string) {
  baseUrl = `http://127.0.0.1:${port}`;
  token = launchToken;
}

/** Dev fallback: read the runtime file via the Vite middleware, then try ports. */
export async function discoverSidecar(): Promise<boolean> {
  // In Tauri the Rust side reads ~/.local/share/blox/runtime/sidecar.json
  // and calls configureApi. In browser dev the Vite server exposes the same file.
  try {
    const r = await fetch("/__blox__", { signal: AbortSignal.timeout(800) });
    if (r.ok) {
      const info = await r.json();
      if (info.port && info.token) {
        configureApi(info.port, info.token);
        return true;
      }
    }
  } catch {
    /* not running under Vite */
  }

  const tryPorts = [8765, 8000, 8080];
  for (const p of tryPorts) {
    try {
      const r = await fetch(`http://127.0.0.1:${p}/health`, { signal: AbortSignal.timeout(800) });
      if (r.ok) {
        baseUrl = `http://127.0.0.1:${p}`;
        // Token must still be supplied for non-health routes
        return true;
      }
    } catch {
      /* continue */
    }
  }
  return false;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) headers.set("X-Blox-Token", token);
  if (!(init.body instanceof FormData) && !headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(`${baseUrl}${path}`, { ...init, headers });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

export const api = {
  health: () => request<{ status: string }>("/health"),

  listResumes: () => request<ResumeSummary[]>("/api/resumes"),
  getResume: (id: number) => request<any>(`/api/resumes/${id}`),
  uploadResume: async (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<any>("/api/resumes/upload", { method: "POST", body: fd });
  },
  resumeFromText: (text: string) =>
    request<any>("/api/resumes/text", { method: "POST", body: JSON.stringify({ text }) }),

  listJds: () => request<JDSummary[]>("/api/jds"),
  getJd: (id: number) => request<any>(`/api/jds/${id}`),
  createJd: (text: string, title?: string, company?: string) =>
    request<any>("/api/jds", {
      method: "POST",
      body: JSON.stringify({ text }),
    }),

  match: async (resumeId: number, jdId: number) => {
    const fd = new FormData();
    fd.append("resume_id", String(resumeId));
    fd.append("jd_id", String(jdId));
    return request<{ match: any; latency_ms: number }>("/api/match", {
      method: "POST",
      body: fd,
    });
  },

  tailor: (resumeId: number, jdId: number, prompt = "") =>
    request<any>("/api/tailor", {
      method: "POST",
      body: JSON.stringify({ resume_id: resumeId, jd_id: jdId, prompt }),
    }),

  listSessions: () => request<SessionSummary[]>("/api/sessions"),
  createSession: (payload: {
    resume_id?: number;
    jd_id?: number;
    round_type: string;
    mode: string;
    difficulty?: string;
  }) => request<{ id: number; status: string }>("/api/sessions", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  getSession: (id: number) => request<any>(`/api/sessions/${id}`),
  startSession: (id: number) =>
    request<any>(`/api/sessions/${id}/start`, { method: "POST" }),
  answerSession: (id: number, content: string) =>
    request<any>(`/api/sessions/${id}/answer`, {
      method: "POST",
      body: JSON.stringify({ content }),
    }),
  endSession: (id: number) =>
    request<any>(`/api/sessions/${id}/end`, { method: "POST" }),

  providers: () => request<{ name: string; available: boolean }[]>("/api/providers"),
  usage: () => request<any[]>("/api/usage"),
};
