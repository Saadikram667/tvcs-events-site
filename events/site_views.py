"""Plain Django views for URLs that something outside the browser app must reach: /verify/<id>/ (certificate QR),
/ticket/recover/<token>/ (emailed link) and /certificates/<id>.pdf. See docs/API.md, "Wave 2 additions"."""
import re
from urllib.parse import quote

from django.core import signing
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.views.decorators.http import require_GET

from . import pdf, services as svc, views as v
from .models import Certificate, Registration


def _no_store(resp):
    resp["Cache-Control"] = "no-store"
    resp["Referrer-Policy"] = "no-referrer"
    return resp


def _error(code, message, status):
    return _no_store(JsonResponse({"error": {"code": code, "message": message}}, status=status))


@require_GET
def verify_redirect(request, public_id):
    """The certificate QR points here. The shell reads the fragment and calls the JSON verify."""
    shown = svc.canonical_certificate_id(public_id) or re.sub(r"[^A-Za-z0-9-]", "", public_id)[:64]
    return _no_store(HttpResponseRedirect(f"/#verify={shown}"))


@require_GET
def recover_redirect(request, token):
    """Valid link: hand the signed token to the shell in the fragment (never sent to a server or in Referer)."""
    try:
        signing.loads(token, salt=svc.RECOVERY_SALT, max_age=svc.recovery_ttl())
    except signing.BadSignature:
        return _no_store(HttpResponseRedirect("/#recover=invalid"))
    return _no_store(HttpResponseRedirect(f"/#recover={quote(token, safe=':-_')}"))


def _staff_may_view_certificates(request):
    try:
        v._require_staff(request, "events.view_certificate")  # same gate as the staff API (login, second factor, permission)
        return True
    except svc.ServiceError:
        return False


@require_GET
def certificate_pdf(request, public_id):
    if not v.allow("pdf", v.throttle_ip(request) or "unknown"):
        resp = _error("rate_limited", "Too many attempts. Wait a few minutes and try again.", 429)
        resp["Retry-After"] = "600"
        return resp
    cid = svc.canonical_certificate_id(public_id)
    if not cid or not (pdf.signature_ok(request.GET.get("s", ""), cid) or _staff_may_view_certificates(request)):
        return _error("pdf_link_invalid", "This download link is invalid or has expired. Open the certificate page and try again.", 403)
    cert = Certificate.objects.select_related("registration__event").filter(public_id=cid, revoked_at__isnull=True).exclude(
        registration__status=Registration.CANCELLED).first()
    if not cert:
        return _error("certificate_not_found", "Certificate not found.", 404)
    resp = HttpResponse(pdf.certificate_pdf(cert), content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="certificate-{cid}.pdf"'
    return _no_store(resp)
