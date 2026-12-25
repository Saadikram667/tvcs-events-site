"""Domain rules. Plain functions, short transactions, nothing slow inside them (no email, no PDF).

Every function that depends on the clock takes `now` so tests (and the HTTP layer) use the SERVER
clock, never anything the browser sends. Staff actions take `actor` and `ip` and write an AuditLog row.

Ticket token design (deviation from "raw token returned once", deliberate): the token is derived as
HMAC-SHA256(SECRET_KEY, registration.public_id). Only its SHA-256 is stored, so a database leak does not
reveal tickets, yet an idempotent replay, the recovery page and the ticket email can show the same
ticket without storing it. Rotating SECRET_KEY stops tickets being re-displayed (check-in and feedback
still work for tickets already in students' hands, because they compare against the stored hash).
"""
import base64
import hashlib
import hmac
import io
import re
import secrets
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import qrcode
from django.conf import settings
from django.core import signing
from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Q
from django.utils import timezone

from .models import AuditLog, Certificate, Event, EventIdea, Feedback, OutboxMessage, Registration

# --------------------------------------------------------------------------- errors


class ServiceError(Exception):
    """A rule was broken. `code` is stable for the frontend; `message` is student-facing text."""

    def __init__(self, code, message, *, status=400, fields=None, **extra):
        super().__init__(message)
        self.code, self.message, self.status, self.fields, self.extra = code, message, status, fields or {}, extra


def server_now():
    return timezone.now()


def society_tz():
    return ZoneInfo(settings.SOCIETY_TIMEZONE)


def iso(dt):
    return dt.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S.%fZ") if dt else None


# --------------------------------------------------------------------------- text normalisation

_DASHES = {c: "-" for c in [*range(0x2010, 0x2016), 0x2212]}
_NAME_EXTRA = set(" .'’-")
SID_RE = re.compile(r"^[A-Z0-9]{3,20}$")  # after normalize_student_id: no dashes or spaces are left
# Starts with a letter or digit, then letters, digits and . % + ' - _; a dotted domain; a TLD of 2+ letters. Unicode letters are allowed.
# Refuses things like "<script>@x.yz", "=cmd@x.yz" and "a@b.c" that the old "anything@anything.anything" check let through.
MAIL_RE = re.compile(r"^(?=[^@]{1,64}@)[^\W_][\w.%+'-]*@(?:[^\W_](?:[\w-]*[^\W_])?\.)+[^\W\d_]{2,}\Z")  # local part <= 64; no domain label starts or ends with "-"
KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
DEFAULT_DEPARTMENTS = ["[DEPARTMENT 1]", "[DEPARTMENT 2]", "[DEPARTMENT 3]"]
# The same words whether or not the email matches, so this answer never tells a stranger which email an ID was registered with.
# Student IDs are not secret and there is no email check yet, so someone could register another student's ID: the real
# student is told what to do, and an organiser can cancel that registration (Admin > Registrations) to release the seat.
DUPLICATE_MSG = ("This Student ID/ARN number is already registered for this event. If it is yours, use Find my ticket with the email "
                 "you registered with. If you did not register it, ask the organisers to release it, then register again.")


def departments():
    from society.content import department_list  # the list saved in Admin > Content wins over the DEPARTMENTS setting

    return department_list() or list(getattr(settings, "DEPARTMENTS", DEFAULT_DEPARTMENTS))


def _strip_invisible(s):
    return "".join(c for c in s if unicodedata.category(c) not in ("Cc", "Cf"))


def clean_text(value):
    """NFKC, tabs/newlines to spaces, invisible/bidi characters removed, spaces collapsed."""
    s = unicodedata.normalize("NFKC", "" if value is None else str(value))
    s = re.sub(r"[\t\n\r  ]+", " ", s)
    return re.sub(r"\s+", " ", _strip_invisible(s)).strip()


def normalize_student_id(value):
    """Case, spaces, dashes of every kind and invisible characters are ignored, so 'CS-123', 'CS 123' and 'cs123' are one
    student (one seat per student). Not truncated: too long fails validation."""
    s = _strip_invisible(unicodedata.normalize("NFKC", "" if value is None else str(value)))
    s = "".join(c for c in s if not c.isspace()).translate(_DASHES).replace("-", "")
    return s.upper() if s.isascii() else ""  # non-ASCII (ß, ı, ligatures...) would upper-case into other letters; "" fails SID_RE


def to_int(value):
    """A plain non-negative int that fits a database integer, from an int or ASCII digits; anything else is None.
    (str.isdigit() accepts characters like '²' that int() rejects, and bool is an int.)"""
    if isinstance(value, bool):
        return None
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 10:
        value = int(value)
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 2_147_483_647 else None


def normalize_token(value):
    return re.sub(r"[^A-Z0-9]", "", ("" if value is None else str(value))[:80].upper())


def hash_token(value):
    return hashlib.sha256(normalize_token(value).encode()).hexdigest()


# --------------------------------------------------------------------------- validators


def valid_name(s):
    return (
        2 <= len(s) <= 80
        and unicodedata.category(s[0])[0] in "LM"
        and all(unicodedata.category(c)[0] in "LM" or c in _NAME_EXTRA for c in s)
    )


