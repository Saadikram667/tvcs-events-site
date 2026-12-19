"""CSP and other response headers, in one small middleware.

script-src allows 'self' plus the sha256 of every inline <script> found in templates/ (read from the
template text when the process starts, so the hash cannot drift from base.html; tests/staff/test_headers.py
also compares against a rendered page). style-src keeps 'unsafe-inline' because the prototype markup and
script use style="" attributes and el.style; remove it once those move to classes."""
import base64
import hashlib
import re
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings
from django.http import JsonResponse

_INLINE = re.compile(r"<script(?![^>]*\bsrc\s*=)[^>]*>(.*?)</script>", re.S | re.I)
PRIVATE_PREFIXES = ("/staff/", "/api/", "/django-admin/", "/cron/")
CAMERA_PAGES = ("/staff/checkin/",)  # the QR scanner is the only page that may use the camera


def inline_script_hashes(root: Path | None = None) -> list[str]:
    root = root or Path(settings.BASE_DIR) / "templates"
    found = []
    for f in sorted(root.rglob("*.html")):
        for body in _INLINE.findall(f.read_text(encoding="utf-8")):
            if body.strip():
                found.append("'sha256-" + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() + "'")
    return list(dict.fromkeys(found))


def _origin(url: str) -> str:
    u = urlparse(url or "")
    return f"{u.scheme}://{u.netloc}" if u.scheme and u.netloc else ""


def build_csp(hashes: list[str]) -> str:
    supabase = _origin(settings.SUPABASE_URL)
    storage = ""
    if settings.SUPABASE_URL or settings.SUPABASE_TUS_ENDPOINT:
        from society.storage import tus_endpoint

        storage = _origin(tus_endpoint())
    dev = _origin(settings.VITE_DEV_SERVER) if settings.DEBUG else ""
    dev_ws = dev.replace("http", "ws", 1) if dev else ""

    def src(*parts):
        return " ".join(p for p in parts if p)

    directives = {
        "default-src": "'self'",
        "script-src": src("'self'", *hashes, dev),
        "style-src": src("'self'", "'unsafe-inline'", dev),
        "font-src": src("'self'", dev),
        "img-src": src("'self'", "data:", "blob:", supabase, dev),
        "media-src": src("'self'", "blob:", supabase),
        "connect-src": src("'self'", supabase, storage, dev, dev_ws),
        "worker-src": "'self' blob:",
        "object-src": "'none'",
        "base-uri": "'self'",
        "form-action": "'self'",
        "frame-ancestors": "'none'",
    }
    out = "; ".join(f"{k} {v}" for k, v in directives.items())
    return out if settings.DEBUG else out + "; upgrade-insecure-requests"


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.hashes = inline_script_hashes()

    def __call__(self, request):
        response = self.get_response(request)
        if response.status_code == 405 and request.path.startswith("/api/") and not response.headers.get("Content-Type", "").startswith("application/json"):
            old = response
            allow = response.headers.get("Allow")  # Django's bare 405 is an empty HTML page; the API answers in JSON everywhere
            response = JsonResponse({"error": {"code": "method_not_allowed", "message": "This endpoint does not accept that method."}}, status=405)
            if allow:
                response.headers["Allow"] = allow
            for h in ("X-Frame-Options", "Vary"):  # keep what the inner layers added
                if old.headers.get(h):
                    response.headers[h] = old.headers[h]
        if response.headers.get("Content-Type", "").startswith("text/html"):
            name = "Content-Security-Policy-Report-Only" if getattr(settings, "CSP_REPORT_ONLY", False) else "Content-Security-Policy"
            response.headers.setdefault(name, build_csp(self.hashes))
        camera = "(self)" if request.path.startswith(CAMERA_PAGES) else "()"
        response.headers.setdefault("Permissions-Policy", f"camera={camera}, microphone=(), geolocation=(), payment=(), usb=()")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        if request.path.startswith(PRIVATE_PREFIXES) and "Cache-Control" not in response.headers:
            response.headers["Cache-Control"] = "no-store"
        return response
