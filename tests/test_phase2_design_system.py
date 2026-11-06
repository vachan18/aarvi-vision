"""Tests for Phase 02 — Premium Nordic Clean Health-Tech Design System Implementation.

Validates:
1. Token files existence, structure, and accessibility.
2. WCAG 2.2 AA and AAA contrast ratio verification.
3. Typographic hierarchy, Inter font stack, and scalable REM scales.
4. Predictable 4px-based spatial system.
5. Complete component inventory coverage for all 21 components.
6. Full interaction states (default, hover, focus-visible, active, disabled, loading, error).
7. Touch targets (48x48px floor) and forced-colors accessibility.
8. Isolated Design System Showcase view (/design-system) and strict CSP compliance.
9. Isolation verification (existing views remain intact without premature redesign).
"""

import re
from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = REPO_ROOT / "app" / "static"
CSS_DIR = STATIC_DIR / "css"


# ==============================================================================
# Helper Functions: WCAG 2.2 Relative Luminance and Contrast Calculation
# ==============================================================================

def _luminance(hex_code: str) -> float:
    """Calculate relative luminance according to WCAG 2.1/2.2 specification."""
    hex_code = hex_code.strip().lstrip("#")
    if len(hex_code) == 3:
        hex_code = "".join(c * 2 for c in hex_code)
    r = int(hex_code[0:2], 16) / 255.0
    g = int(hex_code[2:4], 16) / 255.0
    b = int(hex_code[4:6], 16) / 255.0

    def adjust(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r_lin = adjust(r)
    g_lin = adjust(g)
    b_lin = adjust(b)
    return 0.2126 * r_lin + 0.7152 * g_lin + 0.0722 * b_lin


def _contrast_ratio(hex1: str, hex2: str) -> float:
    """Calculate contrast ratio between two sRGB hex codes."""
    l1 = _luminance(hex1)
    l2 = _luminance(hex2)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


# ==============================================================================
# 1. Token Files & Static Serving
# ==============================================================================

def test_phase2_token_files_exist_and_served(client):
    """Verify tokens.css and design-system.css exist and return HTTP 200."""
    tokens_path = CSS_DIR / "tokens.css"
    ds_path = CSS_DIR / "design-system.css"

    assert tokens_path.exists(), "tokens.css must exist"
    assert ds_path.exists(), "design-system.css must exist"

    resp_tokens = client.get("/static/css/tokens.css")
    assert resp_tokens.status_code == 200
    assert "text/css" in resp_tokens.mimetype

    resp_ds = client.get("/static/css/design-system.css")
    assert resp_ds.status_code == 200
    assert "text/css" in resp_ds.mimetype


# ==============================================================================
# 2. Color System & Contrast Verification
# ==============================================================================

def test_phase2_color_system_contrast_ratios():
    """Verify semantic color tokens meet or exceed WCAG 2.2 AA (4.5:1) and AAA (7.0:1) thresholds."""
    tokens_css = (CSS_DIR / "tokens.css").read_text(encoding="utf-8")

    def extract_token(name: str) -> str:
        match = re.search(rf"{name}:\s*(#[0-9a-fA-F]{{3,6}})", tokens_css)
        assert match, f"Token {name} not found in tokens.css"
        return match.group(1)

    bg_app = extract_token("--ds-bg-app")
    surface_primary = extract_token("--ds-surface-primary")
    text_primary = extract_token("--ds-text-primary")
    text_secondary = extract_token("--ds-text-secondary")
    text_muted = extract_token("--ds-text-muted")
    success_ink = extract_token("--ds-success-ink")
    warning_ink = extract_token("--ds-warning-ink")
    error_ink = extract_token("--ds-error-ink")

    # Primary text on white surface must meet WCAG AAA (>= 7.0:1)
    ratio_primary = _contrast_ratio(text_primary, surface_primary)
    assert ratio_primary >= 7.0, f"Primary text ratio {ratio_primary:.2f} must meet WCAG AAA (>= 7.0:1)"

    # Secondary text on surface must meet WCAG AA (>= 4.5:1)
    ratio_secondary = _contrast_ratio(text_secondary, surface_primary)
    assert ratio_secondary >= 4.5, f"Secondary text ratio {ratio_secondary:.2f} must meet WCAG AA (>= 4.5:1)"

    # Muted text on surface must meet WCAG AA (>= 4.5:1)
    ratio_muted = _contrast_ratio(text_muted, surface_primary)
    assert ratio_muted >= 4.5, f"Muted text ratio {ratio_muted:.2f} must meet WCAG AA (>= 4.5:1)"

    # Semantic inks against white surface must meet WCAG AA (>= 4.5:1)
    assert _contrast_ratio(success_ink, surface_primary) >= 4.5, "Success ink must meet WCAG AA"
    assert _contrast_ratio(warning_ink, surface_primary) >= 4.5, "Warning ink must meet WCAG AA"
    assert _contrast_ratio(error_ink, surface_primary) >= 7.0, "Error ink must meet WCAG AAA (>= 7.0:1)"


# ==============================================================================
# 3. Typography System
# ==============================================================================

def test_phase2_typography_system():
    """Verify Inter font stack, typography scale, line-heights, and scalable rem units."""
    tokens_css = (CSS_DIR / "tokens.css").read_text(encoding="utf-8")
    ds_css = (CSS_DIR / "design-system.css").read_text(encoding="utf-8")

    # Inter and readable sans-serif stack
    assert '"Inter"' in tokens_css or "'Inter'" in tokens_css

    # Required typography scale tokens
    for token in (
        "--ds-text-display",
        "--ds-text-h1",
        "--ds-text-h2",
        "--ds-text-h3",
        "--ds-text-body",
        "--ds-text-supporting",
        "--ds-text-label",
        "--ds-text-meta",
        "--ds-text-metric",
    ):
        assert token in tokens_css, f"Missing typography token: {token}"

    # Typography classes in design-system.css
    for cls in (
        ".ds-display",
        ".ds-h1",
        ".ds-h2",
        ".ds-h3",
        ".ds-body",
        ".ds-supporting",
        ".ds-label",
        ".ds-meta",
        ".ds-metric-value",
    ):
        assert cls in ds_css, f"Missing typography class: {cls}"


# ==============================================================================
# 4. 4px-Based Spacing Scale
# ==============================================================================

def test_phase2_spacing_system():
    """Verify 4px-based spacing scale tokens and semantic layout mappings."""
    tokens_css = (CSS_DIR / "tokens.css").read_text(encoding="utf-8")

    # Base scale (4px, 8px, 12px, 16px, 20px, 24px, 32px, 48px, 64px)
    for space_token in (
        "--ds-space-1: 0.25rem",  # 4px
        "--ds-space-2: 0.5rem",   # 8px
        "--ds-space-3: 0.75rem",  # 12px
        "--ds-space-4: 1rem",     # 16px
        "--ds-space-6: 1.5rem",   # 24px
        "--ds-space-8: 2rem",     # 32px
        "--ds-space-12: 3rem",    # 48px
        "--ds-space-16: 4rem",    # 64px
    ):
        assert space_token in tokens_css, f"Missing spacing token definition: {space_token}"

    # Semantic mappings
    for semantic_token in (
        "--ds-spacing-component",
        "--ds-card-padding",
        "--ds-section-spacing",
        "--ds-grid-gap",
        "--ds-page-gutter",
    ):
        assert semantic_token in tokens_css, f"Missing semantic spacing mapping: {semantic_token}"


# ==============================================================================
# 5. Component Inventory Coverage (All 21 Components)
# ==============================================================================

def test_phase2_component_inventory():
    """Verify all 21 specified reusable components are implemented in design-system.css."""
    ds_css = (CSS_DIR / "design-system.css").read_text(encoding="utf-8")

    components = {
        "1. Buttons": [".ds-btn", ".ds-btn--primary", ".ds-btn--secondary", ".ds-btn--danger", ".ds-btn--ghost", ".ds-btn--loading"],
        "2. Icon buttons": [".ds-btn-icon"],
        "3. Inputs": [".ds-input", ".ds-input-group", ".ds-input--error"],
        "4. Select controls": [".ds-select"],
        "5. Search fields": [".ds-search", ".ds-search__input", ".ds-search__icon"],
        "6. Cards": [".ds-card", ".ds-card--raised", ".ds-card--flat", ".ds-card__header", ".ds-card__body"],
        "7. Metric cards": [".ds-metric-card", ".ds-metric-card__value", ".ds-metric-card__label", ".ds-metric-card__trend"],
        "8. Tables": [".ds-table", ".ds-table-container", ".ds-table__th", ".ds-table__td", ".ds-table--striped"],
        "9. Badges": [".ds-badge", ".ds-badge--neutral", ".ds-badge--success", ".ds-badge--warning", ".ds-badge--error"],
        "10. Status indicators": [".ds-status-indicator", ".ds-status-indicator__dot", ".ds-status-indicator--online", ".ds-status-indicator--offline"],
        "11. Tabs": [".ds-tabs", ".ds-tablist", ".ds-tab", ".ds-tabpanel"],
        "12. Dropdowns": [".ds-dropdown", ".ds-dropdown__menu", ".ds-dropdown__item"],
        "13. Tooltips": [".ds-tooltip", "[data-ds-tooltip]"],
        "14. Modals": [".ds-modal-backdrop", ".ds-modal", ".ds-modal__header", ".ds-modal__body", ".ds-modal__footer"],
        "15. Confirmation dialogs": [".ds-dialog", ".ds-dialog--danger"],
        "16. Toast notifications": [".ds-toast", ".ds-toast--success", ".ds-toast--warning", ".ds-toast--error"],
        "17. Empty states": [".ds-empty-state", ".ds-empty-state__icon", ".ds-empty-state__title", ".ds-empty-state__desc"],
        "18. Loading states": [".ds-spinner", ".ds-skeleton"],
        "19. Error states": [".ds-alert-banner", ".ds-inline-error"],
        "20. Pagination": [".ds-pagination", ".ds-pagination__page"],
        "21. Breadcrumbs": [".ds-breadcrumbs", ".ds-breadcrumb-list", ".ds-breadcrumb-item", ".ds-breadcrumb-link"],
    }

    for component_name, selectors in components.items():
        for sel in selectors:
            assert sel in ds_css, f"Missing selector '{sel}' for component '{component_name}'"


# ==============================================================================
# 6. Interaction States & Accessibility
# ==============================================================================

def test_phase2_interaction_states_and_accessibility():
    """Verify buttons, inputs, and interactive components support full interaction states and 48px touch floor."""
    ds_css = (CSS_DIR / "design-system.css").read_text(encoding="utf-8")

    # Hover, Focus-visible, Active, Disabled, Loading
    assert ".ds-btn:hover" in ds_css
    assert ".ds-btn:active" in ds_css
    assert ".ds-btn:focus-visible" in ds_css
    assert ".ds-btn:disabled" in ds_css or ".ds-btn[aria-disabled=\"true\"]" in ds_css
    assert ".ds-btn--loading" in ds_css

    # 48x48px accessible touch target floor (WCAG 2.2 SC 2.5.8)
    assert "min-height: var(--ds-touch-min-height)" in ds_css or "min-height: 48px" in ds_css

    # High Contrast Mode (forced-colors: active)
    assert "@media (forced-colors: active)" in ds_css
    assert "ButtonText !important" in ds_css or "Highlight !important" in ds_css

    # Reduced motion (prefers-reduced-motion: reduce)
    assert "@media (prefers-reduced-motion: reduce)" in ds_css


# ==============================================================================
# 7. Isolated Showcase Page & Strict CSP Compliance
# ==============================================================================

def test_phase2_isolated_showcase_page_renders_and_respects_csp(client):
    """Verify /design-system renders with HTTP 200 and has zero CSP violations."""
    resp = client.get("/design-system")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Invariants: No inline styles, no un-nonced scripts, no inline event handlers
    assert "style=" not in html, "Strict CSP: zero inline style attributes permitted"
    assert not re.search(r"<script(?![^>]*\bsrc=)", html), "Strict CSP: zero inline un-nonced scripts"
    assert not re.search(r"\son\w+=", html), "Strict CSP: zero inline event handlers"

    # Must contain sections for Colors, Typography, Spacing, and Components
    assert "Nordic Clean Health-Tech Design System" in html
    assert "Semantic Color Tokens &amp; Contrast Ratios" in html or "Semantic Color Tokens" in html
    assert "Typographic Scale &amp; Hierarchy" in html or "Typographic Scale" in html
    assert "Spacing System" in html
    assert "Complete Component Inventory" in html


# ==============================================================================
# 8. Isolation Verification (Existing Pages Preserved Without Premature Redesign)
# ==============================================================================

def test_phase2_existing_pages_preserved(client):
    """Confirm existing views are intact and operational without premature redesign."""
    for path in ("/", "/register", "/manage", "/history", "/analytics"):
        resp = client.get(path)
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        assert "AI Person Recognition" in html or "Nordic HealthTech Vision" in html

