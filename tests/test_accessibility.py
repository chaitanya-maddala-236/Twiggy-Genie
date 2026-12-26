from __future__ import annotations

import re
from html import unescape
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _value(markup: str, key: str) -> str | None:
    match = re.search(rf"\b{re.escape(key)}\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))", markup, re.I)
    if not match:
        return None
    return unescape(next((part for part in match.groups() if part is not None), ""))


def _plain_text(markup: str) -> str:
    return unescape(re.sub(r"<[^>]+>", " ", markup)).strip()


def _relative_luminance(color: str) -> float:
    rgb = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in rgb]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def test_primary_landmarks_skip_link_and_live_regions_are_present():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert re.search(r'<html\b[^>]*\blang="en"', html)
    assert re.search(r'<a\b[^>]*class="skip-link"[^>]*href="#main-content"', html)
    assert re.search(r'<nav\b[^>]*aria-label="Main navigation"', html)
    assert re.search(r'<main\b[^>]*id="main-content"[^>]*tabindex="-1"', html)
    assert re.search(r'id="message-list"[^>]*role="log"', html)
    assert re.search(r'id="message-list"[^>]*aria-live="polite"', html)
    assert re.search(r'id="cart-items"[^>]*aria-live="polite"', html)


def test_static_interactive_controls_have_accessible_names():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    label_targets = set(re.findall(r'<label\b[^>]*\bfor="([^"]+)"', html, re.I))
    wrapped_controls = set()
    for label in re.findall(r"<label\b[^>]*>(.*?)</label>", html, re.I | re.S):
        wrapped_controls.update(re.findall(r'\b(?:id|name)="([^"]+)"', label, re.I))

    unlabeled_controls = []
    for tag, raw in re.findall(r"<(input|textarea|select)\b([^>]*)>", html, re.I):
        control_id = _value(raw, "id")
        has_name = bool(_value(raw, "aria-label") or _value(raw, "aria-labelledby"))
        control_name = _value(raw, "name")
        if control_id and control_id in label_targets | wrapped_controls:
            has_name = True
        if control_name and control_name in wrapped_controls:
            has_name = True
        if not has_name:
            unlabeled_controls.append(f"<{tag} {_value(raw, 'id') or _value(raw, 'name') or 'unnamed'}>")
    assert not unlabeled_controls, f"Unlabeled form controls: {unlabeled_controls}"

    unlabeled_buttons = []
    for raw, content in re.findall(r"<button\b([^>]*)>(.*?)</button>", html, re.I | re.S):
        if not (_value(raw, "aria-label") or _value(raw, "title") or _plain_text(content)):
            unlabeled_buttons.append(raw)
    assert not unlabeled_buttons, f"Unlabeled buttons: {unlabeled_buttons}"


def test_speech_controls_have_language_voice_and_message_actions():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    manager = (ROOT / "web" / "speech-manager.js").read_text(encoding="utf-8")
    assert '<option value="hi">हिंदी</option>' in html
    assert 'id="speech-voice-select" aria-label="Select spoken voice"' in html
    assert 'aria-label="Pause or resume spoken reply"' in html
    assert 'aria-label="Stop spoken reply"' in html
    assert 'aria-label", "Listen to this Genie message"' in js
    composer = html.split('<form class="composer" id="chat-form">', 1)[1].split("</form>", 1)[0]
    settings = html.split('<section class="voice-preferences"', 1)[1].split("</section>", 1)[0]
    assert 'id="voice-output"' not in composer
    assert 'id="speech-voice-select"' not in composer
    assert 'id="voice-output"' in settings
    assert 'id="speech-voice-select"' in settings
    assert "controls.append(listen);" in js
    assert "new BrowserTTSProvider()" in manager
    assert "new BrowserSTTProvider()" in manager
    assert "this.generation += 1" in manager
    assert "this.spokenIds.has(fingerprint)" in manager


def test_dialogs_and_account_tabs_have_complete_aria_relationships():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    ids = set(re.findall(r'\bid="([^"]+)"', html, re.I))
    dialogs = re.findall(r'<section\b(?=[^>]*\brole="dialog")([^>]*)>', html, re.I)
    assert dialogs
    for attrs in dialogs:
        assert _value(attrs, "aria-modal") == "true"
        assert _value(attrs, "aria-labelledby") in ids

    tabs = re.findall(r'<button\b(?=[^>]*\brole="tab")([^>]*)>', html, re.I)
    assert len(tabs) == 2
    for attrs in tabs:
        assert _value(attrs, "aria-controls") == "auth-form"
        assert _value(attrs, "aria-selected") in {"true", "false"}


def test_small_text_is_not_smaller_than_ten_css_pixels():
    css = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")
    small_sizes = re.findall(r"\bfont(?:-size)?:\s*(?:\d+\s+)?([0-9]+(?:\.[0-9]+)?)px", css)
    assert all(float(size) >= 10 for size in small_sizes), f"Found text below 10px: {small_sizes}"


def test_tablet_layout_scales_illustration_and_hides_overlapping_composer_hint():
    css = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")
    tablet_rule = css.rsplit("@media (max-width: 860px)", 1)[1].split("@media", 1)[0]
    assert ".hero-art img { width: 100%; height: 100%; }" in tablet_rule
    assert ".hero-art-caption, .composer-hints { display: none; }" in tablet_rule


def test_explicit_text_palette_meets_aa_contrast_on_primary_surface():
    css = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")
    colors = set(re.findall(r"(?<![\w-])color:\s*(#[0-9a-fA-F]{6})", css))
    colors.update(re.findall(r"--(?:text|muted|cyan|pink|violet|amber|green|red):\s*(#[0-9a-fA-F]{6})", css))
    background = _relative_luminance("#101624")
    failing = []
    for color in colors:
        foreground = _relative_luminance(color)
        contrast = (max(foreground, background) + 0.05) / (min(foreground, background) + 0.05)
        if contrast < 4.5:
            failing.append((color, round(contrast, 2)))
    assert not failing, f"Text colors below WCAG AA contrast on the primary surface: {failing}"
