"""Outbox sender. Renders text+HTML emails and drains OutboxMessage rows. Called by /cron/outbox/ (events/cron.py).

Delivery semantics (at-least-once, documented, bounded):
  * claim: in one short transaction, rows that are due are locked with select_for_update(skip_locked=True),
    `attempts` is incremented and `available_at` is pushed LEASE_SECONDS ahead (a lease), then the transaction
    commits. Other drains skip leased rows, so two concurrent drains never pick the same message.
  * send happens OUTSIDE the transaction (no lock held while talking to SMTP), then the row is marked.
  * sent -> status "sent". Error -> status "failed" with last_error and exponential backoff (2, 4, 8, 16 minutes).
    A message is tried at most MAX_ATTEMPTS times; after that it stays "failed" and is never picked again
    (status "failed" with attempts < MAX means "will retry at available_at"; "queued" means "never attempted").
  * Duplicate window: if the process dies after the SMTP server accepted a message but before the row was
    marked, the lease expires after LEASE_SECONDS and the message is sent once more. That is the only case,
    and it needs a crash inside that window. Nothing else sends twice.
  * Logs carry message id, kind and exception class only: no addresses, tokens or credentials.
"""
import logging
import time
from datetime import timedelta
from email.mime.image import MIMEImage

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.db import transaction
from django.db.models import F
from django.template.loader import render_to_string
from django.utils import timezone

from . import presenters, services as svc
from .models import OutboxMessage, Registration

log = logging.getLogger("events.mailer")
MAX_ATTEMPTS = 5
LEASE_SECONDS = 300


class Skip(Exception):
    """The message can never be sent (registration gone or cancelled). Terminal, not retried."""


def _when(event):
    d = event.starts_at.astimezone(svc.society_tz())
    return f"{d:%A} {d.day} {d:%B %Y}, {d:%H:%M} ({d.tzname()})"


def _subject(text):
    return " ".join(str(text).split())[:150]  # one line: no header injection through an event name


