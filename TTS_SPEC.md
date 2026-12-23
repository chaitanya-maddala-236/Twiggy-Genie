# Speech Manager specification

## Status

Implemented as a browser-native speech module, with device-dependent availability and voice quality.

web/speech-manager.js provides reusable browser TTS and STT adapters. It keeps audio and transcript handling in the browser. A transcript is sent to the application only when the user submits it through the existing chat composer.

## Capabilities

- Browser TTS with an auto-ranked Indian voice and user-selectable installed voices
- Browser STT through SpeechRecognition or webkitSpeechRecognition
- English en-IN, Hindi hi-IN, and Hinglish recognition/output language choices
- Sentence-sized queued playback, message-level Listen/Pause/Resume/Stop, and composer-level stop controls
- Stale audio cancellation on a new chat request, duplicate automatic speech suppression, and speech queue interruption for manual replay
- Backend-confirmed order-status updates are eligible for spoken announcements
- Voice does not call place_order or bypass the separate preview and explicit confirmation checks
- If the browser lacks TTS or STT, typed chat remains available and the capability note explains the limitation

## Browser and language boundary

Speech uses browser-provided voices, not a server-rendered Indian female voice. The app prefers an Indian locale and names commonly associated with female voices when available, while showing a voice picker. Voice identity, language quality, and dictation accuracy vary by OS, browser, installed voices, and microphone permission.

The Groq agent is instructed to answer in Hindi or Hinglish when selected. The deterministic local chat path still uses English-first response templates, so its Hindi speech recognition is more useful for common normalized food phrases than for full Hindi conversation. Do not describe local mode as full natural Hindi generation.

## Acceptance evidence

Static automated tests verify language options, accessible control names, provider presence, cancellation, and deduplication. JavaScript syntax is checked in CI. Manual playback, microphone, browser voice selection, and screen-reader checks remain device-specific.
