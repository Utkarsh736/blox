"""Application configuration — all local, no telemetry."""
from pathlib import Path
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict
import secrets
import os

APP_NAME = "blox"
DATA_DIR = Path.home() / ".local" / "share" / APP_NAME
RUNTIME_DIR = DATA_DIR / "runtime"
RESUMES_DIR = DATA_DIR / "resumes"
AUDIO_DIR = DATA_DIR / "audio"
MODELS_DIR = DATA_DIR / "models"
DB_PATH = DATA_DIR / "blox.db"

# Ensure directories exist with restrictive permissions
for d in (DATA_DIR, RUNTIME_DIR, RESUMES_DIR, AUDIO_DIR, MODELS_DIR):
    d.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except Exception:
        pass


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Launch token is generated per process start and written to runtime file
    launch_token: str = ""

    # LLM providers — keys stay in env / keyring, never sent to frontend
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:7b"  # fallback friendly name; user can change
    ollama_decision_model: str = "qwen2.5:1.5b"

    groq_api_key: str | None = None
    openrouter_api_key: str | None = None
    gemini_api_key: str | None = None
    huggingface_api_key: str | None = None
    jev_api_key: str | None = None

    # Timeouts (seconds)
    ollama_timeout: float = 45.0
    cloud_timeout: float = 30.0

    # Default generation params
    temperature: float = 0.3
    max_tokens: int = 2048

    host: str = "127.0.0.1"
    # Port is chosen dynamically by the launcher; this is only a fallback
    port: int = 0


@lru_cache
def get_settings() -> Settings:
    return Settings()


def generate_launch_token() -> str:
    return secrets.token_urlsafe(32)


def write_runtime_info(port: int, token: str) -> Path:
    """Write port + token so the Tauri frontend can discover the sidecar."""
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    info_path = RUNTIME_DIR / "sidecar.json"
    import json
    data = {"port": port, "token": token, "pid": os.getpid()}
    info_path.write_text(json.dumps(data), encoding="utf-8")
    try:
        os.chmod(info_path, 0o600)
    except Exception:
        pass
    return info_path


def clear_runtime_info() -> None:
    info_path = RUNTIME_DIR / "sidecar.json"
    if info_path.exists():
        try:
            info_path.unlink()
        except Exception:
            pass
