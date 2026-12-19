"""Project settings. Everything environment-specific comes from environment variables
(see .env.example). Nothing secret lives in this file."""
import os
import sys
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name, "").strip()
    if not raw:  # unset or empty both mean "use the default" (an empty STAFF_REQUIRE_OTP= must not turn 2FA off)
        return default
    return raw.lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [x.strip() for x in os.environ.get(name, default).split(",") if x.strip()]


DEBUG = env_bool("DJANGO_DEBUG", False)
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "dev-only-insecure-key"  # never used when DJANGO_DEBUG is off
    else:
        raise RuntimeError("DJANGO_SECRET_KEY is required when DJANGO_DEBUG is off.")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1" if DEBUG else "")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "staff.admin_config.StaffAdminConfig",  # django.contrib.admin with the OTP-enforcing site
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "django_otp.plugins.otp_static",
    "society",
    "events",
    "staff",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "staff.middleware.SecurityHeadersMiddleware",  # CSP, Permissions-Policy, no-store on private paths
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"  # Vercel reads this to find the entry point
ASGI_APPLICATION = None

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "society.context.site",
            ]
        },
    }
]

# ---------------------------------------------------------------- database
# Production and preview use Supabase PostgreSQL. SQLite is a local convenience only and is
# refused outside DEBUG, because the seat-allocation guarantees need PostgreSQL row locks.
_db_url = os.environ.get("DATABASE_URL", "")
# Migrations should use the direct (or session-pooler) connection, not the transaction pooler.
if "migrate" in sys.argv and os.environ.get("DATABASE_URL_MIGRATE"):
    _db_url = os.environ["DATABASE_URL_MIGRATE"]
if not _db_url:
    if not DEBUG:
        raise RuntimeError("DATABASE_URL is required when DJANGO_DEBUG is off.")
    _db_url = f"sqlite:///{BASE_DIR / 'db.sqlite3'}"

# Reuse the pooler connection between requests on a warm function instance: a fresh TLS connection per request
# is slow when the function and database are far apart. 0 (default) keeps tests and scripts closing every connection.
_conn_max_age = int(os.environ.get("DB_CONN_MAX_AGE") or 0)
DATABASES = {"default": dj_database_url.parse(_db_url, conn_max_age=_conn_max_age, conn_health_checks=_conn_max_age > 0)}
if DATABASES["default"]["ENGINE"].endswith("postgresql"):
    DATABASES["default"].setdefault("OPTIONS", {})["sslmode"] = os.environ.get("DATABASE_SSLMODE", "require")
    if os.environ.get("DATABASE_POOLER", "transaction") == "transaction":
        # Supabase transaction pooler (port 6543): no server-side cursors, no prepared statements.
        DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = True
        DATABASES["default"]["OPTIONS"]["prepare_threshold"] = None
DATABASES["default"]["ATOMIC_REQUESTS"] = False  # transactions are explicit and short

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ---------------------------------------------------------------- time
USE_TZ = True
TIME_ZONE = "UTC"  # timestamps are stored in UTC
SOCIETY_TIMEZONE = os.environ.get("SOCIETY_TIMEZONE", "UTC")  # used only to display and parse event times
LANGUAGE_CODE = "en"

# ---------------------------------------------------------------- static files
STATIC_URL = "/static/"
# Vite's hashed bundles are immutable. WhiteNoise sets this only on files that exist; a vercel.json header would also
# make a 404 for a missing asset "immutable" for a year.
WHITENOISE_IMMUTABLE_FILE_TEST = lambda path, url: url.startswith("/static/assets/")  # noqa: E731
STATIC_ROOT = BASE_DIR / "staticfiles"  # collectstatic output (generated, not tracked)
VITE_BUILD_DIR = BASE_DIR / "static_build"  # Vite output (generated, not tracked)
STATICFILES_DIRS = [BASE_DIR / "static"] + ([VITE_BUILD_DIR] if VITE_BUILD_DIR.exists() else [])
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        if DEBUG
        else "whitenoise.storage.CompressedManifestStaticFilesStorage"
    },
}
VITE_DEV_SERVER = os.environ.get("VITE_DEV_SERVER", "") if DEBUG else ""  # ignored outside DEBUG (SEC-14); # e.g. http://localhost:5173 while `npm run dev` runs

