# UI PRD addendum

## Objective

Make voice controls understandable, operable by keyboard, and independent from order safety.

## Requirements and status

| Requirement | Status | Owner | Evidence | Remaining limitation |
| --- | --- | --- | --- | --- |
| English, Hindi, and Hinglish speech language selection | Implemented | Application | language-select, SpeechManager, and Groq language instruction | Local deterministic answers remain English-first |
| Device voice selection | Implemented | Application | Spoken voice select populated from browser voice catalog | Device may have no Indian/feminine voice |
| Message playback controls | Implemented | Application | Named Listen, Pause/Resume and Stop controls added to assistant messages | Manual screen reader verification pending |
| Automatic response queue and deduplication | Implemented | Application | Speech Manager sentence queue and repeated-message fingerprint | Native browser playback behavior varies |
| Stale output cancellation | Implemented | Application | New chat request stops queued speech before sending | Needs manual interaction testing on target browsers |
| Order updates | Implemented baseline | Application | Existing SSE event stream uses backend-confirmed order status | Must be tested with real assistive technology |
| Reduced motion and high contrast | Existing support / audit pending | Application/operator | CSS reduced-motion rules and accessibility tests | Deployed manual verification remains |
