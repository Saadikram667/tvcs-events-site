"""Emailed one-time sign-in code for designated staff accounts (replaces the authenticator step for them).

Rules this module enforces, so views cannot forget them:
  * the code is 6 digits from `secrets`, stored only as a keyed hash (SECRET_KEY + per-row salt), compared in constant time;
  * single use: accepting a code is one conditional UPDATE (used_at), so two parallel requests cannot both succeed;
  * a new code invalidates every older one; a code dies after STAFF_EMAIL_CODE_MAX_ATTEMPTS wrong entries or at expiry;
  * the resend delay and an hourly send cap are checked here, inside `issue`, so no route can mint codes faster;
  * the code goes only to settings.STAFF_EMAIL_2FA_TO and appears nowhere else: not in a response, a log line or an audit row.
    Log lines carry the masked address and the exception CLASS name only (SMTP errors can embed the recipient address).
"""
import logging
import math
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.mail import get_connection, send_mail
from django.db import transaction
from django.db.models import F
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from .models import EmailCodeDevice, StaffLoginCode
from .ratelimit import take_slot

log = logging.getLogger("staff.auth")
SENT, WAIT, FAILED, LIMITED = "sent", "wait", "failed", "limited"
KEEP_DAYS = 1  # older code rows are deleted when a new code is issued


def destination() -> str:
    to = (getattr(settings, "STAFF_EMAIL_2FA_TO", "") or "").strip()
    return to if "@" in to else ""


def mask(addr: str) -> str:
    """owner@example.test -> o***@e***.test (enough to recognise it, not enough to use it)."""
    local, _, domain = (addr or "").partition("@")
    host, dot, tld = domain.rpartition(".")
    if not (local and domain):
        return "the configured address"
    return f"{local[0]}***@{(host or domain)[0]}***{dot}{tld}"


def applies(user) -> bool:
    """True when this account signs in with an emailed code: the feature is on AND the account is designated
    (STAFF_EMAIL_2FA_ACCOUNTS, or every superuser when that list is empty)."""
    if not destination() or not getattr(user, "is_authenticated", False):
        return False
    names = {n.casefold() for n in settings.STAFF_EMAIL_2FA_ACCOUNTS}
    return user.get_username().casefold() in names if names else bool(user.is_superuser)


def _hash(user_id, salt: str, code: str) -> str:
    return salted_hmac("staff.emailcode", f"{user_id}:{salt}:{code}", algorithm="sha256").hexdigest()


def resend_wait(user, now=None) -> int:
    """Seconds until another code may be sent (0 = now). Counts from the last send ATTEMPT, also a failed one."""
    now = now or timezone.now()
    last = StaffLoginCode.objects.filter(user=user).order_by("-created_at").values_list("last_sent_at", flat=True).first()
    if last is None:
        return 0
    return max(0, math.ceil((last + timedelta(seconds=settings.STAFF_EMAIL_CODE_RESEND_SECONDS) - now).total_seconds()))


def has_active_code(user, now=None) -> bool:
    now = now or timezone.now()
    return StaffLoginCode.objects.filter(user=user, used_at__isnull=True, expires_at__gt=now,
                                         failed_attempts__lt=settings.STAFF_EMAIL_CODE_MAX_ATTEMPTS).exists()


def _connection():
    """The console backend would print the code into the server log, so it is never used: file backend in DEBUG, refusal otherwise."""
    backend = settings.EMAIL_BACKEND
    if backend.endswith("console.EmailBackend"):
        if not settings.DEBUG:
            return None
        return get_connection("django.core.mail.backends.filebased.EmailBackend", file_path=settings.EMAIL_FILE_PATH)
    return get_connection()


def _send(to: str, code: str) -> None:
    conn = _connection()
    if conn is None:
        raise RuntimeError("email backend would print the code")
    ctx = {"code": code, "minutes": max(1, settings.STAFF_EMAIL_CODE_TTL_SECONDS // 60), "society": settings.SOCIETY_NAME, "site_url": settings.PUBLIC_SITE_URL}
    send_mail("Your staff sign-in code", render_to_string("staff/email/code.txt", ctx), settings.DEFAULT_FROM_EMAIL, [to],
              html_message=render_to_string("staff/email/code.html", ctx), connection=conn, fail_silently=False)


def issue(user) -> str:
    """Create a fresh code (invalidating older ones) and email it. Returns SENT, WAIT (resend delay), LIMITED (hourly cap) or FAILED."""
    now = timezone.now()
    to = destination()
    if not to:
        return FAILED
    if resend_wait(user, now):
        return WAIT
    if not take_slot("email_send", user.pk, *settings.LOGIN_THROTTLE["email_send"]):
        return LIMITED
    code = f"{secrets.randbelow(10 ** 6):06d}"
    salt = secrets.token_hex(8)
    with transaction.atomic():
        StaffLoginCode.objects.filter(user=user, used_at__isnull=True).update(used_at=now)  # a new code replaces the old one
        StaffLoginCode.objects.filter(user=user, created_at__lt=now - timedelta(days=KEEP_DAYS)).delete()
        row = StaffLoginCode.objects.create(user=user, code_hash=f"{salt}${_hash(user.pk, salt, code)}", created_at=now, last_sent_at=now,
                                            expires_at=now + timedelta(seconds=settings.STAFF_EMAIL_CODE_TTL_SECONDS))
    try:
        _send(to, code)
    except Exception as exc:  # noqa: BLE001 - any SMTP/template/backend failure: the code was not delivered, so it must not work
        StaffLoginCode.objects.filter(pk=row.pk).update(used_at=timezone.now())
        log.warning("auth.email_code_send_failed to=%s error=%s", mask(to), type(exc).__name__)
        return FAILED
    return SENT


def verify(user, raw) -> str:
    """Check an entered code. Returns "ok" or why not: "none", "expired", "exhausted", "wrong", "used". Only "ok" signs anyone in."""
    now = timezone.now()
    limit = settings.STAFF_EMAIL_CODE_MAX_ATTEMPTS
    row = StaffLoginCode.objects.filter(user=user, used_at__isnull=True).order_by("-created_at").first()
    code = "".join(str(raw or "").split())[:32]
    if row is None:
        return "none"
    if row.expires_at <= now:
        return "expired"
    if row.failed_attempts >= limit:
        return "exhausted"
    salt, _, digest = row.code_hash.partition("$")
    if code.isdigit() and len(code) == 6 and constant_time_compare(digest, _hash(user.pk, salt, code)):
        taken = StaffLoginCode.objects.filter(pk=row.pk, used_at__isnull=True, expires_at__gt=now, failed_attempts__lt=limit).update(used_at=now)
        return "ok" if taken == 1 else "used"
    StaffLoginCode.objects.filter(pk=row.pk).update(failed_attempts=F("failed_attempts") + 1)
    StaffLoginCode.objects.filter(pk=row.pk, failed_attempts__gte=limit, used_at__isnull=True).update(used_at=now)  # dead: request a new one
    return "wrong"


def device_for(user) -> EmailCodeDevice:
    dev, _ = EmailCodeDevice.objects.get_or_create(user=user, name="email", defaults={"confirmed": True})
    if not dev.confirmed:
        dev.confirmed = True
        dev.save(update_fields=["confirmed"])
    return dev