def build_message(msg):
    """Returns an EmailMultiAlternatives for an OutboxMessage. Raises Skip when it is no longer deliverable."""
    p = msg.payload or {}
    reg = Registration.objects.select_related("event").filter(pk=p.get("registration_id")).first()
    if not reg or reg.status == Registration.CANCELLED:
        raise Skip("registration gone or cancelled")
    ev = reg.event
    ctx = {"name": reg.full_name, "event": ev, "when": _when(ev), "society": settings.SOCIETY_NAME, "site_url": settings.PUBLIC_SITE_URL,
           "waitlisted": reg.status == Registration.WAITLISTED, "calendar": presenters.calendar_dict(ev)}
    qr = None
    if msg.kind == OutboxMessage.RECOVERY:
        ctx.update(link=svc.build_recovery_link(reg.pk), minutes=svc.recovery_ttl() // 60)  # fresh link: it may be sent hours after queuing
        subject = "Your ticket link"
    elif msg.kind == OutboxMessage.CERT_LINK:
        raise Skip("certificates are downloaded on the site, not emailed")  # rows queued before that change
    else:
        if msg.kind == OutboxMessage.REMINDER and reg.status != Registration.CONFIRMED:
            raise Skip("not confirmed")
        if reg.status == Registration.CONFIRMED:
            ctx["token"] = svc.ticket_token_for(reg)
            ctx["ticket_link"] = svc.build_ticket_link(reg.pk)
            qr = svc.qr_png(ctx["token"])
        if msg.kind == OutboxMessage.TICKET:
            subject = f"You are on the waitlist for {ev.name}" if ctx["waitlisted"] else f"Your ticket for {ev.name}"
        elif msg.kind == OutboxMessage.PROMOTION:
            subject = f"A seat opened up for {ev.name}"
        else:
            subject = f"Reminder: {ev.name} is coming up"
    ctx["has_qr"] = qr is not None
    text = render_to_string(f"email/{msg.kind}.txt", ctx)
    html = render_to_string(f"email/{msg.kind}.html", ctx)
    mail = EmailMultiAlternatives(_subject(subject), text, settings.DEFAULT_FROM_EMAIL, [msg.to_email])
    mail.attach_alternative(html, "text/html")
    if qr:
        mail.mixed_subtype = "related"  # the HTML part references the image as cid:ticket-qr
        img = MIMEImage(qr, "png")
        img.add_header("Content-ID", "<ticket-qr>")
        img.add_header("Content-Disposition", "attachment", filename="ticket-qr.png")  # still shown in the body through its Content-ID, and now saveable as a file
        mail.attach(img)
    return mail


def _deliver(mail, connection):
    """The one place that talks to the mail server (tests replace it)."""
    mail.connection = connection
    return mail.send(fail_silently=False)


def send_soon():
    """Best effort, right after a request queued mail: try to send now so a ticket link does not wait for the daily cron.
    The cron stays the retry path. Skipped on the console and dummy backends, which print or discard mail and would
    mark the row "sent" although nobody got anything. Never raises: the request that queued the mail must not fail on SMTP."""
    if settings.EMAIL_BACKEND.endswith(("console.EmailBackend", "dummy.EmailBackend")):
        return
    try:
        drain(limit=3, budget_seconds=8, chunk=3, recent=120)  # only mail this request just queued; the daily cron clears any backlog
    except Exception as exc:  # noqa: BLE001
        log.warning("send_soon failed: %s", type(exc).__name__)


def claim(limit, now=None, recent=None):
    """Lease up to `limit` due messages (see module docstring). Returns the claimed ids.
    `recent` (seconds) keeps only messages queued that recently, so send_soon sends the mail its own request queued
    and does not spend its turn on an old backlog."""
    now = now or timezone.now()
    with transaction.atomic():
        OutboxMessage.objects.filter(status=OutboxMessage.QUEUED, attempts__gte=MAX_ATTEMPTS, available_at__lte=now).update(
            status=OutboxMessage.FAILED, last_error="Gave up: the sender stopped before finishing this message several times.")
        due = OutboxMessage.objects.select_for_update(skip_locked=True).filter(
            status__in=[OutboxMessage.QUEUED, OutboxMessage.FAILED], available_at__lte=now, attempts__lt=MAX_ATTEMPTS)
        if recent:
            due = due.filter(created_at__gte=now - timedelta(seconds=recent))
        ids = list(due.order_by("available_at", "id").values_list("pk", flat=True)[:limit])
        # the select above locked the rows; bump attempts and lease them before the lock is released
        OutboxMessage.objects.filter(pk__in=ids).update(attempts=F("attempts") + 1, available_at=now + timedelta(seconds=LEASE_SECONDS))
    return ids


def _finish(pk, ok, error="", now=None):
    now = now or timezone.now()
    row = OutboxMessage.objects.filter(pk=pk).first()
    if not row:
        return
    if ok:
        OutboxMessage.objects.filter(pk=pk).update(status=OutboxMessage.SENT, last_error="")
    elif error.startswith("Skip:"):
        OutboxMessage.objects.filter(pk=pk).update(status=OutboxMessage.FAILED, last_error=error[:500], attempts=MAX_ATTEMPTS)
    else:
        OutboxMessage.objects.filter(pk=pk).update(status=OutboxMessage.FAILED, last_error=error[:500],
                                                   available_at=now + timedelta(minutes=2 ** row.attempts))


def drain(limit=None, budget_seconds=None, chunk=5, recent=None):
    """Send due messages. Bounded by `limit` messages and `budget_seconds`. Returns counts."""
    limit = settings.OUTBOX_BATCH_SIZE if limit is None else limit
    deadline = time.monotonic() + (settings.OUTBOX_TIME_BUDGET_SECONDS if budget_seconds is None else budget_seconds)
    result = {"sent": 0, "failed": 0, "skipped": 0}
    connection = get_connection()
    done = 0
    try:
        while done < limit and time.monotonic() < deadline:
            ids = claim(min(chunk, limit - done), recent=recent)
            if not ids:
                break
            for pk in ids:
                done += 1
                msg = OutboxMessage.objects.get(pk=pk)
                try:
                    _deliver(build_message(msg), connection)
                except Skip as exc:
                    _finish(pk, False, f"Skip: {exc}")
                    result["skipped"] += 1
                except Exception as exc:  # noqa: BLE001 - anything from SMTP or rendering must not stop the batch
                    log.warning("outbox %s (%s) failed: %s", pk, msg.kind, type(exc).__name__)
                    _finish(pk, False, f"{type(exc).__name__}: {exc}")
                    result["failed"] += 1
                else:
                    _finish(pk, True)
                    result["sent"] += 1
                if time.monotonic() >= deadline:
                    break
    finally:
        try:
            connection.close()
        except Exception:  # noqa: BLE001
            pass
    return result
