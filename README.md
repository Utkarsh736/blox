# Blox

**Local-first Resume Studio & Interview Mentor** for Ubuntu (and other Linux desktops).

All user data stays on your machine. The only network calls are optional LLM API requests you explicitly configure (Groq, OpenRouter, Gemini, etc.). Ollama is preferred when available.

## Features (MVP)

- **Resume Studio**
  - Upload PDF / DOCX / TXT
  - Structured extraction (contact, experience, skills, …)
  - Job description parsing
  - Deterministic skill match + gap analysis
  - Two-pass tailored rewrite (draft + fact-check critique)
- **Interview Gym**
  - HR / Technical / Coding / System Design rounds
  - Adaptive follow-ups via a typed decision layer
  - End-of-round scoring with actionable feedback
  - Text mode (voice cascade planned)
- **Security & locality**
  - FastAPI sidecar bound to `127.0.0.1`
  - Per-launch random token required for all non-health endpoints
  - Data under `~/.local/share/blox/` (mode 700)
  - No telemetry, no auth system, single local profile

## Architecture

```
Tauri 2 (Rust shell)  →  React/Vite UI
         │
         └── spawns Python FastAPI sidecar (ephemeral port + token)
                    │
                    ├── Resume pipeline
                    ├── Interview state machine
                    └── LLM provider router
                         Ollama → Groq → OpenRouter → Gemini
```

## Build requirements

- Ubuntu 24.04+ / 26.04 LTS (or similar)
- Python 3.12 (managed automatically by [`uv`](https://docs.astral.sh/uv/))
- [uv](https://docs.astral.sh/uv/) for the sidecar
- Node.js 20+ (the frontend dependencies include the Tauri CLI)
- Rust toolchain (for building the Tauri shell)
- PyInstaller (installed automatically by the Tauri packaging hook)
- Optional: [Ollama](https://ollama.com) with a small model (`qwen2.5:7b` or similar)

**Resource note:** Local large models need significant RAM. On constrained machines, configure free-tier API keys and leave Ollama as an optional first hop.

## Quick start (development)

### 1. Sidecar

```bash
cd sidecar
uv sync

cp .env.example .env
# Edit .env — add GROQ_API_KEY / OPENROUTER_API_KEY / GEMINI_API_KEY as desired

uv run python run.py --port 8765
```

`uv sync` installs the lightweight core only. Embedding/voice extras are optional:

```bash
uv sync --extra ml
```

The process writes `~/.local/share/blox/runtime/sidecar.json` containing the port and launch token.

### 2. Frontend (browser dev)

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:1420. The Vite dev server reads `runtime/sidecar.json` and hands the port and token to the browser UI, so protected routes work without manual setup.

### 3. Full desktop (Tauri)

```bash
# from repo root, after frontend deps and `uv sync` are ready
make tauri-dev
```

Or run the local CLI directly:

```bash
cd src-tauri
../frontend/node_modules/.bin/tauri dev
```

The Rust shell starts the Python sidecar from `sidecar/.venv`, waits for the runtime file, and exposes the port and token to the webview through the `get_runtime` command. `make check` runs the sidecar import check, frontend build, and Rust check.

`tauri build` creates a standalone sidecar runtime with PyInstaller before producing the `deb` and AppImage. The resulting installers include the Python runtime and sidecar dependencies; users do not need Python, `uv`, Node.js, or Rust installed. Developers still need `uv`, Node.js, and Rust to build the app. Build each package on its target OS and architecture. On Linux, build on the oldest distribution release you intend to support because system library compatibility can limit packages built on newer releases. The AppImage also requires WebKitGTK 4.1 and GTK 3 on the host; the `.deb` declares those runtime dependencies for the package manager.

If desktop startup fails, Blox shows the sidecar launch error. The detailed sidecar log is stored at `~/.local/share/blox/runtime/sidecar.log`.

## Environment variables

| Variable | Purpose |
|----------|---------|
| `OLLAMA_BASE_URL` | Default `http://127.0.0.1:11434` |
| `OLLAMA_MODEL` | Preferred generation model; falls back to the first installed Ollama model if missing |
| `GROQ_API_KEY` | Free-tier Groq |
| `OPENROUTER_API_KEY` | Free-tier OpenRouter |
| `GEMINI_API_KEY` | Google AI Studio key |
| `JEV_API_KEY` | Optional decision API (not required) |

Keys never leave the sidecar process and are never sent to the frontend.

## Data layout

```
~/.local/share/blox/
├── blox.db              # plain local SQLite (encryption is not implemented yet)
├── runtime/sidecar.json # ephemeral port + token
├── resumes/             # uploaded originals
└── audio/               # future voice cache
```

## Provider fallback rules

1. Try Ollama first (if reachable and at least one model is installed).
2. Use `OLLAMA_MODEL` when present; otherwise fall back to the first installed model.
3. On failure / timeout / 429 / 5xx → next provider in order.
4. Usage is recorded in the local `api_usage` table.

## Voice (planned)

Silero VAD → faster-whisper (int8) → decision SLM → main LLM → Kokoro ONNX TTS with barge-in. The current MVP degrades cleanly to text-only when models or microphone are unavailable.

## License

MIT — see `LICENSE`.

## Privacy

- No accounts, no cloud storage of resumes or transcripts.
- No analytics or update pings.
- LLM prompts are sent only to the providers you configure; disable cloud keys for fully offline (Ollama-only) operation.
