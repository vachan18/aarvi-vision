"""Tests for the AARVI brand identity: assets, config, templates, manifest and palette."""
import json
import re
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_DIR = REPO_ROOT / "app"
STATIC_DIR = APP_DIR / "static"
IMG_DIR = STATIC_DIR / "img"
ICONS_DIR = STATIC_DIR / "icons"
DOCS_BRANDING = REPO_ROOT / "docs" / "branding"


def _luminance(hex_code: str) -> float:
    rgb = [int(hex_code.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _theme_blocks() -> tuple[str, str]:
    css = (STATIC_DIR / "css" / "mixpanel-modern.css").read_text(encoding="utf-8")
    dark_start = css.index('[data-theme="dark"] {')
    return css[:dark_start], css[dark_start:css.index("}\n", dark_start)]


def _token(block: str, name: str) -> str:
    match = re.search(r"--" + re.escape(name) + r":\s*(#[0-9a-fA-F]{6});", block)
    assert match, f"token --{name} not found"
    return match.group(1)


def test_aarvi_brand_assets_exist_and_valid():
    """AARVI logo sources, rendered PNGs, icons and brand guidelines are present and sized."""
    for name in ("aarvi-mark.svg", "aarvi-icon.svg", "aarvi-logo.svg", "aarvi-social.svg"):
        svg = (IMG_DIR / name).read_text(encoding="utf-8")
        assert "<title" in svg and "AARVI" in svg, f"{name} needs an accessible <title>"
    assert (ICONS_DIR / "favicon.svg").exists()
    assert (DOCS_BRANDING / "AARVI_Brand_Guidelines.md").exists()
    # The previous identity is archived, not deleted.
    assert (DOCS_BRANDING / "legacy" / "IRIS_Brand_Guidelines.md").exists()

    with Image.open(IMG_DIR / "aarvi-logo.png") as img:
        assert img.size == (1200, 360)
    with Image.open(IMG_DIR / "aarvi-mark.png") as img:
        assert img.size == (512, 512)
    with Image.open(IMG_DIR / "aarvi-social.png") as img:
        assert img.size == (1200, 630)
    with Image.open(ICONS_DIR / "icon-512.png") as img:
        assert img.size == (512, 512)
    with Image.open(ICONS_DIR / "icon-192.png") as img:
        assert img.size == (192, 192)


def test_aarvi_config_and_health_endpoint(client):
    """Config and /api/health expose the AARVI identity; the legacy `app` value is unchanged."""
    from app.config import Config

    assert Config.PRODUCT_NAME == "AARVI"
    assert Config.BRAND_DESCRIPTOR == "AI-Powered Assistive Vision Technology"
    assert Config.BRAND_TAGLINE == "Your vision companion"

    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["product"] == "AARVI"
    assert data["brand_descriptor"] == "AI-Powered Assistive Vision Technology"
    assert data["tagline"] == "Your vision companion"
    # Backwards compatibility: API clients may match on this value.
    assert data["app"] == "AI Person Recognition"


def test_aarvi_branding_in_base_template_and_dashboard(client):
    """Header, metadata, social cards and dashboard present AARVI and no IRIS branding."""
    html = client.get("/classic").get_data(as_text=True)

    assert "<title>AARVI Dashboard | Your vision companion</title>" in html
    assert 'class="brand-lockup__name brand__name">AARVI</span>' in html
    assert '<meta property="og:site_name" content="AARVI">' in html
    assert "img/aarvi-social.png" in html
    assert '<span class="brand-product-title">AARVI</span>' in html
    assert "IRIS" not in html
    assert "INTELLIGENT VISION" not in html


def test_aarvi_header_mark_is_static_and_decorative(client):
    """The sidebar brand mark is hidden from assistive tech and has no looping animation hooks."""
    html = client.get("/classic").get_data(as_text=True)
    start = html.index('class="brand-lockup"')
    lockup = html[start:html.index("</a>", start)]
    # The visible text is the accessible name (WCAG 2.5.3 Label in Name); no aria-label overrides it.
    assert "aria-label" not in lockup.split(">", 1)[0]
    assert "AARVI" in lockup and "Your vision companion" in lockup
    assert re.search(r'<svg class="brand-lockup__mark"[^>]*aria-hidden="true"[^>]*focusable="false"', lockup)
    assert "<animate" not in lockup
    assert "iris-" not in lockup
    assert "iris-animation" not in html


def test_aarvi_pwa_strings_use_product_name(client):
    """Install banner and offline page use the product name, not the legacy app name."""
    assert "Install AARVI for offline, full-screen access." in client.get("/classic").get_data(as_text=True)
    offline = client.get("/offline").get_data(as_text=True)
    assert "Offline &bull; AARVI" in offline


def test_aarvi_web_manifest():
    """manifest.json carries the AARVI identity and the AARVI canvas colour."""
    manifest = json.loads((STATIC_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["name"] == "AARVI — Your vision companion"
    assert manifest["short_name"] == "AARVI"
    assert manifest["theme_color"] == "#F6F8FA"
    assert manifest["background_color"] == "#F6F8FA"


def test_aarvi_palette_tokens():
    """Light and dark themes use the navy/teal palette; the logo uses its own blue-to-violet colours."""
    light, dark = _theme_blocks()
    assert _token(light, "text-primary") == "#0b1f33"
    assert _token(light, "accent") == "#0f766e"
    assert _token(light, "bg-canvas") == "#f6f8fa"
    assert _token(dark, "accent") == "#5fd4c7"

    favicon = (ICONS_DIR / "favicon.svg").read_text(encoding="utf-8")
    assert "#38AEFF" in favicon and "#A55CF2" in favicon


def test_aarvi_mark_is_one_drawing_everywhere():
    """Header marks (classic and React), favicon and intro draw the same A and bars as aarvi-mark.svg."""
    source = (IMG_DIR / "aarvi-mark.svg").read_text(encoding="utf-8")
    paths = re.findall(r'<path d="([^"]+)"', source)
    bars = re.findall(r'<rect x="[^"]+" y="[^"]+" width="[^"]+" height="[^"]+" rx="[^"]+"', source)
    assert len(paths) == 2 and len(bars) == 5
    macro = (APP_DIR / "templates" / "components" / "ui.html").read_text(encoding="utf-8")
    react = (REPO_ROOT / "frontend" / "src" / "components" / "layout" / "BrandMark.tsx").read_text(encoding="utf-8")
    favicon = (ICONS_DIR / "favicon.svg").read_text(encoding="utf-8")
    intro = (STATIC_DIR / "js" / "aarvi_intro.js").read_text(encoding="utf-8")
    for copy in (macro, react, favicon, intro):
        for d in paths:
            assert f'd="{d}"' in copy
        for bar in bars:
            assert bar in copy


def test_aarvi_palette_meets_wcag_aa():
    """Text, accent buttons and focus rings meet WCAG 2.2 AA in both themes."""
    light, dark = _theme_blocks()
    for block in (light, dark):
        surface = _token(block, "bg-surface")
        canvas = _token(block, "bg-canvas")
        for text in ("text-primary", "text-secondary", "text-muted", "ds-accent"):
            assert _contrast(_token(block, text), surface) >= 4.5, text
            assert _contrast(_token(block, text), canvas) >= 4.5, text
        # Primary buttons put --ds-text-inverse on --ds-accent / --ds-accent-hover.
        for fill in ("ds-accent", "ds-accent-hover", "ds-accent-active"):
            assert _contrast(_token(block, "ds-text-inverse"), _token(block, fill)) >= 4.5, fill
        # Focus indicators are non-text UI: 3:1.
        assert _contrast(_token(block, "focus"), surface) >= 3


def test_aarvi_design_system_showcase(client):
    """The design-system page documents the AARVI identity and palette."""
    resp = client.get("/design-system")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "AARVI Design System" in html
    assert "AARVI Brand Identity" in html
    assert "img/aarvi-logo.svg" in html
    assert "Deep Navy:</strong> #080F1C" in html
    assert "Electric Cyan:</strong> #48DDEB" in html
    assert "Teal:</strong> #45D6BC" in html
    assert "Soft Violet" not in html


# Claims that are false when AARVI is hosted on a server, or that expose internal milestones (#134).
_OVERCLAIMS = (
    "100% local",
    "100% on-device",
    "Zero cloud",
    "No data is ever sent",
    "Offline Vision",
    "future phases",
    "on this computer only",
    "Phase 7",
)


def test_user_facing_copy_makes_no_overclaims(client):
    """Pages and the onboarding tour describe privacy accurately for both local and hosted setups."""
    pages = ("/classic", "/register", "/manage", "/history", "/analytics", "/offline", "/design-system")
    sources = {path: client.get(path).get_data(as_text=True) for path in pages}
    sources["onboarding.js"] = (STATIC_DIR / "js" / "onboarding.js").read_text(encoding="utf-8")
    for name, text in sources.items():
        for phrase in _OVERCLAIMS:
            assert phrase.lower() not in text.lower(), f"{name} still says {phrase!r}"
    assert "never sent to a third-party service" in sources["/classic"]
    assert "never sent to a third-party service" in sources["/register"]
