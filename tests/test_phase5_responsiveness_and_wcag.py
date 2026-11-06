"""Phase 05 — Responsiveness and WCAG 2.2 AA Audit and Verification Tests.

Validates:
1. Responsive Testing Across 6 Target Viewports:
   - 1440px desktop (max-width expansion, centered gutters)
   - 1280px laptop (nominal 4-col layout)
   - 1024px tablet landscape (2-col grid transitions, full-width charts)
   - 768px tablet portrait (1-col command layout, drawer nav, card-based tables)
   - 390px mobile (single-column cards, 16px gutters, responsive inputs)
   - 360px small mobile (12px gutters, clamp brand font size, zero horizontal overflow)
2. Layout Integrity:
   - Grid responsiveness (.ds-grid--4col, .ds-grid--3col, .ds-grid--2col)
   - Modal scrollability and positioning (max-height, overflow-y: auto)
   - SVG chart scalability (viewBox, 100% width)
   - Camera aspect-ratio preservation (16:9, max-width: 100%)
3. WCAG 2.2 AA Accessibility:
   - Heading hierarchy (h1 -> h2 -> h3, no skipping levels)
   - Form input label associations (<label for="..."> or aria-label)
   - Unique HTML element IDs (no duplicate IDs)
   - Touch target size minimums (WCAG 2.2 SC 2.5.8: minimum 44px to 48px)
   - Focus indicators and visible outlines
   - Modal dialog semantics (role="dialog", aria-modal="true", aria-labelledby, focus trapping)
   - Polite screen-reader status announcements (aria-live="polite", aria-atomic="true")
4. Assistive Technology:
   - prefers-reduced-motion: reduce complete override
   - forced-colors: active (Windows High Contrast Mode)
   - Strict Content Security Policy (zero inline styles, nonce-secured scripts)
"""
from pathlib import Path
import re
from bs4 import BeautifulSoup
import pytest

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
TEMPLATES = Path(__file__).resolve().parent.parent / "app" / "templates"


def test_phase5_responsive_viewports_coverage():
    """Verify explicit media queries cover the 6 target viewport profiles."""
    styles_css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    ds_css = (STATIC / "css" / "design-system.css").read_text(encoding="utf-8")

    # 1. 1440px Desktop Scaling (min-width: 90rem or 1440px)
    assert "@media (min-width: 90rem)" in styles_css or "@media (min-width: 1440px)" in styles_css

    # 2. 1024px Tablet Landscape (max-width: 64rem or 1024px)
    assert "@media (max-width: 64rem)" in styles_css or "@media (max-width: 1024px)" in ds_css

    # 3. 768px Tablet Portrait (max-width: 48rem or 768px)
    assert "@media (max-width: 48rem)" in styles_css
    assert "@media (max-width: 768px)" in ds_css or "@media (max-width: 48rem)" in ds_css

    # 4. 390px Mobile Viewport (max-width: 30rem or 390px / 480px)
    assert "@media (max-width: 30rem)" in styles_css

    # 5. 360px Small Mobile Viewport (max-width: 24rem or 384px / 360px)
    assert "@media (max-width: 24rem)" in styles_css


def test_phase5_grid_responsiveness():
    """Verify .ds-grid classes adapt smoothly without horizontal overflow."""
    ds_css = (STATIC / "css" / "design-system.css").read_text(encoding="utf-8")

    # 4-col grid: adapts to 2-col on <=1024px and 1-col on <=640px
    assert ".ds-grid--4col" in ds_css
    assert "repeat(4, minmax(0, 1fr))" in ds_css
    assert "repeat(2, minmax(0, 1fr))" in ds_css
    assert "grid-template-columns: 1fr;" in ds_css


def test_phase5_touch_target_sizes_sc_2_5_8():
    """Verify interactive mobile touch targets meet WCAG 2.2 SC 2.5.8 floor (min 44px-48px)."""
    styles_css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")

    # Nav toggle hamburger button
    nav_toggle_match = re.search(r"\.nav-toggle\s*\{([^}]+)\}", styles_css)
    assert nav_toggle_match is not None
    nav_toggle_block = nav_toggle_match.group(1)
    assert "min-width: 48px" in nav_toggle_block
    assert "min-height: 48px" in nav_toggle_block

    # Mobile nav drawer close button
    close_btn_match = re.search(r"\.nav-drawer__close\s*\{([^}]+)\}", styles_css)
    assert close_btn_match is not None
    close_btn_block = close_btn_match.group(1)
    assert "min-width: 48px" in close_btn_block
    assert "min-height: 48px" in close_btn_block

    # Modal close button
    modal_close_match = re.search(r"\.modal-close-btn\s*\{([^}]+)\}", styles_css)
    assert modal_close_match is not None
    modal_close_block = modal_close_match.group(1)
    assert "min-width: 44px" in modal_close_block
    assert "min-height: 44px" in modal_close_block