def validate_registration(data):
    """Returns cleaned values, or raises ServiceError('validation') with every field message.
    The first message (prototype order) is also the top-level message."""
    d = data if isinstance(data, dict) else {}
    errors, out = {}, {}

    def bad(field, msg):
        errors.setdefault(field, msg)

    def text(field):
        """A text field must arrive as a string: true, 5 or ["a"] used to be stored as "True", "5" and "['a']"."""
        v = d.get(field)
        if v is not None and not isinstance(v, str):
            bad(field, "Send this field as text.")
            return ""
        return v

    name, father = clean_text(text("full_name")), clean_text(text("father_name"))
    for field, val, label in (("full_name", name, "name"), ("father_name", father, "father's name")):
        if not val:
            bad(field, "Enter your full name." if field == "full_name" else "Enter your father's name.")
        elif not valid_name(val):
            bad(field, f"Use letters only in your {label} (2 to 80 characters). Spaces, dots, apostrophes and dashes are fine.")
    email = clean_text(text("email")).lower()
    if not email:
        bad("email", "Enter your email address.")
    elif len(email) > 254 or not MAIL_RE.match(email):
        bad("email", "Enter a valid email address, for example you@college.edu.")
    sid = normalize_student_id(text("student_id"))
    if not sid:
        bad("student_id", "Enter your Student ID/ARN number.")
    elif not SID_RE.match(sid):
        bad("student_id", "Student ID/ARN number should be 3 to 20 letters, numbers or dashes, like CS-12345.")
    dept = clean_text(text("department"))
    if not dept or dept not in departments():
        bad("department", "Choose your department from the list.")
    sem_raw = d.get("semester")
    sem_raw = str(sem_raw).strip() if sem_raw is not None and not isinstance(sem_raw, bool) else ""
    if not sem_raw:
        bad("semester", "Enter your semester.")
    elif not (sem_raw.isascii() and re.fullmatch(r"\d{1,2}", sem_raw) and 1 <= int(sem_raw) <= 12):
        bad("semester", "Enter your semester as a number from 1 to 12.")
    access = clean_text(text("accessibility_needs"))
    if len(access) > 200:
        bad("accessibility_needs", "Keep accessibility notes to 200 characters.")
    if d.get("consent") is not True:
        bad("consent", "Please tick the consent box to register.")
    if d.get("photo_consent") is not None and not isinstance(d.get("photo_consent"), bool):
        bad("photo_consent", "Photo consent must be true or false.")  # "true" or 1 used to be silently read as false
    if errors:
        raise ServiceError("validation", next(iter(errors.values())), fields=errors)
    out.update(
        full_name=name, father_name=father, email=email, student_id_normalized=sid, student_id_display=clean_text(d.get("student_id"))[:40],
        department=dept, semester=int(sem_raw), accessibility_needs=access, photo_consent=d.get("photo_consent") is True,
    )
    return out


# --------------------------------------------------------------------------- tokens, ids, QR

_B32 = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _groups(chars, n=4):
    return "-".join(chars[i : i + n] for i in range(0, len(chars), n))


def ticket_token_for(registration):
    """Derived, 100 bits, shown as TKT-XXXX-XXXX-XXXX-XXXX-XXXX."""
    digest = hmac.new(settings.SECRET_KEY.encode(), b"ticket:" + registration.public_id.bytes, hashlib.sha256).digest()
    return "TKT-" + _groups("".join(_B32[b & 31] for b in digest[:20]))


def new_certificate_id():
    """Random, 140 bits (28 symbols), unrelated to the ticket token."""
    return "CERT-" + _groups("".join(secrets.choice(_B32) for _ in range(28)))


def canonical_certificate_id(raw):
    s = re.sub(r"[^A-Z0-9]", "", ("" if raw is None else str(raw))[:80].upper())
    return "CERT-" + _groups(s[4:]) if s.startswith("CERT") and len(s) == 32 else None


def qr_png(data):
    buf = io.BytesIO()
    qrcode.make(data, box_size=8, border=2).save(buf, format="PNG")
    return buf.getvalue()


def qr_data_uri(data):
    return "data:image/png;base64," + base64.b64encode(qr_png(data)).decode()


# --------------------------------------------------------------------------- audit and outbox


def audit(actor, action, obj="", detail=None, ip=None, now=None):
    return AuditLog.objects.create(
        actor=actor if getattr(actor, "pk", None) else None, action=action, object=str(obj)[:120],
        detail=detail or {}, ip=ip, at=now or server_now(),
    )


def queue_email(kind, to_email, payload, dedupe_key, now=None):
    return OutboxMessage.objects.get_or_create(
        dedupe_key=dedupe_key[:120],
        defaults={"kind": kind, "to_email": to_email, "payload": payload, "available_at": now or server_now()},
    )[0]


def claim_outbox_batch(limit=20, now=None):
    """For the cron sender (next stage): call inside transaction.atomic(); rows stay locked until it ends."""
    now = now or server_now()
    return list(
        OutboxMessage.objects.select_for_update(skip_locked=True)
        .filter(status__in=[OutboxMessage.QUEUED, OutboxMessage.FAILED], available_at__lte=now, attempts__lt=5)
        .order_by("available_at")[:limit]
    )


def mark_outbox_sent(msg):
    msg.status, msg.attempts = OutboxMessage.SENT, msg.attempts + 1
    msg.save(update_fields=["status", "attempts"])


def mark_outbox_failed(msg, error, now=None):
    msg.status, msg.attempts, msg.last_error = OutboxMessage.FAILED, msg.attempts + 1, str(error)[:2000]
    msg.available_at = (now or server_now()) + timedelta(minutes=2 ** min(msg.attempts, 8))  # exponential backoff
    msg.save(update_fields=["status", "attempts", "last_error", "available_at"])


# --------------------------------------------------------------------------- events


