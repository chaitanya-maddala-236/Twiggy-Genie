# Accessibility audit

This is a focused implementation and browser audit. It does not claim full WCAG conformance or replace testing with assistive technology.

## Automated checks

`tests/test_accessibility.py` checks the document language, skip link, named navigation and main landmarks, live status and conversation regions, form labels, dialog and tab semantics, minimum text size, and contrast for explicit foreground colors against the primary app surface.

## Manual browser checks

The current local build was checked in a desktop viewport (1280 × 720) and a narrow mobile viewport (390 × 844).

- No horizontal page overflow was observed at either viewport.
- Keyboard focus makes the skip link visible.
- The sign-in dialog moves focus to its email field. Escape closes it and returns focus to the sign-in control.
- Left and right arrow keys move between the sign-in and sign-up tabs and update selected-tab semantics.
- The mobile cart control updates its expanded state and can be opened and closed without horizontal overflow.

## Remaining validation

- Test with screen readers such as NVDA, VoiceOver, and TalkBack.
- Test browser zoom at 200% and 400%, reduced motion, high-contrast modes, and additional browsers.
- Verify contrast for dynamically rendered states and overlays beyond the explicit colors covered by the automated check.
- Repeat the audit against the deployed build after each substantial UI change.
