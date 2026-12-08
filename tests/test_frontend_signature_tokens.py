"""WCAG contrast for the React app's Signature design tokens (frontend/src/styles/tokens.css, #190).

Every text colour the components put on a surface is checked in Day, Night and both High-contrast
variants: 4.5:1 for text, 3:1 for the focus ring. The classic pages keep their own palette, checked by
test_aarvi_design_tokens.py, until O5 (#144).
"""

import re
from pathlib import Path

import pytest

TOKENS = (Path(__file__).resolve().parent.parent / "frontend" / "src" / "styles" / "tokens.css").read_text(
    encoding="utf-8"
)


def _block(selector: str) -> dict[str, str]:
    """Custom properties declared in the first rule whose selector list contains `selector`."""
    for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", TOKENS):
        selectors = [s.strip() for s in re.sub(r"/\*.*?\*/", "", match.group(1), flags=re.S).split(",")]
        if selector in selectors:
            return dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", match.group(2)))
    raise AssertionError(f"no rule for {selector}")


DAY = _block(':root')
NIGHT = {**DAY, **_block('[data-theme="dark"]')}
HC_SHARED = _block('[data-contrast="high"]')
THEMES = {
    "day": DAY,
    "night": NIGHT,
    "day high contrast": {**DAY, **HC_SHARED, **_block('[data-theme="light"][data-contrast="high"]')},
    "night high contrast": {**NIGHT, **HC_SHARED, **_block('[data-theme="dark"][data-contrast="high"]')},
}


def _resolve(theme: dict[str, str], name: str) -> str:
    value = theme[name].strip()
    seen = 0
    while value.startswith("var(") and seen < 5:
        value = theme[value[4:-1].strip()].strip()
        seen += 1
    assert re.fullmatch(r"#[0-9A-Fa-f]{6}", value), f"{name} must be an opaque hex colour, got {value}"
    return value


def _luminance(hex_colour: str) -> float:
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _ratio(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


SURFACES = ("--c-canvas", "--c-surface", "--c-raised", "--c-overlay", "--c-subtle", "--c-sunken")
TEXT_PAIRS = [
    *[(text, bg) for text in ("--c-text", "--c-text-2", "--c-text-3", "--c-accent-text") for bg in SURFACES],
    ("--c-text", "--c-active"),
    ("--c-accent-text", "--c-accent-soft"),
    ("--c-on-accent", "--c-accent"),
    ("--c-on-accent", "--c-accent-hover"),
    ("--c-text-inverse", "--c-danger"),
    ("--c-text-inverse", "--c-text"),
    ("--c-on-deep", "--c-deep"),
    ("--c-on-deep-2", "--c-deep"),
    *[(intent, f"{intent}-soft") for intent in ("--c-success", "--c-warning", "--c-danger", "--c-info", "--c-teal")],
    *[(intent, bg) for intent in ("--c-success", "--c-warning", "--c-danger") for bg in ("--c-surface", "--c-canvas")],
    *[
        ("--c-on-sig", f"--sig-{name}")
        for name in ("rose", "mint", "sky", "apricot", "lilac", "aqua", "lemon", "sand", "unsure")
    ],
]


@pytest.mark.parametrize("theme_name", THEMES)
@pytest.mark.parametrize(("text", "background"), TEXT_PAIRS)
def test_text_tokens_meet_wcag_aa(theme_name, text, background):
    theme = THEMES[theme_name]
    ratio = _ratio(_resolve(theme, text), _resolve(theme, background))
    assert ratio >= 4.5, f"{theme_name}: {text} on {background} is {ratio:.2f}:1"


@pytest.mark.parametrize("theme_name", THEMES)
@pytest.mark.parametrize("background", SURFACES)
def test_focus_ring_is_visible_on_every_surface(theme_name, background):
    """The ring is marigold with an ink halo: at least one of the two reaches 3:1 on every surface."""
    theme = THEMES[theme_name]
    bg = _resolve(theme, background)
    best = max(_ratio(_resolve(theme, "--c-focus"), bg), _ratio(_resolve(theme, "--c-focus-halo"), bg))
    assert best >= 3, f"{theme_name}: focus ring on {background} is {best:.2f}:1"


def test_no_text_size_below_14px():
    sizes = dict(re.findall(r"(--text-[\w]+):\s*([\d.]+)rem", TOKENS))
    assert sizes, "no --text-* sizes found"
    for name, rem in sizes.items():
        assert float(rem) * 16 >= 14, f"{name} is {float(rem) * 16:g}px"


def test_smallest_control_is_48px():
    controls = dict(re.findall(r"(--control-\w+):\s*(\d+)px", TOKENS))
    assert controls and min(int(v) for v in controls.values()) >= 48