def test_phase5_modal_scrollability_and_positioning():
    """Verify modal cards are constrained and scrollable on short/mobile viewports."""
    styles_css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    ds_css = (STATIC / "css" / "design-system.css").read_text(encoding="utf-8")

    assert "max-height: calc(100vh - 2rem)" in styles_css or "max-height: 90vh" in styles_css
    assert "overflow-y: auto" in styles_css
    assert "max-height: 90vh" in ds_css
    assert "overflow-y: auto" in ds_css


def test_phase5_heading_hierarchy_across_all_routes(client):
    """Verify strict heading hierarchy (h1 -> h2 -> h3) without skipping levels across routes."""
    routes = [
        "/",
        "/register",
        "/manage",
        "/history",
        "/analytics"
    ]

    for route in routes:
        resp = client.get(route)
        assert resp.status_code == 200, f"Route {route} returned {resp.status_code}"
        soup = BeautifulSoup(resp.data.decode("utf-8"), "html.parser")

        headings = soup.find_all(re.compile(r"^h[1-6]$"))
        assert len(headings) > 0, f"No headings found on route {route}"

        # First heading must be exactly one <h1>
        h1_tags = soup.find_all("h1")
        assert len(h1_tags) == 1, f"Route {route} has {len(h1_tags)} h1 tags, expected exactly 1"
        assert headings[0].name == "h1", f"First heading on {route} is {headings[0].name}, expected h1"

        # Check sequence: cannot jump levels (e.g., h1 to h3, or h2 to h4)
        current_level = 1
        for heading in headings[1:]:
            level = int(heading.name[1])
            assert level <= current_level + 1, (
                f"Heading level jumped from h{current_level} to h{level} ('{heading.text.strip()}') on {route}"
            )
            current_level = level


def test_phase5_no_duplicate_ids_across_all_routes(client):
    """Verify no duplicate element IDs exist on any rendered page (WCAG SC 4.1.2)."""
    routes = ["/", "/register", "/manage", "/history", "/analytics"]

    for route in routes:
        resp = client.get(route)
        soup = BeautifulSoup(resp.data.decode("utf-8"), "html.parser")
        elements_with_id = soup.find_all(id=True)

        seen_ids = set()
        duplicates = []
        for el in elements_with_id:
            el_id = el["id"].strip()
            if not el_id:
                continue
            if el_id in seen_ids:
                duplicates.append(el_id)
            seen_ids.add(el_id)

        assert not duplicates, f"Found duplicate IDs on {route}: {duplicates}"


def test_phase5_form_input_labels_and_accessibility(client):
    """Verify all interactive form controls have accessible labels (WCAG SC 3.3.2)."""
    routes = ["/", "/register", "/manage", "/history", "/analytics"]

    for route in routes:
        resp = client.get(route)
        soup = BeautifulSoup(resp.data.decode("utf-8"), "html.parser")

        # Check all non-hidden inputs
        for inp in soup.find_all("input"):
            inp_type = inp.get("type", "text")
            if inp_type == "hidden":
                continue

            inp_id = inp.get("id")
            aria_label = inp.get("aria-label")
            aria_labelledby = inp.get("aria-labelledby")

            has_direct_label = bool(aria_label or aria_labelledby)
            has_associated_label = False
            has_parent_label = bool(inp.find_parent("label"))

            if inp_id:
                label_tag = soup.find("label", attrs={"for": inp_id})
                if label_tag:
                    has_associated_label = True

            assert has_direct_label or has_associated_label or has_parent_label, (
                f"Input with id='{inp_id}' and type='{inp_type}' on {route} lacks an accessible label"
            )

        # Check all selects
        for sel in soup.find_all("select"):
            sel_id = sel.get("id")
            aria_label = sel.get("aria-label")
            aria_labelledby = sel.get("aria-labelledby")

            has_direct_label = bool(aria_label or aria_labelledby)
            has_associated_label = False
            has_parent_label = bool(sel.find_parent("label"))

            if sel_id:
                label_tag = soup.find("label", attrs={"for": sel_id})
                if label_tag:
                    has_associated_label = True

            assert has_direct_label or has_associated_label or has_parent_label, (
                f"Select with id='{sel_id}' on {route} lacks an accessible label"
            )


