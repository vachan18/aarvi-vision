"""WCAG 2.2 AA contrast for the AARVI design tokens that the pages actually load (aarvi.css).

The older palette tests read tokens.css, which no template links any more (#139).
"""

import re
from pathlib import Path

import pytest

CSS = (Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "aarvi.css").read_text(encoding="utf-8")

SURFACES = ("c-canvas", "c-surface", "c-raised")
TEXT = ("c-text", "c-text-2", "c-text-3")
SEMANTIC = ("c-accent", "c-success", "c-warning", "c-danger", "c-info")


def _block(selector: str) -> str:
    start = CSS.index(selector + " {")
    depth = 0
    for i in range(CSS.index("{", start), len(CSS)):
        depth += CSS[i] == "{"
        depth -= CSS[i] == "}"
        if depth == 0:
            return CSS[start:i]
    raise AssertionError(f"unterminated block {selector}")


def _tokens(selector: str) -> dict:
    return {k: v.lower() for k, v in re.findall(r"--(c-[\w-]+)\s*:\s*(#[0-9a-fA-F]{6})\b", _block(selector))}


def _luminance(hex_colour: str) -> float:
    channels = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


THEMES = {
    "dark": _tokens('[data-theme="dark"]'),
    "light": {**_tokens('[data-theme="dark"]'), **_tokens('[data-theme="light"]')},
}


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_text_and_semantic_colours_meet_aa_on_every_surface(theme):
    tokens = THEMES[theme]
    for fg in TEXT + SEMANTIC:
        for bg in SURFACES:
            ratio = _contrast(tokens[fg], tokens[bg])
            assert ratio >= 4.5, f"{theme}: --{fg} on --{bg} is {ratio:.2f}:1"


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_primary_button_text_meets_aa_on_accent(theme):
    # .btn--primary puts --c-text-inverse on --c-accent (and --c-accent-hover on hover).
    assert ".btn--primary { background: var(--c-accent); color: var(--c-text-inverse); }" in CSS
    tokens = THEMES[theme]
    for fill in ("c-accent", "c-accent-hover"):
        ratio = _contrast(tokens["c-text-inverse"], tokens[fill])
        assert ratio >= 4.5, f"{theme}: --c-text-inverse on --{fill} is {ratio:.2f}:1"


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_accent_used_as_text_meets_aa(theme):
    tokens = THEMES[theme]
    for bg in SURFACES:
        ratio = _contrast(tokens["c-accent-text"], tokens[bg])
        assert ratio >= 4.5, f"{theme}: --c-accent-text on --{bg} is {ratio:.2f}:1"


@pytest.mark.parametrize("selector", [
    "@media (prefers-reduced-motion: reduce)",
    'html[data-motion="reduce"] *::after',
])
def test_reduced_motion_disables_transitions_instead_of_shortening_them(selector):
    # Forcing transition-duration on `*` gave every element an implicit `transition: all`,
    # which left the mobile drawer's links at an inherited `visibility: hidden`, so focus
    # could not move into the drawer for reduced-motion users (#139).
    block = _block(selector)
    assert "transition-property: none !important" in block
    assert "transition-duration" not in block


def test_dark_theme_is_the_documented_palette():
    dark = THEMES["dark"]
    assert dark["c-canvas"] == "#080f1c"
    assert dark["c-raised"] == "#132235"
    assert dark["c-accent"] == "#48ddeb"
    assert dark["c-text"] == "#f4f8fc"


# ---- Badges: tone text on its own soft tint ([O1] #140) ---------------------------------------
# A badge draws --c-<tone> text on --c-<tone>-soft (a translucent tint) over the page or card.
# The React app's axe audit found the light-theme success badge at 4.26:1, so check every tone.

def _all_tokens(*selectors: str) -> dict:
    merged: dict = {}
    for selector in selectors:
        block = re.sub(r"/\*.*?\*/", "", _block(selector), flags=re.S)  # ignore comments
        merged.update(dict(re.findall(r"--(c-[\w-]+)\s*:\s*([^;]+);", block)))
    return {k: v.strip() for k, v in merged.items()}


def _resolve(tokens: dict, value: str) -> str:
    while value.startswith("var(--"):
        value = tokens[value[6:-1]]
    return value


def _rgba(value: str):
    if value.startswith("#"):
        return [int(value[i:i + 2], 16) for i in (1, 3, 5)], 1.0
    parts = [float(p) for p in re.search(r"rgba?\(([^)]+)\)", value).group(1).split(",")]
    return parts[:3], parts[3] if len(parts) > 3 else 1.0


def _hex(rgb) -> str:
    return "#" + "".join(f"{round(c):02x}" for c in rgb)


THEME_VARIANTS = {
    "dark": ('[data-theme="dark"]',),
    "light": ('[data-theme="dark"]', '[data-theme="light"]'),
    "dark high contrast": ('[data-theme="dark"]', '[data-contrast="high"]',
                           ':root[data-contrast="high"]:not([data-theme="light"])'),
    "light high contrast": ('[data-theme="dark"]', '[data-theme="light"]', '[data-contrast="high"]',
                            '[data-theme="light"][data-contrast="high"]'),
}
TONES = {"success": "c-success", "teal": "c-teal", "warning": "c-warning", "danger": "c-danger",
         "info": "c-info", "accent": "c-accent-text"}


@pytest.mark.parametrize("variant", sorted(THEME_VARIANTS))
def test_badge_text_meets_aa_on_its_soft_tint(variant):
    tokens = _all_tokens(*THEME_VARIANTS[variant])
    failures = []
    for tone, text_token in TONES.items():
        text = _resolve(tokens, tokens[text_token])
        tint, alpha = _rgba(_resolve(tokens, tokens[f"c-{tone}-soft"]))
        for bg_token in SURFACES:
            bg, _ = _rgba(_resolve(tokens, tokens[bg_token]))
            composite = _hex([t * alpha + b * (1 - alpha) for t, b in zip(tint, bg)])
            ratio = _contrast(text.lower(), composite)
            if ratio < 4.5:
                failures.append(f"{tone} {text} on {tone}-soft over --{bg_token}: {ratio:.2f}:1")
    assert not failures, f"{variant}:\n" + "\n".join(failures)
