"""Voice cascade (VAD → STT → LLM → TTS) — stub for MVP.

When microphone / model files are unavailable the app degrades to text mode.
Future: Silero VAD (ONNX) + faster-whisper int8 + Kokoro-82M ONNX.
"""

from typing import Optional, AsyncIterator


async def transcribe_audio(pcm16_bytes: bytes, sample_rate: int = 16000) -> str:
    """Placeholder STT. Returns empty string until faster-whisper is wired."""
    return ""


async def synthesize_speech(text: str) -> AsyncIterator[bytes]:
    """Placeholder TTS. Yields nothing until Kokoro/Piper is available."""
    if False:  # pragma: no cover
        yield b""
    return