def open_seats(event, taken, waiting):
    """Seats a new registration can have. One is held for each waiting student, so a freed seat is staff's to give, not the next visitor's."""
    return max(0, event.capacity - taken - waiting)


def event_state(event, taken, now, waiting=0):
    """full: no open seat but the waitlist has room. sold: the waitlist is full too."""
    if not event.registration_enabled:
        return "off"  # the event stays listed, but there is no online registration for it
    if now < event.registration_opens_at:
        return "soon"
    if now >= event.registration_cutoff:
        return "closed"
    if open_seats(event, taken, waiting):
        return "open"
    return "full" if waiting < event.waitlist_capacity else "sold"


def with_counts(qs):
    return qs.select_related("cover").annotate(
        seats_taken=Count("registrations", filter=Q(registrations__status=Registration.CONFIRMED)),
        waitlist_count=Count("registrations", filter=Q(registrations__status=Registration.WAITLISTED)),
        checked_in_count=Count("registrations", filter=Q(registrations__checked_in_at__isnull=False)),
    )


def _parse_dt(value, field):
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).strip())
        except ValueError:
            raise ServiceError("validation", f"{field}: use a date like 2026-12-31T18:00.", fields={field: "Invalid date."})
    return dt.replace(tzinfo=society_tz()) if dt.tzinfo is None else dt


def _int_field(d, key, lo, hi, default=None):
    if key not in d:
        return default
    v = d[key]
    if isinstance(v, str) and re.fullmatch(r"-?[0-9]{1,9}", v.strip()):
        v = int(v.strip())
    if isinstance(v, bool) or not isinstance(v, int):
        raise ServiceError("validation", f"{key} must be a whole number.", fields={key: "Whole number required."})
    if not lo <= v <= hi:
        raise ServiceError("validation", f"{key} must be between {lo} and {hi}.", fields={key: f"Between {lo} and {hi}."})
    return v


def _clean_event_data(d, instance=None):
    if not isinstance(d, dict):
        raise ServiceError("validation", "Send a JSON object.")
    out = {}
    for key, limit in (("name", 100), ("category", 60), ("venue", 100)):
        if key in d or instance is None:
            v = clean_text(d.get(key))
            if not v or len(v) > limit:
                raise ServiceError("validation", f"{key} is required (up to {limit} characters).", fields={key: "Required."})
            out[key] = v
    if "about" in d:
        out["about"] = clean_text(d["about"])
        if len(out["about"]) > 600:
            raise ServiceError("validation", "about is limited to 600 characters.", fields={"about": "Too long."})
    if "video_url" in d:
        v = str(d["video_url"] or "").strip()
        if v and not re.match(r"^https?://\S+$", v):
            raise ServiceError("validation", "video_url must be an http(s) link.", fields={"video_url": "Invalid link."})
        out["video_url"] = v[:500]
    for key in ("starts_at", "registration_opens_at", "registration_closes_at"):
        if key in d or instance is None:
            if key not in d:
                raise ServiceError("validation", f"{key} is required.", fields={key: "Required."})
            out[key] = _parse_dt(d[key], key)
    for key, lo, hi, default in (("capacity", 1, 5000, None), ("waitlist_capacity", 0, 5000, 10), ("theme", -1, 7, -1),
                                 ("check_in_opens_minutes_before", 0, 10080, 60), ("check_in_closes_minutes_after", 0, 10080, 240)):
        v = _int_field(d, key, lo, hi, default if instance is None else None)
        if v is None and key == "capacity" and instance is None:
            raise ServiceError("validation", "capacity is required.", fields={"capacity": "Required."})
        if v is not None:
            out[key] = v
    for key in ("cover_focus_x", "cover_focus_y"):
        v = _int_field(d, key, 0, 100)
        if v is not None:
            out[key] = v
    if "cover_id" in d:
        cid = d["cover_id"]
        if cid is None:
            out["cover"] = None
        else:
            from society.models import MediaAsset

            n = to_int(cid)
            asset = MediaAsset.objects.filter(pk=n, status="ready", kind="image", category="cover").first() if n else None
            if asset is None:
                raise ServiceError("validation", "Upload the cover picture again.", fields={"cover_id": "Not a ready cover picture."})
            out["cover"] = asset
    for key in ("published", "requires_checkin", "requires_feedback", "registration_enabled", "feedback_enabled", "certificates_enabled"):
        if key in d:
            if not isinstance(d[key], bool):
                raise ServiceError("validation", f"{key} must be true or false.", fields={key: "Boolean required."})
            out[key] = d[key]
    return out


def _check_times(o, c, s):
    if not (o < c <= s):
        raise ServiceError("validation", "Opening must come before closing, and closing before the event date.",
                           fields={"registration_opens_at": "Must be before closing.", "registration_closes_at": "Must be on or before the event start."})


def create_event(data, actor=None, ip=None, now=None):
    vals = _clean_event_data(data)
    _check_times(vals["registration_opens_at"], vals["registration_closes_at"], vals["starts_at"])
    with transaction.atomic():
        ev = Event.objects.create(**vals)
        audit(actor, "event.create", ev.pk, {"name": ev.name}, ip, now)
    return ev


