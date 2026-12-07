"""HTML pages for Dashboard, Person Registration, and Profile Management."""

from flask import Blueprint, Response, render_template, request

pages_bp = Blueprint("pages", __name__)


@pages_bp.get("/")
def dashboard():
    return render_template("dashboard.html", active="dashboard")


@pages_bp.get("/live")
def live_vision():
    """Live Vision workspace: camera, recognition and voice feedback."""
    return render_template("live.html", active="live")


@pages_bp.get("/accessibility")
def accessibility():
    """Voice & Accessibility preferences (stored in the browser only)."""
    return render_template("accessibility.html", active="accessibility")


@pages_bp.get("/register")
def register_person():
    return render_template("register.html", active="register")


@pages_bp.get("/manage")
def manage_people():
    return render_template("manage.html", active="manage")


@pages_bp.get("/history")
def history():
    return render_template("history.html", active="history")


@pages_bp.get("/person/<int:person_id>")
def person_detail(person_id: int):
    """Individual person profile dossier view ([C8] Issue #33).

    The page renders the profile and history on the server, so it applies the
    same API_KEY check as GET /api/persons/<id> ([H11] #147), before the lookup
    so an unauthenticated caller cannot tell which ids exist. The 401 page loads
    admin_auth.js, which asks for the key and reloads.
    """
    from flask import abort
    from app.auth import is_authenticated
    from app.services.person_service import PersonService
    from app.services.recognition_log_service import RecognitionLogService

    if not is_authenticated():
        abort(401)

    person = PersonService.get_person(person_id)
    if not person:
        abort(404)

    history_data = RecognitionLogService.list_logs(person_id=person_id, limit=50)
    return render_template("person_detail.html", person=person, history=history_data, active="manage")


@pages_bp.get("/diagnostics")
def diagnostics():
    """System Diagnostics & Model Telemetry view ([C10] Issue #35)."""
    return render_template("diagnostics.html", active="diagnostics")


@pages_bp.get("/analytics")
def analytics():
    """Analytics & Insights Dashboard view ([G1-G4] Issue #64)."""
    return render_template("analytics.html", active="analytics")


@pages_bp.get("/offline")
def offline():
    """PWA Offline Fallback page ([C11] Issue #36)."""
    return render_template("offline.html")


@pages_bp.get("/design-system")
def design_system():
    """Mixpanel Modern design system showcase."""
    return render_template("design_system.html", active="design_system")


@pages_bp.get("/robots.txt")
def robots_txt():
    """Search engine crawling directives ensuring biometric and administrative endpoints are not indexed."""
    content = (
        "User-agent: *\n"
        "Allow: /$\n"
        "Disallow: /live\n"
        "Disallow: /accessibility\n"
        "Disallow: /register\n"
        "Disallow: /manage\n"
        "Disallow: /history\n"
        "Disallow: /analytics\n"
        "Disallow: /diagnostics\n"
        "Disallow: /person/\n"
        "Disallow: /api/\n"
        "Disallow: /design-system\n\n"
        f"Sitemap: {request.url_root.rstrip('/')}/sitemap.xml\n"
    )
    return Response(content, mimetype="text/plain")


@pages_bp.get("/sitemap.xml")
def sitemap_xml():
    """XML sitemap exposing indexable public endpoints."""
    base = request.url_root.rstrip("/")
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        "  <url>\n"
        f"    <loc>{base}/</loc>\n"
        "    <changefreq>daily</changefreq>\n"
        "    <priority>1.0</priority>\n"
        "  </url>\n"
        "</urlset>\n"
    )
    return Response(content, mimetype="application/xml")




