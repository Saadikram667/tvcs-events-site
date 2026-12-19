"""Scheduled jobs under /cron/. Vercel Cron sends GET with `Authorization: Bearer $CRON_SECRET`; POST is accepted too.

Never public: an empty CRON_SECRET disables every job (503), a wrong or missing one is 401. The secret is compared
in constant time and never logged. Each job is bounded (batch size, time budget) and safe to run twice.
"""
import functools
import hmac
import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import CharField, Value
from django.db.models.functions import Cast, Concat
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from . import mailer, services as svc
from .models import EventIdea, OutboxMessage, Registration

log = logging.getLogger("events.cron")
RETENTION_BATCH = 5000


def cron_view(fn):
    @csrf_exempt
    @require_http_methods(["GET", "POST"])
    @functools.wraps(fn)
    def wrapper(request):
        secret = settings.CRON_SECRET
        if not secret:
            resp = JsonResponse({"error": {"code": "cron_not_configured", "message": "CRON_SECRET is not set."}}, status=503)
        elif not hmac.compare_digest(request.headers.get("Authorization", "").encode(), f"Bearer {secret}".encode()):
            resp = JsonResponse({"error": {"code": "cron_unauthorized", "message": "Unauthorized."}}, status=401)
        else:
            try:
                resp = JsonResponse({"ok": True, **fn()})
            except Exception as exc:  # noqa: BLE001
                log.error("cron job %s failed: %s", fn.__name__, type(exc).__name__)
                resp = JsonResponse({"ok": False, "error": {"code": "cron_failed", "message": type(exc).__name__}}, status=500)
        resp["Cache-Control"] = "no-store"
        resp["X-Robots-Tag"] = "noindex"
        return resp

    return wrapper


# --------------------------------------------------------------------------- jobs


def queue_reminders(now=None):
    """One reminder per confirmed registration for events starting within the next 24 hours (dedupe key = registration)."""
    now = now or timezone.now()
    regs = list(Registration.objects.filter(
        status=Registration.CONFIRMED, deleted_at__isnull=True, event__published=True,
        event__starts_at__gt=now, event__starts_at__lte=now + timedelta(hours=24)).exclude(email="").select_related("event"))
    keys = {f"reminder:{r.public_id}": r for r in regs}
    have = set(OutboxMessage.objects.filter(dedupe_key__in=keys).values_list("dedupe_key", flat=True))
    for key, r in keys.items():
        if key not in have:
            svc.queue_email(OutboxMessage.REMINDER, r.email, {"registration_id": r.pk, "event_id": r.event_id, "event_name": r.event.name,
                                                              "starts_at": svc.iso(r.event.starts_at)}, key, now)
    return {"queued": len(keys) - len(have), "already_queued": len(have)}


def run_retention(now=None):
    """Anonymise personal data after RETENTION_DAYS (accessibility needs after the shorter ACCESSIBILITY_RETENTION_DAYS),
    counted from the event start. Rows stay (counts, check-in, feedback and certificates keep working). A registration that
    holds a certificate keeps its full name so the certificate stays verifiable and downloadable; everything else is wiped.
    0 disables a rule. Bounded per run; the next run continues."""
    now = now or timezone.now()
    out = {"accessibility_cleared": 0, "anonymised": 0, "outbox_deleted": 0, "ideas_anonymised": 0}
    with transaction.atomic():
        if settings.ACCESSIBILITY_RETENTION_DAYS > 0:
            ids = list(Registration.objects.filter(event__starts_at__lt=now - timedelta(days=settings.ACCESSIBILITY_RETENTION_DAYS))
                       .exclude(accessibility_needs="").values_list("pk", flat=True)[:RETENTION_BATCH])
            out["accessibility_cleared"] = Registration.objects.filter(pk__in=ids).update(accessibility_needs="")
        if settings.RETENTION_DAYS > 0:
            cutoff = now - timedelta(days=settings.RETENTION_DAYS)
            ids = list(Registration.objects.filter(event__starts_at__lt=cutoff).exclude(student_id_normalized__startswith="ANON-")
                       .values_list("pk", flat=True)[:RETENTION_BATCH])  # "not wiped yet": walk-ins added without an email count too
            pk_text = Cast("pk", CharField())
            wipe = dict(email="", father_name="", accessibility_needs="", photo_consent=False, request_fingerprint="", idempotency_key=None,
                        student_id_normalized=Concat(Value("ANON-"), pk_text), student_id_display=Concat(Value("ANON-"), pk_text),
                        ticket_token_hash=Concat(Value("anon-"), pk_text))  # not a SHA-256: the old ticket can never match again
            keep_name = Registration.objects.filter(pk__in=ids, certificate__isnull=False).update(**wipe)
            dropped_name = Registration.objects.filter(pk__in=ids, certificate__isnull=True).update(full_name="Removed", **wipe)
            out["anonymised"] = keep_name + dropped_name
            out["outbox_deleted"] = OutboxMessage.objects.filter(created_at__lt=cutoff).delete()[0]  # rows hold the recipient address
            idea_ids = list(EventIdea.objects.filter(created_at__lt=cutoff).exclude(name="", email="", fingerprint="").values_list("pk", flat=True)[:RETENTION_BATCH])
            out["ideas_anonymised"] = EventIdea.objects.filter(pk__in=idea_ids).update(name="", email="", fingerprint="")  # the idea text stays
        if any(out.values()):
            svc.audit(None, "retention.run", "", out, None, now)
    return out


# --------------------------------------------------------------------------- views


@cron_view
def outbox():
    return mailer.drain()


@cron_view
def reminders():
    return queue_reminders()


@cron_view
def retention():
    return run_retention()


@cron_view
def daily():
    """Hobby plans allow one cron per day: reminders, then retention, then send whatever is queued. Each step is isolated."""
    out = {}
    for name, job in (("reminders", queue_reminders), ("retention", run_retention), ("outbox", mailer.drain)):
        try:
            out[name] = job()
        except Exception as exc:  # noqa: BLE001
            log.error("daily step %s failed: %s", name, type(exc).__name__)
            out[name] = {"error": type(exc).__name__}
    return out