def update_event(event_id, data, actor=None, ip=None, now=None):
    """Lowering capacity or the waitlist size never removes anyone. Raising capacity moves nobody up: staff do that (promote_registration)."""
    vals = _clean_event_data(data, instance=True)
    with transaction.atomic():
        ev = Event.objects.select_for_update().filter(pk=event_id).first()
        if not ev:
            raise ServiceError("event_not_found", "Event not found.", status=404)
        merged = {k: vals.get(k, getattr(ev, k)) for k in ("registration_opens_at", "registration_closes_at", "starts_at")}
        _check_times(merged["registration_opens_at"], merged["registration_closes_at"], merged["starts_at"])
        changed = {k: [str(getattr(ev, k)), str(v)] for k, v in vals.items() if getattr(ev, k) != v}
        old_cover = ev.cover
        for k, v in vals.items():
            setattr(ev, k, v)
        ev.save()
        if old_cover is not None and ev.cover_id != old_cover.pk:
            _discard_cover(old_cover)
        if changed:
            audit(actor, "event.update", ev.pk, {"changed": changed}, ip, now)
    return ev


def _discard_cover(asset):
    """Remove a cover picture nobody uses any more; the MediaAsset pre_delete receiver deletes the stored file."""
    from society.models import MediaAsset

    asset = MediaAsset.objects.filter(pk=asset.pk, category="cover").first()  # may already be gone with its event
    if asset is not None and not Event.objects.filter(cover=asset).exists():
        asset.delete()


def delete_event(event_id, actor=None, ip=None, now=None):
    with transaction.atomic():
        ev = Event.objects.filter(pk=event_id).first()
        if not ev:
            raise ServiceError("event_not_found", "Event not found.", status=404)
        audit(actor, "event.delete", ev.pk, {"name": ev.name, "registrations": ev.registrations.count()}, ip, now)
        cover = ev.cover
        ev.delete()  # cascades registrations, feedback, certificates
        if cover is not None:
            _discard_cover(cover)


# --------------------------------------------------------------------------- registration


def _fingerprint(event_id, c):
    return hashlib.sha256(f"{event_id}|{c['student_id_normalized']}|{c['email']}".encode()).hexdigest()


def promote_registration(registration_id, actor=None, ip=None, now=None):
    """Staff moves one waitlisted student onto the list and queues the "a seat opened" email. Nobody moves up by themselves.
    Needs a free seat: raise the capacity or remove a registration first."""
    now = now or server_now()
    with transaction.atomic():
        event_id = Registration.objects.filter(pk=registration_id).values_list("event_id", flat=True).first()
        if event_id is None:
            raise ServiceError("registration_not_found", "Registration not found.", status=404)
        event = Event.objects.select_for_update().get(pk=event_id)
        reg = Registration.objects.select_for_update().get(pk=registration_id)
        if reg.status != Registration.WAITLISTED or reg.deleted_at is not None:
            raise ServiceError("not_waitlisted", "This student is not on the waitlist.", status=409)
        if event.registrations.filter(status=Registration.CONFIRMED).count() >= event.capacity:
            raise ServiceError("no_free_seat", "No seat is free. Raise the capacity or remove a registration first.", status=409)
        reg.status, reg.promoted_at = Registration.CONFIRMED, now
        reg.save(update_fields=["status", "promoted_at"])
        queue_email(OutboxMessage.PROMOTION, reg.email,
                    {"registration_id": reg.pk, "event_id": event.pk, "event_name": event.name, "starts_at": iso(event.starts_at)},
                    f"promotion:{reg.public_id}", now)
        audit(actor, "registration.promote", reg.pk, {"event_id": event.pk, "student_id": reg.student_id_normalized}, ip, now)
    return reg


def register(event_id, data, idempotency_key=None, now=None):
    """Returns (registration, ticket_token, replayed). The window uses the server clock."""
    now = now or server_now()
    key = None
    if idempotency_key not in (None, ""):
        key = str(idempotency_key).strip()
        if not KEY_RE.match(key):
            raise ServiceError("invalid_idempotency_key", "Idempotency-Key must be 8 to 64 letters, digits, - or _.")
    c = validate_registration(data)
    event_id = to_int(event_id)
    if event_id is None:
        raise ServiceError("event_not_found", "Choose an event.", status=404, fields={"event_id": "Choose an event."})
    fp = _fingerprint(event_id, c)
    with transaction.atomic():
        event = Event.objects.select_for_update().filter(pk=event_id, published=True).first()  # serialises seat claims per event
        if not event:
            raise ServiceError("event_not_found", "Choose an event.", status=404, fields={"event_id": "Choose an event."})
        if key:
            prior = Registration.objects.filter(idempotency_key=key).first()
            if prior:
                return _replay(prior, event_id, fp)
        if not event.registration_enabled:
            raise ServiceError("registration_off", "Online registration is not used for this event.", status=409)
        if now < event.registration_opens_at:
            raise ServiceError("registration_not_open", "Registration for this event has not opened yet.", status=409,
                               opens_at=iso(event.registration_opens_at))
        if now >= event.registration_cutoff:
            raise ServiceError("registration_closed", "Registration for this event is closed.", status=409)
        if Registration.objects.filter(event=event, student_id_normalized=c["student_id_normalized"], deleted_at__isnull=True).exists():
            raise ServiceError("duplicate_registration",
                               DUPLICATE_MSG, status=409, fields={"student_id": "Already registered for this event."})
        taken = Registration.objects.filter(event=event, status=Registration.CONFIRMED).count()
        status = Registration.CONFIRMED
        waiting = Registration.objects.filter(event=event, status=Registration.WAITLISTED).count()
        if not open_seats(event, taken, waiting):  # the next few go on the waitlist, then registration is closed
            if waiting >= event.waitlist_capacity:
                raise ServiceError("event_full", "This event is full. Registration is closed.", status=409)
            status = Registration.WAITLISTED
        last = Registration.objects.filter(event=event).aggregate(m=Max("join_order"))["m"] or 0  # cancelled rows keep their order, so it never repeats
        reg = Registration(event=event, status=status,
                           join_order=last + 1, idempotency_key=key, request_fingerprint=fp, consented_at=now, **c)
        token = ticket_token_for(reg)
        reg.ticket_token_hash = hash_token(token)
        try:
            with transaction.atomic():
                reg.save()
        except IntegrityError:  # unreachable under the lock; kept so a constraint can never leak as a 500
            prior = Registration.objects.filter(idempotency_key=key).first() if key else None
            if prior:
                return _replay(prior, event_id, fp)
            raise ServiceError("duplicate_registration", DUPLICATE_MSG, status=409)
        queue_email(OutboxMessage.TICKET, reg.email,
                    {"registration_id": reg.pk, "event_id": event.pk, "event_name": event.name, "starts_at": iso(event.starts_at),
                     "status": reg.status}, f"ticket:{reg.public_id}", now)
    return reg, token, False


