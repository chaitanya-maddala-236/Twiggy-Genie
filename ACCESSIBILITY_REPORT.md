# Accessibility report

## Current status

**Baseline automated and focused manual checks exist. Full deployed assistive-technology sign-off remains open.**

| Requirement | Status | Owner | Evidence | Remaining limitation |
| --- | --- | --- | --- | --- |
| Landmarks, labels, dialog and chat semantics | Implemented | Application | tests/test_accessibility.py, including speech controls | Static tests do not prove a screen reader experience |
| Keyboard ordering and existing dialog interaction | Focused manual check recorded | Application | ACCESSIBILITY_AUDIT.md | Must repeat after the current speech UI change on deployed build |
| 200% and 400% zoom | Not verified | Operator | None | Run with deployed browser and record viewports |
| Reduced motion and high contrast | CSS support implemented, manual verification pending | Application | prefers-reduced-motion styles and palette checks | No browser/OS high-contrast session evidence |
| Screen reader | Not verified | Operator | None | Test NVDA, VoiceOver, or TalkBack against the deployed app |
| Voice and dynamic status controls | Implemented baseline | Application | Named microphone, language, voice and playback controls; live order statuses are announced | Browser-native voice availability varies. Manual AT test is required |

## Test matrix for release sign-off

Record browser, OS, assistive technology version, build URL, date, pass/fail, and defect ID for each row.

| Scenario | Expected result | Current result |
| --- | --- | --- |
| Keyboard-only sign-in, search, preview, and confirm | Focus is visible and logical. Confirmation is required | Existing desktop dialog interactions checked. Full deployed ordering flow pending |
| NVDA with Firefox or Chrome | Labels, tool trace, cart and confirmed order status are announced | Pending |
| VoiceOver with Safari | Same ordering flow is understandable without visual cues | Pending |
| Browser zoom at 200% and 400% | Text and controls remain usable without unnecessary two-dimensional scrolling | Pending |
| Reduced motion | Nonessential illustration and delivery movement is suppressed | CSS preference exists. Manual check pending |
| High contrast | Focus, status, text, and controls remain distinguishable | Pending |
| Voice control | Microphone language, voice choice, pause/resume, stop, and fallback text have clear labels | Browser support and device voices vary. Manual check pending |

Existing automated palette checks only compare explicit text colors to the primary background. They do not establish complete WCAG conformance.
