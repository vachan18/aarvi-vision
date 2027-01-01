"""Application configuration with safe defaults.

Values come from environment variables (optionally loaded from a local .env
file). Defaults are safe: debug off, bound to localhost only, random secret key.
"""
import ipaddress
import os

# Load a local .env file (if present) before any setting is read.
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv is optional at runtime
    pass


def _env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(int(default))).strip().lower() in {"1", "true", "yes", "on"}


def _env_optional_bool(name: str):
    """True/False when the variable is set, None (decide later) when it is not."""
    raw = os.environ.get(name, "").strip()
    return _env_bool(name) if raw else None


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def is_loopback_host(host: str) -> bool:
    """True only for addresses reachable from this machine alone.

    Anything else (0.0.0.0, ::, a LAN or public IP, a hostname, an empty or
    unparsable value) counts as public, so the secure default wins.
    """
    host = (host or "").strip().lower().strip("[]")
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _resolve_app_env(raw: str, host: str) -> str:
    """Explicit APP_ENV wins; otherwise production unless bound to loopback ([H4] #78)."""
    value = (raw or "").strip().lower()
    if value:
        return value
    return "development" if is_loopback_host(host) else "production"


class Config:
    # Legacy identifier kept stable for API clients (``/api/health`` ``app``).
    # User-facing text uses PRODUCT_NAME.
    APP_NAME = "AI Person Recognition"
    PRODUCT_NAME = "AARVI"
    BRAND_DESCRIPTOR = "AI-Powered Assistive Vision Technology"
    BRAND_TAGLINE = "Your vision companion"
    BRAND_DESCRIPTION = (
        "AARVI is an assistive vision companion for blind and visually impaired people "
        "and older adults. It recognises familiar people and announces who is nearby by voice."
    )
    APP_VERSION = "1.0.0"
    PHASE = 7

    # Flask session signing only. Never a hardcoded fallback: when unset, development
    # gets a random key at startup (sessions reset on restart) and production refuses
    # to start ([H4] #78). It is NOT used to encrypt face photos (see ENCRYPTION_KEY).
    SECRET_KEY = os.environ.get("SECRET_KEY") or None

    HOST = os.environ.get("HOST", "127.0.0.1")

    # "development" or "production" ([H1] #75, [H4] #78). Unset: production unless
    # HOST is a loopback address. Production refuses to start without the required
    # secrets; see app/startup_checks.py.
    APP_ENV_SOURCE = "explicit" if os.environ.get("APP_ENV", "").strip() else "auto"
    APP_ENV = _resolve_app_env(os.environ.get("APP_ENV", ""), HOST)
    PORT = _env_int("PORT", 5000)
    DEBUG = _env_bool("FLASK_DEBUG", False)
    TESTING = False

    # Base data directory outside static/ for privacy
    _BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    DATA_DIR = os.environ.get("DATA_DIR") or os.path.join(_BASE_DIR, "data")
    # Whether DATA_DIR survives deploys and restarts ([I6] #211). Set to false on a
    # host with an ephemeral disk (Render's free plan): production then warns loudly
    # on every start, because that storage must not be the only copy of biometric data.
    PERSISTENT_STORAGE = _env_bool("PERSISTENT_STORAGE", True)
    DATABASE_PATH = os.environ.get("DATABASE_PATH") or os.path.join(DATA_DIR, "app.db")
    UPLOAD_DIR = os.environ.get("UPLOAD_DIR") or os.path.join(DATA_DIR, "faces")

    # Encrypted copy of everything in an outside Postgres database, for hosts without a
    # persistent disk (app/services/offsite_snapshot_service.py). Unset: no copy.
    SNAPSHOT_DATABASE_URL = os.environ.get("SNAPSHOT_DATABASE_URL", "").strip() or None
    # PEM certificate of the provider's own CA (Supabase signs with one).
    SNAPSHOT_DATABASE_CA_CERT = os.environ.get("SNAPSHOT_DATABASE_CA_CERT", "").strip()

    # Built React app (frontend/, `npm run build`), served at /app/* ([O1] #140).
    FRONTEND_DIST_DIR = os.environ.get("FRONTEND_DIST_DIR") or os.path.join(_BASE_DIR, "frontend", "dist")

    # Local AI models: OpenCV Zoo YuNet, SFace, FER MobileFaceNet, and MiniFASNet PAD.
    MODELS_DIR = os.environ.get("MODELS_DIR") or os.path.join(_BASE_DIR, "models")
    YUNET_MODEL_PATH = os.environ.get("YUNET_MODEL_PATH") or os.path.join(
        MODELS_DIR, "face_detection_yunet_2023mar.onnx"
    )
    SFACE_MODEL_PATH = os.environ.get("SFACE_MODEL_PATH") or os.path.join(
        MODELS_DIR, "face_recognition_sface_2021dec.onnx"
    )
    FER_MODEL_PATH = os.environ.get("FER_MODEL_PATH") or os.path.join(
        MODELS_DIR, "facial_expression_recognition_mobilefacenet_2022july.onnx"
    )
    PAD_MODEL_PATH = os.environ.get("PAD_MODEL_PATH") or os.path.join(
        MODELS_DIR, "face_antispoofing_minifasnet_v2se.onnx"
    )

    # Detection, Recognition, and Expression Thresholds
    YUNET_SCORE_THRESHOLD = _env_float("YUNET_SCORE_THRESHOLD", 0.6)
    YUNET_NMS_THRESHOLD = _env_float("YUNET_NMS_THRESHOLD", 0.3)
    # Recognition decision policy (app/services/match_policy.py). Calibrated with the
    # whole-gallery evaluation harness (scripts/eval/); results and the selection rule are
    # in docs/testing-and-evaluation.md §4. Keep match_policy's DEFAULT_* in step.
    RECOGNITION_COSINE_THRESHOLD = _env_float("RECOGNITION_COSINE_THRESHOLD", 0.51)
    RECOGNITION_ADAPTIVE_THRESHOLD = _env_bool("RECOGNITION_ADAPTIVE_THRESHOLD", True)
    RECOGNITION_UNCERTAIN_LOWER = _env_float("RECOGNITION_UNCERTAIN_LOWER", 0.40)
    RECOGNITION_MIN_MARGIN = _env_float("RECOGNITION_MIN_MARGIN", 0.05)
    RECOGNITION_MIN_FACE_PX = _env_int("RECOGNITION_MIN_FACE_PX", 48)
    RECOGNITION_MIN_SHARPNESS = _env_float("RECOGNITION_MIN_SHARPNESS", 0.0)
    # Multi-frame confirmation on live streams ([J1] #92): a name is confirmed when it fills
    # RECOGNITION_CONFIRM_FRAMES of the last RECOGNITION_CONFIRM_WINDOW frames of one face.
    RECOGNITION_CONFIRM_FRAMES = _env_int("RECOGNITION_CONFIRM_FRAMES", 2)
    RECOGNITION_CONFIRM_WINDOW = _env_int("RECOGNITION_CONFIRM_WINDOW", 3)
    RECOGNITION_TRACK_TTL_SECONDS = _env_float("RECOGNITION_TRACK_TTL_SECONDS", 5.0)
    RECOGNITION_TRACK_COSINE = _env_float("RECOGNITION_TRACK_COSINE", 0.35)
    FER_CONFIDENCE_THRESHOLD = _env_float("FER_CONFIDENCE_THRESHOLD", 0.45)
    FER_MIN_FACE_SIZE = _env_int("FER_MIN_FACE_SIZE", 24)

    # Recognition Activity Logging & Debounce Settings ([C1] Issue #26)
    RECOGNITION_LOG_ENABLED = _env_bool("RECOGNITION_LOG_ENABLED", True)
    RECOGNITION_LOG_DEBOUNCE_SECONDS = _env_int("RECOGNITION_LOG_DEBOUNCE_SECONDS", 60)
    # Which history events keep an (encrypted) face thumbnail ([H7] Issue #81):
    # "all", "known_only" (default: unknown people's faces are not kept) or "off".
    # Any other value fails at startup.
    HISTORY_THUMBNAILS = os.environ.get("HISTORY_THUMBNAILS", "known_only").strip().lower()

    # Image upload restrictions
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB max request size
    MAX_IMAGE_SIZE_BYTES = _env_int("MAX_IMAGE_SIZE_BYTES", 10 * 1024 * 1024)
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

    # Backup import limits ([N1] Issue #116): the uploaded ZIP is capped at 50 MB,
    # but a compressed archive can expand far beyond that (zip bomb).
    BACKUP_MAX_UNCOMPRESSED_BYTES = _env_int("BACKUP_MAX_UNCOMPRESSED_BYTES", 512 * 1024 * 1024)
    BACKUP_MAX_ENTRIES = _env_int("BACKUP_MAX_ENTRIES", 20000)

    # HTTP Strict Transport Security on HTTPS responses ([N1] #116). 0 disables it.
    HSTS_MAX_AGE = _env_int("HSTS_MAX_AGE", 31536000)

    # Cross-Origin Resource Sharing (CORS) ([D8] Issue #49, [H3] Issue #77)
    # Empty (default): no CORS, same-origin only. "*": any origin, never with
    # credentials. Comma-separated exact origins: only those, with credentials.
    # "*" mixed with other origins, or a malformed origin, fails at startup.
    ALLOWED_ORIGINS = os.environ.get("ALLOWED_ORIGINS", "").strip()
    CORS_MAX_AGE = _env_int("CORS_MAX_AGE", 86400)

    # Server-Sent Events limits ([I1] Issue #84). Every open /api/events stream
    # holds one Gunicorn thread, so keep SSE_MAX_SUBSCRIBERS below the thread
    # count (production runs 4 threads). 0 disables the cap.
    SSE_MAX_SUBSCRIBERS = _env_int("SSE_MAX_SUBSCRIBERS", 2)
    SSE_STREAM_MAX_SECONDS = _env_float("SSE_STREAM_MAX_SECONDS", 300.0)
    SSE_HEARTBEAT_SECONDS = _env_float("SSE_HEARTBEAT_SECONDS", 15.0)
    SSE_RETRY_MS = _env_int("SSE_RETRY_MS", 5000)

    # Remote API Key Authentication ([D7] Issue #48)
    API_KEY = os.environ.get("API_KEY", "").strip() or None

    # Rate Limiting & DoS Protection ([D3] Issue #44)
    RATELIMIT_ENABLED = _env_bool("RATELIMIT_ENABLED", True)
    RATELIMIT_RECOGNIZE_PER_SEC = _env_int("RATELIMIT_RECOGNIZE_PER_SEC", 10)
    RATELIMIT_PEOPLE_PER_MIN = _env_int("RATELIMIT_PEOPLE_PER_MIN", 30)

    # Trusted reverse proxies ([H5] Issue #79). Number of proxies in front of the
    # app that append the caller's address to X-Forwarded-For (Render behind
    # Cloudflare: 2, see render.yaml). The
    # default 0 ignores the header, so clients cannot choose their own rate-limit
    # bucket. Too high lets clients spoof their IP; too low makes every client
    # share the proxy's address. Allowed range 0-5; anything else (including a
    # non-integer such as "1.0") fails at startup, so it is read raw here and
    # validated in app.security.configure_proxy.
    TRUSTED_PROXY_COUNT = os.environ.get("TRUSTED_PROXY_COUNT", "").strip() or "0"

    # Admin-login brute-force lockout ([H5] Issue #79). After THRESHOLD failures in
    # a row from one IP, that IP is locked out for BASE * 2^(failures - THRESHOLD)
    # seconds, capped at MAX. GLOBAL_FAILURE_LIMIT failures from all IPs within
    # GLOBAL_WINDOW pause every login for BASE seconds, doubling on repeats.
    LOGIN_LOCKOUT_ENABLED = _env_bool("LOGIN_LOCKOUT_ENABLED", True)
    LOGIN_LOCKOUT_THRESHOLD = _env_int("LOGIN_LOCKOUT_THRESHOLD", 5)
    LOGIN_LOCKOUT_BASE_SECONDS = _env_int("LOGIN_LOCKOUT_BASE_SECONDS", 30)
    LOGIN_LOCKOUT_MAX_SECONDS = _env_int("LOGIN_LOCKOUT_MAX_SECONDS", 900)
    LOGIN_GLOBAL_FAILURE_LIMIT = _env_int("LOGIN_GLOBAL_FAILURE_LIMIT", 100)
    LOGIN_GLOBAL_WINDOW_SECONDS = _env_int("LOGIN_GLOBAL_WINDOW_SECONDS", 600)

    # Logging ([D9] Issue #50, [I7] Issue #90). Every record is written once, to
    # stdout. LOG_FORMAT "json" (default) is one JSON object per line; "text" is
    # one readable line for local development. Any other value stops the app.
    # An unknown LOG_LEVEL falls back to INFO.
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").strip().upper()
    LOG_FORMAT = os.environ.get("LOG_FORMAT", "json").strip().lower()
    # Client address in JSON request logs ([N1] #116). "hashed" (default) logs a
    # keyed pseudonym that still groups one client's requests; "raw" logs the IP
    # (use it briefly to verify TRUSTED_PROXY_COUNT); "off" omits it. Any other
    # value stops the app.
    LOG_CLIENT_IP = os.environ.get("LOG_CLIENT_IP", "hashed").strip().lower()

    # Frame Queuing & Backpressure Throttling ([D4] Issue #45)
    FRAME_QUEUE_MAX_SIZE = _env_int("FRAME_QUEUE_MAX_SIZE", 16)

    # WebSocket Real-Time Pipeline ([D1] Issue #42)
    WS_PORT = _env_int("WS_PORT", 5001)
    WS_ENABLED = _env_bool("WS_ENABLED", True)

    # Face Photo Encryption at Rest (AES-256-GCM) ([E2] Issue #54, [H1] Issue #75).
    # Unset: a key is generated once and kept in DATA_DIR/.encryption_key.
    ENCRYPTION_KEY = os.environ.get("ENCRYPTION_KEY", "").strip() or None
    # Decrypt-only key used while rotating ENCRYPTION_KEY.
    ENCRYPTION_KEY_PREVIOUS = os.environ.get("ENCRYPTION_KEY_PREVIOUS", "").strip() or None

    # Automated Data Retention & Auto-Purge Policy ([E3] Issue #55, [H8] Issue #82).
    # >0: default expiry for new non-guest profiles, and recognition history older
    # than N days is deleted on every purge. 0 keeps both forever.
    DATA_RETENTION_DAYS = _env_int("DATA_RETENTION_DAYS", 0)
    # In-process scheduler: purge expired profiles and old history every interval.
    # One process per database runs the purge (database lease).
    RETENTION_SCHEDULER_ENABLED = _env_bool("RETENTION_SCHEDULER_ENABLED", True)
    RETENTION_PURGE_INTERVAL_SECONDS = _env_int("RETENTION_PURGE_INTERVAL_SECONDS", 3600)  # min 60
    RETENTION_SCHEDULER_INITIAL_DELAY_SECONDS = _env_int("RETENTION_SCHEDULER_INITIAL_DELAY_SECONDS", 30)

    # Session-Based Access Control & Admin Passcode ([E5] Issue #57)
    ADMIN_PASSCODE = os.environ.get("ADMIN_PASSCODE", "").strip() or None

    # Signed sessions ([H6] Issue #80). Admin rights last ADMIN_SESSION_TTL_SECONDS;
    # app access (API-key or passcode sign-in, #236) lasts API_SESSION_TTL_SECONDS.
    # Both have a 60 s minimum. The cookie is HttpOnly and SameSite=Lax; it is Secure
    # in production unless SESSION_COOKIE_SECURE=0 (only for plain-HTTP setups).
    ADMIN_SESSION_TTL_SECONDS = _env_int("ADMIN_SESSION_TTL_SECONDS", 86400)
    API_SESSION_TTL_SECONDS = _env_int("API_SESSION_TTL_SECONDS", 30 * 86400)
    SESSION_COOKIE_SECURE = _env_optional_bool("SESSION_COOKIE_SECURE")
    # Scripts may request a signed X-Admin-Token at login. Off: cookie jar only.
    ADMIN_TOKEN_HEADER_ENABLED = _env_bool("ADMIN_TOKEN_HEADER_ENABLED", False)


class TestingConfig(Config):
    TESTING = True
    DEBUG = False
    SECRET_KEY = "test-only-secret-key"
    RATELIMIT_ENABLED = False
    LOGIN_LOCKOUT_ENABLED = False
    RETENTION_SCHEDULER_ENABLED = False
    TRUSTED_PROXY_COUNT = 0
    # Keep tests hermetic regardless of the developer's shell environment.
    APP_ENV = "development"
    SNAPSHOT_DATABASE_URL = None
    ENCRYPTION_KEY = None
    ENCRYPTION_KEY_PREVIOUS = None
    ADMIN_SESSION_TTL_SECONDS = 86400
    API_SESSION_TTL_SECONDS = 30 * 86400
    SESSION_COOKIE_SECURE = None
    ADMIN_TOKEN_HEADER_ENABLED = False

