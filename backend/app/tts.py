"""Sarvam AI Bulbul V4 Flash (`bulbul:v4-flash`) Kannada TTS integration.

Provides a deterministic minimal silent WAV fallback when `MOCK_AI=true` or
`SARVAM_API_KEY` is unset, and degrades cleanly without crashing `/api/scan` if
the live TTS service fails.
"""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
import io
import logging
from typing import Optional
import wave

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

SARVAM_TTS_ENDPOINT = "https://api.sarvam.ai/text-to-speech"
SARVAM_MAX_INPUT_CHARS = 1500
MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB ceiling matching `kannada-audio` bucket


@dataclass(frozen=True)
class TtsResult:
    """Generated audio bytes with format metadata."""

    audio_bytes: Optional[bytes]
    content_type: str = "audio/wav"
    extension: str = "wav"
    is_mock: bool = False


def build_minimal_silent_wav(duration_ms: int = 250, sample_rate: int = 16000) -> bytes:
    """Generate a valid minimal mono 16-bit PCM silent WAV payload."""
    frame_count = max(1, int(sample_rate * (duration_ms / 1000.0)))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(b"\x00\x00" * frame_count)
    return buffer.getvalue()


def _truncate_text(text: str, max_chars: int = SARVAM_MAX_INPUT_CHARS) -> str:
    cleaned = text.strip()
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 1].rstrip() + "…"


def _sanitize_error_body(text: str, api_key: Optional[str], max_chars: int = 400) -> str:
    """Strip any accidental key echo and collapse whitespace before logging."""
    cleaned = " ".join((text or "").split())
    if api_key and api_key in cleaned:
        cleaned = cleaned.replace(api_key, "<REDACTED>")
    if len(cleaned) > max_chars:
        return cleaned[: max_chars - 1].rstrip() + "…"
    return cleaned


def synthesize_kannada(
    text: str,
    settings: Settings,
    http_client: Optional[httpx.Client] = None,
) -> TtsResult:
    """Synthesize Kannada speech using Sarvam AI Bulbul V4 Flash.

    Returns deterministic silent WAV bytes in mock/unconfigured mode so local
    development and automated tests never burn paid credits or fail offline.
    """
    cleaned = _truncate_text(text)
    if not cleaned:
        return TtsResult(audio_bytes=None, content_type="audio/wav", extension="wav", is_mock=False)

    if settings.should_mock_tts:
        if not settings.mock_ai and not settings.sarvam_api_key:
            logger.warning("SARVAM_API_KEY unset; using deterministic offline WAV fallback")
        return TtsResult(
            audio_bytes=build_minimal_silent_wav(),
            content_type="audio/wav",
            extension="wav",
            is_mock=True,
        )

    payload = {
        "inputs": [cleaned],
        "target_language_code": "kn-IN",
        "speaker": settings.sarvam_tts_speaker,
        "model": settings.sarvam_tts_model,
    }
    headers = {
        "api-subscription-key": settings.sarvam_api_key or "",
        "Content-Type": "application/json",
    }

    try:
        if http_client is not None:
            response = http_client.post(SARVAM_TTS_ENDPOINT, json=payload, headers=headers)
        else:
            with httpx.Client(timeout=15.0) as client:
                response = client.post(SARVAM_TTS_ENDPOINT, json=payload, headers=headers)
        response.raise_for_status()
        body = response.json()
        audios = body.get("audios") if isinstance(body, dict) else None
        if not isinstance(audios, list) or not audios or not isinstance(audios[0], str):
            logger.warning("Sarvam TTS response missing audio payload")
            return TtsResult(audio_bytes=None, is_mock=False)
        audio_b64 = "".join(audios[0].split())
        audio_bytes = base64.b64decode(audio_b64, validate=True)
        if not audio_bytes or len(audio_bytes) > MAX_AUDIO_BYTES:
            logger.warning("Sarvam TTS audio payload empty or exceeds size limit")
            return TtsResult(audio_bytes=None, is_mock=False)
        return TtsResult(
            audio_bytes=audio_bytes,
            content_type="audio/wav",
            extension="wav",
            is_mock=False,
        )
    except httpx.HTTPStatusError as exc:
        status_code = exc.response.status_code if exc.response is not None else None
        raw_body = exc.response.text if exc.response is not None else ""
        safe_body = _sanitize_error_body(raw_body, settings.sarvam_api_key)
        logger.warning(
            "Sarvam TTS request failed: category=%s status=%s body=%s",
            type(exc).__name__,
            status_code,
            safe_body,
        )
        return TtsResult(audio_bytes=None, is_mock=False)
    except (httpx.HTTPError, ValueError, KeyError, binascii.Error) as exc:
        logger.warning(
            "Sarvam TTS request failed: category=%s",
            type(exc).__name__,
        )
        return TtsResult(audio_bytes=None, is_mock=False)