# ---------------------------------------------------------------- site and external services
PUBLIC_SITE_URL = os.environ.get("PUBLIC_SITE_URL", "http://localhost:8000").rstrip("/")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_SERVICE_ROLE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")  # server-only, never sent to the browser
SUPABASE_MEDIA_BUCKET = os.environ.get("SUPABASE_MEDIA_BUCKET", "society-media")
SUPABASE_PRIVATE_BUCKET = os.environ.get("SUPABASE_PRIVATE_BUCKET", "society-private")
# Largest video in MiB. 150 is the product limit; the Supabase Free plan caps every file at 50 MB, so set 50 there.
MEDIA_VIDEO_MAX_MIB = min(max(int(os.environ.get("MEDIA_VIDEO_MAX_MIB") or 150), 1), 150)
SUPABASE_ANON_KEY = os.environ.get("SUPABASE_ANON_KEY", "")  # public by design; optional `apikey` header for browser uploads
SUPABASE_TUS_ENDPOINT = os.environ.get("SUPABASE_TUS_ENDPOINT", "")  # override the derived signed resumable-upload URL
CRON_SECRET = os.environ.get("CRON_SECRET", "")

# Default: SMTP when a host is configured; a gitignored file folder in DEBUG (so emailed sign-in codes never reach a console or a log);
# otherwise the console backend (events mail only; staff sign-in codes refuse to use it, see staff/emailcode.py).
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND") or (
    "django.core.mail.backends.smtp.EmailBackend" if os.environ.get("EMAIL_HOST")
    else "django.core.mail.backends.filebased.EmailBackend" if DEBUG
    else "django.core.mail.backends.console.EmailBackend")
EMAIL_FILE_PATH = os.environ.get("EMAIL_FILE_PATH") or str(BASE_DIR / ".dev-mail")  # used only by the file backend
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT") or 10)  # seconds; a stuck SMTP server must not hold a request until Vercel's limit
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "events@example.invalid")

# Demo data and the "reset" button exist only when this is on (never in production).
DEMO_MODE = env_bool("DEMO_MODE", False)

# ---------------------------------------------------------------- security
if not DEBUG:
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SSL_REDIRECT", True)
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "300"))  # start low; raise to 31536000 once HTTPS is proven (SEC-14)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = int(os.environ.get("SESSION_COOKIE_AGE", str(8 * 3600)))  # staff sessions: a working day, not two weeks
LOGIN_URL = "/staff/login/"

# ---------------------------------------------------------------- events app (registration API)
# Replace the placeholders with the real list (comma separated in the environment).
DEPARTMENTS = env_list("DEPARTMENTS", "[DEPARTMENT 1],[DEPARTMENT 2],[DEPARTMENT 3]")
STAFF_REQUIRE_OTP = env_bool("STAFF_REQUIRE_OTP", not DEBUG)  # staff API refuses sessions without a verified second factor
# True only behind a proxy that overwrites client-supplied forwarding headers (Vercel does). Then the client IP is taken from
# X-Vercel-Forwarded-For, X-Real-IP, or the RIGHTMOST X-Forwarded-For entry (never the spoofable leftmost). See docs/API.md.
TRUST_X_FORWARDED_FOR = env_bool("TRUST_X_FORWARDED_FOR", False)
TICKET_RECOVERY_TTL_SECONDS = int(os.environ.get("TICKET_RECOVERY_TTL_SECONDS", "3600"))
CSRF_FAILURE_VIEW = "events.views.csrf_failure"  # JSON answer for /api/ paths

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO")},
}

# ---------------------------------------------------------------- certificates, email jobs, retention (wave 2)
SOCIETY_NAME = os.environ.get("SOCIETY_NAME", "Tech Visionary Computer Science Society")
CERT_ORGANISER_NAME = os.environ.get("CERT_ORGANISER_NAME", "[ORGANISER NAME]")
CERT_ORGANISER_ROLE = os.environ.get("CERT_ORGANISER_ROLE", "[ROLE]")
CERT_PDF_URL_TTL_SECONDS = int(os.environ.get("CERT_PDF_URL_TTL_SECONDS", "600"))
CERT_FONT_DIR = os.environ.get("CERT_FONT_DIR", str(BASE_DIR / "static" / "fonts"))
CALENDAR_DEFAULT_MINUTES = int(os.environ.get("CALENDAR_DEFAULT_MINUTES", "120"))  # events have no end time
RETENTION_DAYS = int(os.environ.get("RETENTION_DAYS", "365"))  # personal data of registrations, counted from the event start; 0 = never
ACCESSIBILITY_RETENTION_DAYS = int(os.environ.get("ACCESSIBILITY_RETENTION_DAYS", "90"))  # shorter; 0 = never
OUTBOX_BATCH_SIZE = int(os.environ.get("OUTBOX_BATCH_SIZE", "25"))
OUTBOX_TIME_BUDGET_SECONDS = int(os.environ.get("OUTBOX_TIME_BUDGET_SECONDS", "20"))  # Vercel maxDuration is 30