def _replay(prior, event_id, fp):
    if prior.event_id != event_id or prior.request_fingerprint != fp:
        raise ServiceError("idempotency_conflict", "This Idempotency-Key was already used for a different request.", status=409)
    return prior, ticket_token_for(prior), True


def cancel_registration(registration_id, actor=None, ip=None, now=None):
    """Soft delete. A freed seat stays free until staff give it to someone on the waitlist (promote_registration)."""
    now = now or server_now()
    with transaction.atomic():
        event_id = Registration.objects.filter(pk=registration_id).values_list("event_id", flat=True).first()
        if event_id is None:
            raise ServiceError("registration_not_found", "Registration not found.", status=404)
        event = Event.objects.select_for_update().get(pk=event_id)
        reg = Registration.objects.select_for_update().get(pk=registration_id)
        if reg.status != Registration.CANCELLED:
            reg.status, reg.deleted_at = Registration.CANCELLED, now
            reg.save(update_fields=["status", "deleted_at"])
            audit(actor, "registration.cancel", reg.pk, {"event_id": event.pk, "student_id": reg.student_id_normalized}, ip, now)
    return reg


# --------------------------------------------------------------------------- ticket recovery

RECOVERY_SALT = "events.ticket-recovery"
GENERIC_RECOVERY = {"status": "ok", "message": "If a ticket matches those details, we have emailed a link to it. It can take a minute and may land in your spam or junk folder, so check there too. The link works for one hour."}


def recovery_ttl():
    return int(getattr(settings, "TICKET_RECOVERY_TTL_SECONDS", 3600))


TICKET_LINK_SALT = "events.ticket-link"


def ticket_link_ttl():
    return int(getattr(settings, "TICKET_LINK_TTL_SECONDS", 30 * 86400))


def build_recovery_link(registration_id):
    return f"{settings.PUBLIC_SITE_URL}/ticket/recover/{signing.dumps({'r': registration_id}, salt=RECOVERY_SALT)}/"


def build_ticket_link(registration_id):
    """The button in the ticket email: opens the ticket on the site. Long-lived (the email already holds the QR and the ticket ID)."""
    return f"{settings.PUBLIC_SITE_URL}/ticket/recover/{signing.dumps({'r': registration_id}, salt=TICKET_LINK_SALT)}/"


def load_link(token):
    """Data of a ticket link: the one-hour link from "find my ticket" or the long-lived one from the ticket email. Raises BadSignature."""
    try:
        return signing.loads(str(token), salt=RECOVERY_SALT, max_age=recovery_ttl())
    except signing.BadSignature:
        return signing.loads(str(token), salt=TICKET_LINK_SALT, max_age=ticket_link_ttl())


def request_recovery(student_id, email, now=None):
    """Always the same answer. Nothing about the ticket is revealed here."""
    now = now or server_now()
    sid, mail = normalize_student_id(student_id), clean_text(email).lower()
    if sid and mail and SID_RE.match(sid):
        regs = (Registration.objects.filter(student_id_normalized=sid, email=mail, deleted_at__isnull=True)
                .select_related("event").order_by("-created_at")[:5])
        for reg in regs:
            queue_email(OutboxMessage.RECOVERY, reg.email,
                        {"registration_id": reg.pk, "event_name": reg.event.name, "recovery_url": build_recovery_link(reg.pk),
                         "expires_in_seconds": recovery_ttl()},
                        f"recovery:{reg.pk}:{now:%Y%m%d%H}", now)  # at most one per registration per hour
    return dict(GENERIC_RECOVERY)


def redeem_recovery(token):
    try:
        data = load_link(token)
        reg = Registration.objects.select_related("event").get(pk=data["r"], deleted_at__isnull=True)
    except (signing.BadSignature, Registration.DoesNotExist, KeyError, TypeError):
        raise ServiceError("recovery_link_invalid", "This link is invalid or has expired. Request a new one.", status=400)
    return reg, ticket_token_for(reg)


# --------------------------------------------------------------------------- check-in


