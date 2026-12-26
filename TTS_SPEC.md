# Speech Manager specification

## Status

Implemented with an authenticated server-side ElevenLabs TTS provider and browser-native speech recognition and fallback.

web/speech-manager.js provides ElevenLabs audio playback and browser TTS/STT adapters. The API key remains in the server environment. Assistant text is sent to the authenticated speech endpoint only when voice output is enabled or the user selects Listen. A voice transcript is sent to chat only when the user submits it through the existing composer.

## Capabilities

- ElevenLabs TTS with a warm multilingual female voice and English, Hindi, and Hinglish support
- Browser TTS fallback and user-selectable installed voices
- A voice preview control so users can hear the selected voice before relying on it
- Speech cleanup for markdown, links, emoji, currency, number ranges and repeated hyphen/dash punctuation
- Warm, expressive ElevenLabs voice settings with an Indian female browser fallback where available
- Browser STT through SpeechRecognition or webkitSpeechRecognition
- English en-IN, Hindi hi-IN, and Hinglish recognition/output language choices
- Message-level Listen action and Settings-level Pause/Resume/Stop controls
- Stale audio cancellation on a new chat request, duplicate automatic speech suppression, and speech queue interruption for manual replay
- Backend-confirmed order-status updates are eligible for spoken announcements
- Voice does not call place_order or bypass the separate preview and explicit confirmation checks
- If ElevenLabs is unavailable, device TTS is used as fallback. If browser STT is unavailable, typed chat remains available and the capability note explains the limitation

## Browser and language boundary

ElevenLabs defaults to the account-accessible Matilda pre-made voice through `ELEVENLABS_VOICE_ID` and the `eleven_multilingual_v2` model. The key is never exposed in static assets or returned to the client. The API call has a bounded timeout and per-user rate limit. The endpoint rejects oversized input and returns a clear configuration or upstream error rather than reporting fake success. This account's free API plan can use its pre-made voices but not Indian voices from the Voice Library. Text cleanup removes formatting symbols and converts dash-separated ranges and prices into spoken words. Device voice identity and dictation accuracy still vary by browser, OS, installed voices, and microphone permission.

The Groq agent is instructed to answer in Hindi or Hinglish when selected. The deterministic local chat path still uses English-first response templates, so its Hindi speech recognition is more useful for common normalized food phrases than for full Hindi conversation. Do not describe local mode as full natural Hindi generation.

## Acceptance evidence

Static and mocked API tests verify the server-side key boundary, missing-key errors, provider timeouts, audio-only success responses, accessible controls, cancellation, deduplication, and punctuation cleanup. JavaScript syntax is checked in CI. Live audio quality, microphone behavior, and screen-reader checks remain device-specific.