# ---------------------------------------------------------------- shared cache, 2FA, CSP (staff app)
# Rate limiters and login throttling need a store shared by every serverless instance: a database cache table.
# `manage.py migrate` creates it (staff/migrations/0001); `manage.py createcachetable` does the same by hand.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache",
        "TIMEOUT": 300,
        "OPTIONS": {"MAX_ENTRIES": 100_000, "CULL_FREQUENCY": 4},  # a low MAX_ENTRIES would cull live counters
    }
}
OTP_TOTP_ISSUER = "Tech Visionary CS Society"
CSP_REPORT_ONLY = env_bool("CSP_REPORT_ONLY", False)  # true for a first deployment: violations are logged by the browser, not blocked
LOGIN_THROTTLE = {  # (attempts, window seconds); a lock lasts 15 min and doubles on each repeat within 24 h, up to 24 h
    "user_ip": (5, 900), "ip": (20, 900), "otp": (6, 300),
    "email_code": (10, 900),  # code entries per account (each code also dies after STAFF_EMAIL_CODE_MAX_ATTEMPTS wrong tries)
    "email_send": (10, 3600),  # codes mailed per account per hour (protects the owner's inbox)
}

# Emailed one-time sign-in code for designated staff accounts (staff/emailcode.py, docs/STAFF-LOGIN.md).
# STAFF_EMAIL_2FA_TO is the PRIVATE destination, never shown in full and never the public contact address. EMPTY = feature off
# (everybody keeps the authenticator flow). ACCOUNTS: comma-separated usernames; empty = every superuser.
STAFF_EMAIL_2FA_TO = os.environ.get("STAFF_EMAIL_2FA_TO", "").strip()
STAFF_EMAIL_2FA_ACCOUNTS = env_list("STAFF_EMAIL_2FA_ACCOUNTS")
STAFF_EMAIL_CODE_TTL_SECONDS = int(os.environ.get("STAFF_EMAIL_CODE_TTL_SECONDS") or 300)
STAFF_EMAIL_CODE_RESEND_SECONDS = int(os.environ.get("STAFF_EMAIL_CODE_RESEND_SECONDS") or 60)
STAFF_EMAIL_CODE_MAX_ATTEMPTS = int(os.environ.get("STAFF_EMAIL_CODE_MAX_ATTEMPTS") or 5)

# ---------------------------------------------------------------- production start-up checks (SEC-14, SEC-13, SEC-22)
if os.environ.get("VERCEL_ENV") == "production" and (DEBUG or len(SECRET_KEY) < 50):
    raise RuntimeError("Production needs DJANGO_DEBUG=false and a DJANGO_SECRET_KEY of at least 50 characters.")
if os.environ.get("VERCEL_ENV") == "production" and not STAFF_REQUIRE_OTP:
    raise RuntimeError("Production must enforce staff 2FA: remove STAFF_REQUIRE_OTP or set it to true.")
if not DEBUG:
    if SUPABASE_URL and not SUPABASE_URL.startswith("https://"):
        raise RuntimeError("SUPABASE_URL must be https:// (the service-role key is sent to it).")

    def _jwt_role(token: str) -> str:
        import base64
        import json

        try:
            part = token.split(".")[1]
            return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("role", "")
        except (IndexError, ValueError):
            return ""

    if SUPABASE_ANON_KEY and (SUPABASE_ANON_KEY == SUPABASE_SERVICE_ROLE_KEY or _jwt_role(SUPABASE_ANON_KEY) == "service_role"):
        raise RuntimeError("SUPABASE_ANON_KEY holds the service-role key. Use the public anon key; the service key is server-only.")