def check_in(*, token=None, event_id=None, student_id=None, staff=None, now=None):
    """Returns (registration, already_checked_in). A repeat scan is not an error."""
    now = now or server_now()
    qs = Registration.objects.select_related("event")
    if token:
        reg = qs.filter(ticket_token_hash=hash_token(token)).first()
        if not reg:
            raise ServiceError("ticket_not_found", "No registration matches this ticket.", status=404)
        wanted = to_int(event_id)
        if wanted is not None and reg.event_id != wanted:  # a scan at the door of another event must not check anyone in
            raise ServiceError("wrong_event", "This ticket is for a different event.", status=409)
    else:
        sid, eid = normalize_student_id(student_id), to_int(event_id)
        reg = qs.filter(event_id=eid, student_id_normalized=sid, deleted_at__isnull=True).first() if sid and eid is not None else None
        if not reg:
            raise ServiceError("not_registered", "No registration with that Student ID for this event.", status=404)
    if reg.status == Registration.CANCELLED:
        raise ServiceError("ticket_cancelled", "This registration was cancelled.", status=409)
    if reg.status == Registration.WAITLISTED:
        raise ServiceError("waitlisted", "That student is on the waitlist, not registered.", status=409)
    if reg.checked_in_at:
        return reg, True
    ev = reg.event
    opens, closes = ev.starts_at - timedelta(minutes=ev.check_in_opens_minutes_before), ev.starts_at + timedelta(minutes=ev.check_in_closes_minutes_after)
    if now < opens:
        raise ServiceError("check_in_not_open", "Check-in for this event has not opened yet.", status=409, opens_at=iso(opens))
    if now > closes:
        raise ServiceError("check_in_closed", "Check-in for this event has closed.", status=409, closed_at=iso(closes))
    updated = Registration.objects.filter(pk=reg.pk, status=Registration.CONFIRMED, checked_in_at__isnull=True).update(
        checked_in_at=now, checked_in_by=staff if getattr(staff, "pk", None) else None)
    reg.refresh_from_db()
    if not updated and reg.status != Registration.CONFIRMED:
        raise ServiceError("ticket_cancelled", "This registration was cancelled.", status=409)
    return reg, not updated


def manual_attendance(event_id, data, staff=None, ip=None, now=None):
    """Staff adds (or finds) a student and marks them present: walk-ins, and events with online registration off.
    Returns (registration, created, already_checked_in). Ignores capacity and the check-in window (staff vouch for the person)."""
    now = now or server_now()
    d = data if isinstance(data, dict) else {}
    errors = {}

    def text(field):
        v = d.get(field)
        if v is not None and not isinstance(v, str):
            errors.setdefault(field, "Send this field as text.")
            return ""
        return v

    raw_sid = text("student_id")
    sid, name, mail = normalize_student_id(raw_sid), clean_text(text("full_name")), clean_text(text("email")).lower()
    if not sid or not SID_RE.match(sid):
        errors.setdefault("student_id", "Enter a Student ID/ARN number of 3 to 20 letters or numbers.")
    if not name or not valid_name(name):
        errors.setdefault("full_name", "Enter the full name (2 to 80 letters; spaces, dots, apostrophes and dashes are fine).")
    if mail and (len(mail) > 254 or not MAIL_RE.match(mail)):
        errors.setdefault("email", "Enter a valid email address, for example you@college.edu.")
    eid = to_int(event_id)
    with transaction.atomic():
        event = Event.objects.select_for_update().filter(pk=eid).first() if eid is not None else None
        if not event:
            raise ServiceError("event_not_found", "Event not found.", status=404)
        reg = None
        if not errors:
            reg = Registration.objects.select_for_update().filter(event=event, student_id_normalized=sid, deleted_at__isnull=True).first()
            if not mail and not (reg and reg.email) and (event.feedback_enabled or event.certificates_enabled):
                errors["email"] = "Enter the email address: feedback and certificates are sent there."
        if errors:
            raise ServiceError("validation", next(iter(errors.values())), fields=errors)
        by = staff if getattr(staff, "pk", None) else None
        if reg is None:
            last = Registration.objects.filter(event=event).aggregate(m=Max("join_order"))["m"] or 0
            reg = Registration(event=event, status=Registration.CONFIRMED, join_order=last + 1, consented_at=now, source=Registration.MANUAL,
                               full_name=name, father_name="", email=mail, department="", semester=None, student_id_normalized=sid,
                               student_id_display=clean_text(raw_sid)[:40] or sid, checked_in_at=now, checked_in_by=by)
            reg.ticket_token_hash = hash_token(ticket_token_for(reg))
            reg.save()
            created, already = True, False
        else:
            created, already = False, reg.status == Registration.CONFIRMED and reg.checked_in_at is not None
            if not already:
                reg.status, reg.checked_in_at, reg.checked_in_by = Registration.CONFIRMED, now, by  # a waitlisted row becomes confirmed first
            if not reg.email and mail:
                reg.email = mail
            reg.save(update_fields=["status", "checked_in_at", "checked_in_by", "email"])
        audit(staff, "attendance.manual", reg.pk, {"event_id": event.pk, "student_id": sid, "created": created, "already": already}, ip, now)
    return reg, created, already


# --------------------------------------------------------------------------- feedback and certificates


NO_ATTENDANCE_MSG = ("We could not find a check-in for that Student ID and email at this event. Check both, and that you were checked in "
                     "at the event, or ask the organisers.")  # one text for every failure, so records cannot be enumerated


def _attendance(event_id, student_id, email):
    """The checked-in registration for (event, student id, registered email), else the ONE neutral error."""
    sid, mail = normalize_student_id(student_id), clean_text(email).lower()
    if not sid or not mail:
        raise ServiceError("missing_fields", "Enter your Student ID/ARN number and the email you registered with.")
    eid = to_int(event_id)
    reg = None
    if eid is not None and SID_RE.match(sid):
        reg = Registration.objects.select_related("event").filter(event_id=eid, student_id_normalized=sid, deleted_at__isnull=True).first()
    same = hmac.compare_digest((reg.email if reg else "").encode(), mail.encode())  # always compared: same work for unknown students
    if not (reg and same and reg.status == Registration.CONFIRMED and reg.checked_in_at):
        raise ServiceError("attendance_not_found", NO_ATTENDANCE_MSG, status=404)
    return reg


