from __future__ import annotations

import httpx

from app import elevenlabs_tts


def test_elevenlabs_tts_uses_server_key_and_returns_audio_only(client, user_factory, monkeypatch):
    key = "test-elevenlabs-server-secret"
    monkeypatch.setenv("ELEVENLABS_API_KEY", key)
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "voice-aishwarya")
    calls = {}

    class FakeResponse:
        status_code = 200
        headers = {"content-type": "audio/mpeg"}
        content = b"fake-mp3-audio"

    class FakeClient:
        def __init__(self, timeout):
            calls["timeout"] = timeout

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def post(self, url, *, params, headers, json):
            calls.update(url=url, params=params, headers=headers, json=json)
            return FakeResponse()

    monkeypatch.setattr(elevenlabs_tts.httpx, "Client", FakeClient)
    response = client.post(
        "/api/voice/speech",
        headers=user_factory(),
        json={"text": "Welcome — your order is on the way."},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("audio/mpeg")
    assert response.headers["cache-control"] == "no-store"
    assert response.content == b"fake-mp3-audio"
    assert calls["headers"]["xi-api-key"] == key
    assert calls["params"]["output_format"] == "mp3_44100_128"
    assert calls["json"]["model_id"] == "eleven_multilingual_v2"
    assert calls["json"]["text"] == "Welcome, your order is on the way."
    assert key not in response.text


def test_elevenlabs_missing_key_is_clear_and_never_calls_provider(client, user_factory, monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    response = client.post("/api/voice/speech", headers=user_factory(), json={"text": "Hello."})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "TTS_NOT_CONFIGURED"
    assert "ELEVENLABS_API_KEY" in response.json()["error"]["message"]


def test_elevenlabs_timeout_is_not_reported_as_success(client, user_factory, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-elevenlabs-server-secret")

    class TimeoutClient:
        def __init__(self, timeout):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def post(self, *_args, **_kwargs):
            raise httpx.ReadTimeout("upstream timed out")

    monkeypatch.setattr(elevenlabs_tts.httpx, "Client", TimeoutClient)
    response = client.post("/api/voice/speech", headers=user_factory(), json={"text": "Hello."})
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "TTS_TIMEOUT"


def test_tts_text_normalizer_removes_hyphens_and_markdown():
    assert elevenlabs_tts.normalize_tts_text("**Hello** step-by-step, 3–5 minutes — ₹250–₹300.") == (
        "Hello step by step, 3 to 5 minutes, 250 to 300 rupees."
    )


def test_api_key_name_is_not_in_browser_assets():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    browser_assets = "\n".join(path.read_text(encoding="utf-8") for path in (root / "web").glob("*.js"))
    assert "xi-api-key" not in browser_assets
    assert "ELEVENLABS_API_KEY" not in browser_assets
