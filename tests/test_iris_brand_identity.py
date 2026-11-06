"""Tests for IRIS Brand Identity integration, assets, and design system alignment."""
import json
from pathlib import Path
from PIL import Image
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_DIR = REPO_ROOT / "app"
STATIC_DIR = APP_DIR / "static"
IMG_DIR = STATIC_DIR / "img"
ICONS_DIR = STATIC_DIR / "icons"
DOCS_BRANDING = REPO_ROOT / "docs" / "branding"


def test_iris_brand_assets_exist_and_valid():
    """Verify all extracted IRIS brand assets are present and valid image files."""
    assert (IMG_DIR / "iris-logo.png").exists()
    assert (IMG_DIR / "iris-logo-white.png").exists()
    assert (IMG_DIR / "iris-mark.png").exists()
    assert (ICONS_DIR / "icon-512.png").exists()
    assert (ICONS_DIR / "icon-192.png").exists()
    assert (ICONS_DIR / "favicon.svg").exists()
    assert (DOCS_BRANDING / "IRIS_Brand_Kit.pdf").exists()
    assert (DOCS_BRANDING / "IRIS_Brand_Copy.txt").exists()
    assert (DOCS_BRANDING / "IRIS_Brand_Guidelines.md").exists()

    # Verify image dimensions
    with Image.open(IMG_DIR / "iris-logo.png") as img:
        assert img.size[0] > 500 and img.size[1] > 200

    with Image.open(IMG_DIR / "iris-mark.png") as img:
        assert img.size[0] >= 500 and img.size[1] >= 500

    with Image.open(ICONS_DIR / "icon-512.png") as img:
        assert img.size == (512, 512)

    with Image.open(ICONS_DIR / "icon-192.png") as img:
        assert img.size == (192, 192)


def test_iris_config_and_health_endpoint(client):
    """Health check endpoint and Config confirm IRIS brand identity."""
    from app.config import Config
    assert Config.PRODUCT_NAME == "IRIS"
    assert Config.BRAND_DESCRIPTOR == "Intelligent Vision"
    assert Config.BRAND_TAGLINE == "AI-Powered Assistive Recognition"

    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["product"] == "IRIS"
    assert data["brand_descriptor"] == "Intelligent Vision"
    assert data["tagline"] == "AI-Powered Assistive Recognition"
    # Backwards compatibility check
    assert data["app"] == "AI Person Recognition"


def test_iris_branding_in_base_template_and_dashboard(client):
    """Base template and dashboard prominently present IRIS branding and Neural Eye mark."""
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Header brand and title
    assert "INTELLIGENT VISION" in html
    assert "IRIS" in html

    # Open Graph & Twitter Cards
    assert 'content="IRIS — Intelligent Vision"' in html
    assert "iris-logo-white.png" in html

    # Dashboard intro
    assert "IRIS Intelligent Vision" in html or "brand-product-title" in html


def test_iris_web_manifest():
    """manifest.json carries official IRIS name, short_name, and brand navy theme color."""
    manifest_path = STATIC_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert "IRIS" in manifest["name"]
    assert manifest["short_name"] in ("IRIS", "VisionAI")
    assert manifest["theme_color"] == "#172B4D"
    assert manifest["background_color"] == "#F7F9FC"


def test_iris_brand_colors_in_tokens():
    """tokens.css semantic tokens align exactly with IRIS brand palette."""
    tokens_css = (STATIC_DIR / "css" / "tokens.css").read_text(encoding="utf-8")
    assert "#172B4D" in tokens_css  # Deep Navy
    assert "#2563EB" in tokens_css  # Electric Blue
    assert "#FFFFFF" in tokens_css  # White
    assert "#526179" in tokens_css  # Slate Blue-Gray


def test_iris_design_system_showcase(client):
    """Design system showcase includes IRIS brand section and logo preview."""
    resp = client.get("/design-system")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "IRIS Brand Identity" in html
    assert "iris-logo.png" in html
    assert "Deep Navy" in html
    assert "#172B4D" in html
    assert "Electric Blue" in html
    assert "#2563EB" in html