def _score(value, field, message):
    if isinstance(value, str) and value.strip().isascii() and value.strip().isdigit():
        value = int(value.strip())
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 5:
        raise ServiceError("validation", message, fields={field: "Choose 1 to 5."})
    return value


def submit_feedback(event_id, student_id, email, rating, usefulness, comment, now=None):
    """Needs the student id AND the registered email of a checked-in registration. Every mismatch is one error."""
    if not normalize_student_id(student_id) or not clean_text(email):
        raise ServiceError("missing_fields", "Enter your Student ID/ARN number and the email you registered with.")
    eid = to_int(event_id)
    event = Event.objects.filter(pk=eid).first() if eid is not None else None
    if event and not event.feedback_enabled:
        raise ServiceError("feedback_off", "Feedback is not collected for this event.", status=409)
    rating = _score(rating, "rating", "Choose a star rating.")
    usefulness = _score(usefulness, "usefulness", "Say how useful the event was, from 1 to 5.")
    text = clean_text(comment)
    if not text:
        raise ServiceError("validation", "Write one thing we should keep or improve.", fields={"comment": "Required."})
    if len(text) > 600:
        raise ServiceError("validation", "Keep your answer to 600 characters.", fields={"comment": "Too long."})
    reg = _attendance(event_id, student_id, email)
    if Feedback.objects.filter(registration=reg).exists():
        raise ServiceError("feedback_exists", "Feedback was already sent for this event. Thank you.", status=409)
    try:
        with transaction.atomic():
            return Feedback.objects.create(registration=reg, rating=rating, usefulness=usefulness, comment=text)
    except IntegrityError:
        raise ServiceError("feedback_exists", "Feedback was already sent for this event. Thank you.", status=409)


def certificate_ineligible(reg):
    """None when eligible, else (code, message). Follows the event's policy flags; there is no bypass."""
    ev = reg.event
    if not ev.certificates_enabled:
        return "certificates_off", "Certificates are not offered for this event."
    if reg.status == Registration.WAITLISTED:
        return "waitlisted", "You were on the waitlist for this event, so there is no certificate."
    if reg.status != Registration.CONFIRMED:
        return "ticket_cancelled", "This registration was cancelled, so there is no certificate."
    if ev.requires_checkin and not reg.checked_in_at:
        return "not_checked_in", "Your check-in at the event is not recorded yet, so there is no certificate."
    if ev.requires_feedback and ev.feedback_enabled and not Feedback.objects.filter(registration=reg).exists():
        return "feedback_required", "Send your feedback first. Your certificate unlocks right after."
    return None


def _issue(reg, by, now):
    for _ in range(3):
        try:
            with transaction.atomic():
                return Certificate.objects.create(registration=reg, public_id=new_certificate_id(), issued_at=now,
                                                  issued_by=by if getattr(by, "pk", None) else None), True
        except IntegrityError:
            existing = Certificate.objects.filter(registration=reg).first()
            if existing:
                return existing, False
    raise ServiceError("certificate_unavailable", "Could not issue the certificate. Try again.", status=503)


def issue_certificate(reg, by=None, now=None, ip=None):
    """Returns (certificate, created). Raises when the policy flags are not satisfied."""
    now = now or server_now()
    existing = Certificate.objects.filter(registration=reg).first()
    if existing:
        return existing, False
    problem = certificate_ineligible(reg)
    if problem and problem[0] == "certificates_off":
        raise ServiceError("certificates_off", problem[1], status=409)
    if problem:
        raise ServiceError("not_eligible", problem[1], status=409, reason=problem[0])
    cert, created = _issue(reg, by, now)
    if created and by is not None:
        audit(by, "certificate.issue", cert.public_id, {"registration_id": reg.pk}, ip, now)
    return cert, created


def claim_certificate(event_id, student_id, email, now=None):
    """Event + Student ID + the registered email (a student id alone is guessable). Issues on first use, returns the same one after.
    Every identity mismatch is the one neutral error; eligibility is checked here, never trusted from the browser."""
    now = now or server_now()
    sid, mail = normalize_student_id(student_id), clean_text(email).lower()
    if not sid or not mail:
        raise ServiceError("missing_fields", "Enter your Student ID/ARN number and the email you registered with.")
    eid = to_int(event_id)
    event = Event.objects.filter(pk=eid, published=True).first() if eid is not None else None
    if event and not event.certificates_enabled:  # public information about the event, not about a student
        raise ServiceError("certificates_off", "Certificates are not offered for this event.", status=409)
    reg = None
    if event and SID_RE.match(sid):
        reg = Registration.objects.select_related("event").filter(event=event, student_id_normalized=sid, deleted_at__isnull=True).first()
    same = hmac.compare_digest((reg.email if reg else "").encode(), mail.encode())  # always compared: same work for unknown students
    if not (reg and same):
        raise ServiceError("attendance_not_found", NO_ATTENDANCE_MSG, status=404)
    existing = Certificate.objects.filter(registration=reg).first()
    if not existing:
        problem = certificate_ineligible(reg)
        if problem:
            raise ServiceError(problem[0], problem[1], status=409)
    cert = existing or _issue(reg, None, now)[0]
    if cert.revoked_at:
        raise ServiceError("certificate_revoked", "This certificate was cancelled by the organisers. Contact them for details.", status=403)
    return cert, reg