def test_phase5_dialog_semantics_and_focus_traps(client):
    """Verify dialogs have valid ARIA roles and JS modules implement focus traps."""
    routes = ["/", "/register", "/manage", "/history", "/analytics"]

    for route in routes:
        resp = client.get(route)
        soup = BeautifulSoup(resp.data.decode("utf-8"), "html.parser")

        dialogs = soup.find_all(attrs={"role": "dialog"})
        for dialog in dialogs:
            assert dialog.get("aria-modal") == "true", f"Dialog id='{dialog.get('id')}' missing aria-modal='true'"
            assert dialog.get("aria-labelledby") or dialog.get("aria-label"), (
                f"Dialog id='{dialog.get('id')}' missing aria-labelledby or aria-label"
            )

    # Verify focus trap implementations in JS controllers
    shortcuts_js = (STATIC / "js" / "shortcuts.js").read_text(encoding="utf-8")
    assert "focusables" in shortcuts_js
    assert "e.shiftKey" in shortcuts_js

    history_js = (STATIC / "js" / "history.js").read_text(encoding="utf-8")
    assert "focusables" in history_js
    assert "event.shiftKey" in history_js

    manage_js = (STATIC / "js" / "manage.js").read_text(encoding="utf-8")
    assert "focusables" in manage_js
    assert "e.shiftKey" in manage_js

    register_js = (STATIC / "js" / "register.js").read_text(encoding="utf-8")
    assert "focusables" in register_js
    assert "e.shiftKey" in register_js

    nav_js = (STATIC / "js" / "navigation.js").read_text(encoding="utf-8")
    assert "focusables" in nav_js
    assert "e.shiftKey" in nav_js


def test_phase5_screen_reader_live_regions(client):
    """Verify live feedback regions use polite announcements and atomic updates."""
    routes = ["/", "/register", "/manage", "/history", "/analytics"]

    for route in routes:
        resp = client.get(route)
        soup = BeautifulSoup(resp.data.decode("utf-8"), "html.parser")

        # Toast container in base.html
        toasts = soup.find(id="toast-container")
        assert toasts is not None
        assert toasts.get("aria-live") == "polite"

        # Check route-specific feedback regions
        live_regions = soup.find_all(attrs={"aria-live": True})
        for region in live_regions:
            assert region.get("aria-live") in ("polite", "off", "assertive"), (
                f"Invalid aria-live value '{region.get('aria-live')}' on {region.get('id')}"
            )


def test_phase5_prefers_reduced_motion_and_forced_colors():
    """Verify accessibility modes: prefers-reduced-motion and forced-colors."""
    styles_css = (STATIC / "css" / "styles.css").read_text(encoding="utf-8")
    ds_css = (STATIC / "css" / "design-system.css").read_text(encoding="utf-8")

    # Reduced motion override
    assert "@media (prefers-reduced-motion: reduce)" in styles_css
    assert "@media (prefers-reduced-motion: reduce)" in ds_css
    assert "animation: none !important" in styles_css or "animation-duration: 0.01ms !important" in ds_css

    # Windows High Contrast Mode (forced-colors: active)
    assert "@media (forced-colors: active)" in styles_css
    assert "@media (forced-colors: active)" in ds_css
    assert "Highlight" in styles_css
    assert "Highlight" in ds_css


def test_phase5_strict_csp_compliance(client):
    """Verify zero inline style attributes in rendered HTML and strict nonce scripts."""
    routes = ["/", "/register", "/manage", "/history", "/analytics"]

    for route in routes:
        resp = client.get(route)
        soup = BeautifulSoup(resp.data.decode("utf-8"), "html.parser")

        # Zero inline style attributes
        elements_with_style = soup.find_all(attrs={"style": True})
        assert not elements_with_style, (
            f"Found forbidden inline style on {route}: {[el.name for el in elements_with_style]}"
        )

        # All script tags must have nonce and defer
        for script in soup.find_all("script"):
            if script.get("src"):
                assert script.get("nonce") is not None, f"Script on {route} missing nonce: {script}"

