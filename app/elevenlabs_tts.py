"""Server-side ElevenLabs text-to-speech integration."""

from __future__ import annotations

import os
import re
from urllib.parse import quote

import httpx


DEFAULT_VOICE_ID = "XrExE9yKIg1WjnnlVkGX"  # Matilda, a pre-made multilingual female voice.
DEFAULT_MODEL_ID = "eleven_multilingual_v2"


class TTSConfigurationError(RuntimeError):
    def __init__(self, message: str):
        self.code = "TTS_NOT_CONFIGURED"
        self.status_code = 503
        super().__init__(message)


class TTSProviderError(RuntimeError):
    def __init__(self, code: str, message: str, status_code: int = 502):
        self.code = code
        self.status_code = status_code
        super().__init__(message)


def normalize_tts_text(value: str) -> str:
    """Remove common visual markup and punctuation that reads awkwardly aloud."""
    text = str(value or "")
    text = re.sub(r"```[\s\S]*?```", " ", text)
    text = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*(?:[-*+•]|\d+[.)])\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"[\*_~]", "", text)
    text = re.sub(r"₹\s*([\d,]+(?:\.\d+)?)\s*[-–—]\s*₹?\s*([\d,]+(?:\.\d+)?)", r"\1 to \2 rupees", text)
    text = re.sub(r"₹\s*([\d,]+(?:\.\d+)?)", r"\1 rupees", text)
    text = re.sub(r"(\d)[-–—](?=\d)", r"\1 to ", text)
    text = re.sub(r"--+", ", ", text)
    text = re.sub(r"[—–]", ", ", text)
    text = re.sub(r"\s+-\s+", ", ", text)
    text = re.sub(r"(?<=[\w])-(?=[\w])", " ", text)
    text = re.sub(r"[|:;]", ", ", text)
    text = re.sub(r"[\u200d\ufe0f]", "", text)
    text = re.sub(r"[\U00010000-\U0010ffff]", " ", text)
    text = re.sub(r"\s+([,.!?])", r"\1", text)
    text = re.sub(r"([,!?])\1+", r"\1", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


class ElevenLabsTTSProvider:
    """Calls the ElevenLabs TTS API without returning credentials to callers."""

    def __init__(self, api_key: str, voice_id: str, model_id: str = DEFAULT_MODEL_ID, timeout: float = 20.0):
        self._api_key = api_key
        self.voice_id = voice_id
        self.model_id = model_id
        self.timeout = timeout

    @classmethod
    def from_environment(cls) -> "ElevenLabsTTSProvider":
        api_key = os.getenv("ELEVENLABS_API_KEY", "").strip()
        if not api_key or api_key == "your_elevenlabs_api_key":
            raise TTSConfigurationError(
                "ElevenLabs speech is not configured. Set ELEVENLABS_API_KEY in the server environment."
            )
        voice_id = os.getenv("ELEVENLABS_VOICE_ID", DEFAULT_VOICE_ID).strip()
        model_id = os.getenv("ELEVENLABS_MODEL", DEFAULT_MODEL_ID).strip() or DEFAULT_MODEL_ID
        if not voice_id:
            raise TTSConfigurationError("Set ELEVENLABS_VOICE_ID to an available voice ID.")
        try:
            timeout = min(45.0, max(3.0, float(os.getenv("ELEVENLABS_TIMEOUT_SECONDS", "20"))))
        except ValueError:
            timeout = 20.0
        return cls(api_key=api_key, voice_id=voice_id, model_id=model_id, timeout=timeout)

    def synthesize(self, text: str) -> bytes:
        cleaned = normalize_tts_text(text)
        if not cleaned:
            raise TTSProviderError("TTS_EMPTY_TEXT", "There is no text to speak.", status_code=422)
        endpoint = f"https://api.elevenlabs.io/v1/text-to-speech/{quote(self.voice_id, safe='')}"
        try:
            with httpx.Client(timeout=httpx.Timeout(self.timeout, connect=min(8.0, self.timeout))) as client:
                response = client.post(
                    endpoint,
                    params={"output_format": "mp3_44100_128"},
                    headers={"xi-api-key": self._api_key, "Accept": "audio/mpeg"},
                    json={
                        "text": cleaned,
                        "model_id": self.model_id,
                        "voice_settings": {
                            "stability": 0.48,
                            "similarity_boost": 0.78,
                            "style": 0.22,
                            "use_speaker_boost": True,
                        },
                    },
                )
        except httpx.TimeoutException as error:
            raise TTSProviderError("TTS_TIMEOUT", "ElevenLabs took too long to create the voice reply.", 504) from error
        except httpx.HTTPError as error:
            raise TTSProviderError("TTS_UPSTREAM_UNAVAILABLE", "ElevenLabs could not be reached right now.", 502) from error

        if response.status_code == 401:
            raise TTSProviderError("TTS_AUTH_FAILED", "The ElevenLabs server key was rejected.", 502)
        if response.status_code == 403:
            raise TTSProviderError("TTS_PERMISSION_DENIED", "The ElevenLabs key or selected voice is not permitted.", 502)
        if response.status_code == 429:
            raise TTSProviderError("TTS_RATE_LIMITED", "ElevenLabs is temporarily rate-limiting voice generation.", 503)
        if not 200 <= response.status_code < 300:
            raise TTSProviderError("TTS_UPSTREAM_ERROR", "ElevenLabs could not create this voice reply.", 502)
        content_type = response.headers.get("content-type", "").lower()
        if not response.content or (content_type and "audio/" not in content_type):
            raise TTSProviderError("TTS_INVALID_RESPONSE", "ElevenLabs returned an invalid audio response.", 502)
        return response.content