def bulk_issue(event_id, by=None, now=None, ip=None):
    now = now or server_now()
    event = Event.objects.filter(pk=event_id).first()
    if not event:
        raise ServiceError("event_not_found", "Event not found.", status=404)
    if not event.certificates_enabled:
        raise ServiceError("certificates_off", "Certificates are not offered for this event.", status=409)
    qs = Registration.objects.filter(event=event, status=Registration.CONFIRMED, certificate__isnull=True)
    if event.requires_checkin:
        qs = qs.filter(checked_in_at__isnull=False)
    if event.requires_feedback and event.feedback_enabled:
        qs = qs.filter(feedback__isnull=False)
    ids = list(qs.values_list("pk", flat=True))
    with transaction.atomic():
        Certificate.objects.bulk_create(
            [Certificate(registration_id=i, public_id=new_certificate_id(), issued_at=now, issued_by=by if getattr(by, "pk", None) else None) for i in ids],
            ignore_conflicts=True)
        n = Certificate.objects.filter(registration_id__in=ids, issued_at=now).count()
        audit(by, "certificate.bulk_issue", event.pk, {"issued": n}, ip, now)
    return n


def set_certificate_revoked(certificate_id, revoked, by=None, now=None, ip=None):
    now = now or server_now()
    with transaction.atomic():
        cert = Certificate.objects.select_for_update().filter(pk=certificate_id).first()
        if not cert:
            raise ServiceError("certificate_not_found", "Certificate not found.", status=404)
        cert.revoked_at = now if revoked else None
        cert.save(update_fields=["revoked_at"])
        audit(by, "certificate.revoke" if revoked else "certificate.restore", cert.public_id, {}, ip, now)
    return cert


def mask_name(full_name):
    parts = full_name.split()
    # A one-word name is masked too: the public /verify/ page must never show a whole name.
    return f"{parts[0]} {parts[-1][0]}." if len(parts) > 1 else (parts[0][0] + "***" if parts else "")


def verify_certificate(raw_id):
    """Same keys for every answer. Limited info only; unknown and revoked reveal nothing about a person."""
    result = {"valid": False, "status": "unknown", "holder": None, "event": None, "issued_on": None}
    cid = canonical_certificate_id(raw_id)
    cert = Certificate.objects.select_related("registration__event").filter(public_id=cid).first() if cid else None
    if not cert:
        return result
    reg = cert.registration
    if cert.revoked_at or reg.status == Registration.CANCELLED:
        return {**result, "status": "revoked"}
    return {"valid": True, "status": "valid", "holder": mask_name(reg.full_name), "event": reg.event.name,
            "issued_on": cert.issued_at.astimezone(society_tz()).date().isoformat()}


# --------------------------------------------------------------------------- event ideas (private)

GENERIC_IDEA = {"status": "received", "message": "Thank you. Your idea was sent to the organisers."}


def submit_idea(data, fingerprint=""):
    """Returns the saved idea. A filled honeypot is still saved, as Archived, so an autofilled hidden field never loses a real idea."""
    d = data if isinstance(data, dict) else {}
    errors = {}

    def text(field, limit, required=False, label=None):
        v = d.get(field)
        if v is not None and not isinstance(v, str):
            errors.setdefault(field, "Send this field as text.")
            return ""
        v = clean_text(v)
        if required and not v:
            errors.setdefault(field, f"Enter {label or field}.")
        elif len(v) > limit:
            errors.setdefault(field, f"Keep this to {limit} characters.")
        return v

    spam = bool(text("website", 200))  # honeypot: a person never sees it, but a browser may autofill it, so it is kept (archived), not dropped
    title, desc = text("title", 120, True, "a title"), text("description", 1000, True, "a short description")
    etype, name, mail = text("event_type", 60), text("name", 80), text("email", 254).lower()
    if mail and "email" not in errors and not MAIL_RE.match(mail):
        errors["email"] = "Enter a valid email address, or leave it empty."
    if errors:
        raise ServiceError("validation", next(iter(errors.values())), fields=errors)
    return EventIdea.objects.create(title=title, description=desc, event_type=etype, name=name, email=mail, fingerprint=fingerprint[:64],
                                    status=EventIdea.ARCHIVED if spam else EventIdea.NEW)


# --------------------------------------------------------------------------- CSV export

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value):
    s = "" if value is None else str(value)
    return "'" + s if s.startswith(_FORMULA_START) else s


def registration_csv_rows(event, include_accessibility=False, include_details=True):
    """include_details=False drops father_name and email (staff without events.view_registration_details)."""
    hide = set() if include_details else {"father_name", "email"}
    header = ["join_order", "status", "full_name", "father_name", "student_id", "email", "department", "semester",
              "checked_in_at", "feedback_sent", "certificate_id"] + (["accessibility_needs"] if include_accessibility else [])
    keep = [i for i, h in enumerate(header) if h not in hide]
    yield [header[i] for i in keep]
    for r in event.registrations.select_related("feedback", "certificate").order_by("join_order"):
        fb, cert = getattr(r, "feedback", None), getattr(r, "certificate", None)
        row = [r.join_order, r.status, r.full_name, r.father_name, r.student_id_display, r.email, r.department, r.semester,
               iso(r.checked_in_at) or "", "yes" if fb else "no", cert.public_id if cert else ""]
        if include_accessibility:
            row.append(r.accessibility_needs)
        yield [csv_safe(row[i]) for i in keep]
