"""Tests for IRIS Animated Brand Logo: Natural Eyelid Blinking, Neural Pulse, and Responsiveness."""
from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = REPO_ROOT / "app" / "static"
IMG_DIR = STATIC_DIR / "img"
TEMPLATES_DIR = REPO_ROOT / "app" / "templates"
CSS_DIR = STATIC_DIR / "css"


def test_animated_svg_assets_exist():
    """Verify all animated and static SVG logo assets and components exist."""
    assert (IMG_DIR / "iris-animated-mark.svg").exists()
    assert (IMG_DIR / "iris-animated-logo.svg").exists()
    assert (IMG_DIR / "iris-static-mark.svg").exists()
    assert (TEMPLATES_DIR / "components" / "iris_logo.html").exists()


def test_animated_mark_svg_structure_and_masking():
    """Verify SVG uses anatomical mask/clip paths for eyelid movement instead of whole-logo scaling."""
    svg_content = (IMG_DIR / "iris-animated-mark.svg").read_text(encoding="utf-8")

    # SVG container and accessibility
    assert 'viewBox="0 0 200 200"' in svg_content
    assert 'class="iris-animated-mark"' in svg_content
    assert 'role="img"' in svg_content

    # Masking architecture
    assert '<mask id="iris-blink-mask"' in svg_content
    assert 'class="iris-eyelid iris-eyelid--upper"' in svg_content
    assert 'class="iris-eyelid iris-eyelid--lower"' in svg_content
    assert '<clipPath id="iris-palpebral-clip"' in svg_content

    # Eyeball contents
    assert 'class="iris-lens-core"' in svg_content
    assert 'class="iris-neural-network"' in svg_content
    assert 'class="iris-pupil"' in svg_content
    assert 'class="iris-eyelid-crease"' in svg_content

    # Four stable recognition brackets
    assert 'class="iris-brackets"' in svg_content
    assert 'stroke-linecap="round"' in svg_content


def test_animated_logo_timing_and_keyframes():
    """Verify natural blink timing (180ms blink, 6.5s idle interval) and reduced-motion handling."""
    svg_content = (IMG_DIR / "iris-animated-mark.svg").read_text(encoding="utf-8")

    # CSS Keyframes
    assert "@keyframes iris-blink-upper" in svg_content
    assert "@keyframes iris-blink-lower" in svg_content
    assert "@keyframes iris-crease-fade" in svg_content
    assert "@keyframes iris-neural-glow" in svg_content

    # Eyelid timing verification: 6.5s cycle, closure occurs between 94.5% and 98.8%
    assert "iris-blink-upper 6.5s" in svg_content
    assert "iris-blink-lower 6.5s" in svg_content
    assert "iris-neural-glow 4s" in svg_content

    # Hover glow without continuous blinking
    assert ".iris-animated-mark:hover .iris-lens-core" in svg_content
    assert "filter: drop-shadow" in svg_content

    # prefers-reduced-motion compliance
    assert "@media (prefers-reduced-motion: reduce)" in svg_content
    assert "animation: none !important" in svg_content


def test_full_animated_logo_wordmark_and_typography():
    """Verify full horizontal animated logo includes anchored wordmark and descriptor."""
    full_svg = (IMG_DIR / "iris-animated-logo.svg").read_text(encoding="utf-8")

    assert 'viewBox="0 0 540 160"' in full_svg
    assert "IRIS" in full_svg
    assert "INTELLIGENT VISION" in full_svg
    assert "iris-brand-wordmark" in full_svg
    assert "iris-brand-descriptor" in full_svg

    # Stable wordmark colors
    assert "#1F2023" in full_svg  # Primary ink
    assert "#6E6A7A" in full_svg  # Supporting text


def test_design_system_showcase_presents_animated_logo(client):
    """Verify Design System Showcase renders the live animated logo with interactive controls."""
    resp = client.get("/design-system")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Component inclusion
    assert "iris-animated-mark" in html
    assert "iris-animated-logo" in html
    assert "iris-mark--static" in html

    # Showcase section and interactive controls
    assert "Live Animated Neural Eye Logo" in html
    assert 'id="btn-toggle-logo-anim"' in html
    assert 'id="btn-trigger-blink"' in html

    # Responsive contexts
    assert "Website Header (36×36px)" in html
    assert "Mobile Drawer / Sidebar (28×28px)" in html
    assert "Splash / Loading Screen (64×64px)" in html
    assert "Static Mark (No Keyframes)" in html


def test_design_system_css_includes_sizing_and_responsive_rules():
    """design-system.css must declare sizing variants and keyframes for the animated logo."""
    css = (CSS_DIR / "design-system.css").read_text(encoding="utf-8")

    assert ".iris-brand-mark-container" in css
    assert ".iris-brand-mark--sm" in css
    assert ".iris-brand-mark--md" in css
    assert ".iris-brand-mark--lg" in css
    assert ".iris-brand-mark--xl" in css
    assert ".iris-brand-mark--hero" in css

    assert ".iris-brand-logo-container" in css
    assert ".iris-brand-logo--sm" in css
    assert ".iris-brand-logo--md" in css
    assert ".iris-brand-logo--lg" in css

    assert "@keyframes iris-blink-upper" in css
    assert "@keyframes iris-blink-lower" in css
    assert "@keyframes iris-neural-glow" in css
    assert ".iris-paused" in css

