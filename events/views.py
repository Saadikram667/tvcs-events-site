"""JSON API under /api/v1/. See docs/API.md. Every staff endpoint checks its permission here, server side."""
import csv
import functools
import hashlib
import io
import ipaddress
import json
import re
import uuid

from django.conf import settings
from django.core.cache import cache
from django.db.models import Avg, Count, Q
from django.http import HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.views.csrf import csrf_failure as django_csrf_failure
from django.views.decorators.csrf import ensure_csrf_cookie

from staff import permissions as gate
from staff import ratelimit
from society import storage
from staff.inputs import clamp_int

from . import mailer, services as svc
from .presenters import calendar_dict, certificate_card
from .models import AuditLog, Certificate, Event, EventIdea, Feedback, Registration, Testimonial

STAFF = "staff"  # any active staff user, no specific permission
MAX_BODY = 32 * 1024
DEFAULT_LIMITS = {  # (attempts, seconds). Campus Wi-Fi shares one IP, so register is generous.
    "register": (240, 600), "recover": (10, 900), "feedback": (60, 600), "claim": (60, 600), "verify": (120, 600),
    "recover-student": (5, 3600), "ticket-student": (30, 3600), "redeem": (30, 600), "pdf": (60, 600), "idea": (5, 3600),
}


# --------------------------------------------------------------------------- plumbing


client_ip = ratelimit.client_ip  # one implementation (TRUST_X_FORWARDED_FOR aware), shared with the login throttle
throttle_ip = ratelimit.throttle_ip  # same address, but an IPv6 client is keyed on its /64; for rate-limit keys only


def allow(scope, key, ip_scope=None):
    """Fixed-window counter on the shared cache (settings.CACHES, a database table in production)."""
    limit, window = getattr(settings, "EVENTS_RATE_LIMITS", {}).get(scope, DEFAULT_LIMITS[scope])
    return ratelimit.allow(scope, key, limit, window)


def throttle(request, scope, key=None):
    if not allow(scope, key if key is not None else throttle_ip(request) or "unknown"):
        window = getattr(settings, "EVENTS_RATE_LIMITS", {}).get(scope, DEFAULT_LIMITS[scope])[1]
        raise svc.ServiceError("rate_limited", "Too many attempts. Wait a few minutes and try again.", status=429, retry_after=window)


def _error_response(e):
    body = {"error": {"code": e.code, "message": e.message}}
    if e.fields:
        body["error"]["fields"] = e.fields
    body["error"].update({k: v for k, v in e.extra.items() if k != "retry_after"})
    resp = JsonResponse(body, status=e.status)
    if "retry_after" in e.extra:
        resp["Retry-After"] = str(e.extra["retry_after"])
    return resp


def _require_staff(request, perm):
    denied = gate.check(request.user, None if perm == STAFF else perm)  # the single staff gate: staff/permissions.py
    if denied:
        raise svc.ServiceError(denied[0], denied[1], status=denied[2])


def _json_body(request):
    if not request.body:
        return {}
    if len(request.body) > MAX_BODY:
        raise svc.ServiceError("body_too_large", "Request body is too large.", status=413)
    try:
        data = json.loads(request.body)
    except (ValueError, UnicodeDecodeError, RecursionError):  # deeply nested arrays blow the parser stack
        raise svc.ServiceError("invalid_json", "Send a valid JSON body.")
    if not isinstance(data, dict):
        raise svc.ServiceError("invalid_json", "Send a JSON object.")
    return data


def api(rules, throttle_scope=None):
    """rules maps an HTTP method to None (public), STAFF, or a Django permission string."""

    def deco(fn):
        @functools.wraps(fn)
        def wrapper(request, *args, **kwargs):
            rid = re.sub(r"[^\w.-]", "", request.headers.get("X-Correlation-ID", ""))[:64] or uuid.uuid4().hex
            request.request_id = rid
            try:
                method = "GET" if request.method == "HEAD" and "GET" in rules else request.method  # HEAD is answered like GET (monitors, CDNs)
                if method not in rules:
                    e = svc.ServiceError("method_not_allowed", "Method not allowed.", status=405)
                    resp = _error_response(e)
                    resp["Allow"] = ", ".join(rules)
                else:
                    if rules[method] is not None:
                        _require_staff(request, rules[method])
                    if throttle_scope:
                        throttle(request, throttle_scope)
                    request.json = _json_body(request) if request.method in ("POST", "PUT", "PATCH") else {}
                    resp = fn(request, *args, **kwargs)
            except svc.ServiceError as e:
                resp = _error_response(e)
            resp["X-Correlation-ID"] = rid
            if not resp.has_header("Cache-Control"):
                resp["Cache-Control"] = "no-store"
            return resp

        return wrapper

    return deco


def csrf_failure(request, reason=""):
    if request.path.startswith("/api/"):
        return JsonResponse({"error": {"code": "csrf_failed", "message": "Security token missing or expired. Reload the page and try again."}}, status=403)
    return django_csrf_failure(request, reason)


def _int_or_404(value):
    return svc.to_int(value)


def _page(request, qs, serialize):
    page, size = clamp_int(request.GET.get("page", 1), None, 1, 100_000), clamp_int(request.GET.get("page_size", 25), None, 1, 100)
    if page is None or size is None:
        raise svc.ServiceError("validation", "page and page_size must be numbers.")
    total = qs.count()
    rows = qs[(page - 1) * size : page * size]
    return {"results": [serialize(r) for r in rows], "page": page, "page_size": size, "total": total, "pages": max(1, -(-total // size))}


# --------------------------------------------------------------------------- serialisers


def event_dict(e, now, staff=False):
    taken = e.seats_taken
    d = {
        "id": e.pk, "name": e.name, "category": e.category, "venue": e.venue, "starts_at": svc.iso(e.starts_at),
        "registration_opens_at": svc.iso(e.registration_opens_at), "registration_closes_at": svc.iso(e.registration_closes_at),
        "registration_cutoff": svc.iso(e.registration_cutoff), "capacity": e.capacity, "seats_taken": taken,
        "seats_left": svc.open_seats(e, taken, e.waitlist_count), "waitlist_count": e.waitlist_count, "waitlist_capacity": e.waitlist_capacity,
        "state": svc.event_state(e, taken, now, e.waitlist_count), "is_past": e.starts_at <= now,
        "theme": e.theme, "about": e.about, "video_url": e.video_url, "has_video": bool(e.video_url), "checked_in_count": e.checked_in_count,
        "registration_enabled": e.registration_enabled, "feedback_enabled": e.feedback_enabled, "certificates_enabled": e.certificates_enabled,
        "cover": _cover(e),
    }
    if staff:
        d.update(published=e.published, requires_checkin=e.requires_checkin, requires_feedback=e.requires_feedback,
                 check_in_opens_minutes_before=e.check_in_opens_minutes_before, check_in_closes_minutes_after=e.check_in_closes_minutes_after,
                 cover_id=e.cover_id)
    return d


def _cover(e):
    c = e.cover
    if c is None or c.status != "ready":
        return None
    return {"url": storage.public_url(c.storage_path), "focus_x": e.cover_focus_x, "focus_y": e.cover_focus_y}


def ticket_dict(reg, token, replayed=False):
    qr = svc.qr_data_uri(token)
    d = {
        "status": reg.status, "join_order": reg.join_order, "full_name": reg.full_name, "student_id": reg.student_id_display,
        "event": {"id": reg.event_id, "name": reg.event.name, "starts_at": svc.iso(reg.event.starts_at), "venue": reg.event.venue},
        "ticket_token": token, "qr_png": qr, "qr": qr, "calendar": calendar_dict(reg.event), "replayed": replayed,
    }
    if reg.status == Registration.WAITLISTED:
        d["waitlist_position"] = Registration.objects.filter(event_id=reg.event_id, status=Registration.WAITLISTED, join_order__lte=reg.join_order).count()
    return d


def reg_dict(r, user):
    d = {"id": r.pk, "join_order": r.join_order, "status": r.status, "full_name": r.full_name, "student_id": r.student_id_display,
         "department": r.department, "semester": r.semester, "source": r.source, "checked_in_at": svc.iso(r.checked_in_at), "created_at": svc.iso(r.created_at)}
    if user.has_perm("events.view_registration_details"):
        d.update(father_name=r.father_name, email=r.email, photo_consent=r.photo_consent)
    if user.has_perm("events.view_accessibility_needs"):
        d["accessibility_needs"] = r.accessibility_needs
    return d


def cert_dict(c):
    r = c.registration
    return {"id": c.pk, "public_id": c.public_id, "registration_id": r.pk, "student_name": r.full_name, "student_id": r.student_id_display,
            "event_id": r.event_id, "event_name": r.event.name, "issued_at": svc.iso(c.issued_at), "revoked_at": svc.iso(c.revoked_at)}


def _event_or_404(pk):
    e = svc.with_counts(Event.objects.filter(pk=pk)).first()
    if not e:
        raise svc.ServiceError("event_not_found", "Event not found.", status=404)
    return e


# --------------------------------------------------------------------------- public


@ensure_csrf_cookie
@api({"GET": None})
def csrf(request):
    return JsonResponse({"csrf_token": get_token(request), "header": "X-CSRFToken"})


@api({"GET": None})
def meta(request):
    return JsonResponse({"server_now": svc.iso(svc.server_now()), "timezone": settings.SOCIETY_TIMEZONE, "departments": svc.departments(),
                         "semester_min": 1, "semester_max": 12})


@api({"GET": None})
def viewer(request):
    """Public. Is this browser signed in as verified staff? Always 200, so a visitor's console stays clean.
    Only decides what the page SHOWS (organiser buttons); every staff action is still checked by its own endpoint."""
    resp = JsonResponse({"staff": gate.check(request.user) is None})
    resp["Cache-Control"] = "no-store"
    return resp


@api({"GET": None})
def events_list(request):
    now = svc.server_now()
    when = request.GET.get("when", "all")
    if when not in ("all", "upcoming", "past"):
        raise svc.ServiceError("invalid_filter", "The 'when' filter must be all, upcoming or past.", status=400)
    qs = svc.with_counts(Event.objects.filter(published=True))
    if when == "upcoming":
        qs = qs.filter(starts_at__gt=now)
    elif when == "past":
        qs = qs.filter(starts_at__lte=now).order_by("-starts_at")
    resp = JsonResponse({"server_now": svc.iso(now), "events": [event_dict(e, now) for e in qs]})
    resp["Cache-Control"] = "public, max-age=3, s-maxage=3"
    return resp


@api({"GET": None})
def event_detail(request, pk):
    now = svc.server_now()
    e = svc.with_counts(Event.objects.filter(pk=pk, published=True)).first()
    if not e:
        raise svc.ServiceError("event_not_found", "Event not found.", status=404)
    resp = JsonResponse({"server_now": svc.iso(now), "event": event_dict(e, now)})
    resp["Cache-Control"] = "public, max-age=3, s-maxage=3"
    return resp


@api({"POST": None}, throttle_scope="register")
def registrations(request):
    d = request.json
    event_id = _int_or_404(d.get("event_id"))
    if event_id is None:
        raise svc.ServiceError("validation", "Choose an event.", fields={"event_id": "Choose an event."})
    reg, token, replayed = svc.register(event_id, d, request.headers.get("Idempotency-Key"))
    if not replayed:
        mailer.send_soon()
    return JsonResponse({"registration": ticket_dict(reg, token, replayed)}, status=200 if replayed else 201)


@api({"POST": None}, throttle_scope="recover")
def ticket_recover(request):
    sid = svc.normalize_student_id(request.json.get("student_id"))
    if sid and not allow("recover-student", f"{sid}:{throttle_ip(request)}"):  # per (student, IP): a stranger cannot lock the student out
        return JsonResponse(svc.GENERIC_RECOVERY, status=202)  # same answer, nothing queued
    out = svc.request_recovery(request.json.get("student_id"), request.json.get("email"))
    mailer.send_soon()
    return JsonResponse(out, status=202)


@api({"POST": None}, throttle_scope="redeem")
def ticket_redeem(request):
    reg, token = svc.redeem_recovery(request.json.get("token", ""))
    return JsonResponse({"registration": ticket_dict(reg, token)})


def _student_gate(request):
    d = request.json
    throttle(request, "ticket-student", f"{d.get('event_id')}:{svc.normalize_student_id(d.get('student_id'))}:{throttle_ip(request)}")
    return d


@api({"POST": None}, throttle_scope="feedback")
def feedback_submit(request):
    d = _student_gate(request)
    fb = svc.submit_feedback(d.get("event_id"), d.get("student_id"), d.get("email"), d.get("rating"), d.get("usefulness"), d.get("comment"))
    unlocked = svc.certificate_ineligible(fb.registration) is None
    return JsonResponse({"status": "received", "certificate_available": unlocked}, status=201)  # never echoes the feedback


@api({"POST": None}, throttle_scope="claim")
def certificate_claim(request):
    d = _student_gate(request)
    cert, reg = svc.claim_certificate(d.get("event_id"), d.get("student_id"), d.get("email"))
    return JsonResponse({"certificate": certificate_card(cert, reg)})


@api({"POST": None}, throttle_scope="idea")
def idea_submit(request):
    fp = hashlib.sha256(f"idea:{settings.SECRET_KEY}:{throttle_ip(request) or 'unknown'}".encode()).hexdigest()
    svc.submit_idea(request.json, fp)  # a filled honeypot is saved as Archived; the answer is the same
    return JsonResponse(svc.GENERIC_IDEA, status=201)


@api({"GET": None}, throttle_scope="verify")
def verify(request, public_id):
    return JsonResponse(svc.verify_certificate(public_id))


@api({"GET": None})
def testimonials_public(request):
    rows = Testimonial.objects.filter(approved=True)[:20]
    resp = JsonResponse({"testimonials": [{"quote": t.quote, "attribution": t.attribution, "rating": t.rating} for t in rows]})
    resp["Cache-Control"] = "public, max-age=30, s-maxage=30"
    return resp


# --------------------------------------------------------------------------- staff


@api({"GET": STAFF})
def staff_me(request):
    u = request.user
    perms = {p: u.has_perm(f"events.{p}") for p in (
        "view_event", "add_event", "change_event", "delete_event", "view_registration_details", "view_accessibility_needs",
        "export_registrations", "check_in_registration", "cancel_registration", "view_feedback", "delete_feedback", "view_certificate",
        "issue_certificate", "revoke_certificate", "view_testimonial", "change_testimonial", "view_auditlog", "review_ideas")}
    return JsonResponse({"username": u.get_username(), "roles": list(u.groups.values_list("name", flat=True)), "is_superuser": u.is_superuser, "permissions": perms})


@api({"GET": "events.view_event", "POST": "events.add_event"})
def staff_events(request):
    now = svc.server_now()
    if request.method == "POST":
        ev = svc.create_event(request.json, request.user, client_ip(request), now)
        return JsonResponse({"event": event_dict(_event_or_404(ev.pk), now, staff=True)}, status=201)
    return JsonResponse({"server_now": svc.iso(now), "events": [event_dict(e, now, True) for e in svc.with_counts(Event.objects.all()).order_by("-starts_at")]})


@api({"GET": "events.view_event", "PATCH": "events.change_event", "DELETE": "events.delete_event"})
def staff_event(request, pk):
    now = svc.server_now()
    if request.method == "PATCH":
        svc.update_event(pk, request.json, request.user, client_ip(request), now)
        return JsonResponse({"event": event_dict(_event_or_404(pk), now, True)})
    if request.method == "DELETE":
        svc.delete_event(pk, request.user, client_ip(request), now)
        return JsonResponse({"deleted": True})
    return JsonResponse({"event": event_dict(_event_or_404(pk), now, True)})


@api({"GET": "events.view_registration"})
def staff_event_registrations(request, pk):
    _event_or_404(pk)
    qs = Registration.objects.filter(event_id=pk).select_related("feedback", "certificate")
    status, q = request.GET.get("status"), request.GET.get("q", "").strip()
    if status in (Registration.CONFIRMED, Registration.WAITLISTED, Registration.CANCELLED):
        qs = qs.filter(status=status)
    if request.GET.get("checked_in") in ("true", "false"):
        qs = qs.filter(checked_in_at__isnull=request.GET["checked_in"] == "false")
    if q:
        qs = qs.filter(Q(full_name__icontains=q[:80]) | Q(student_id_normalized__startswith=svc.normalize_student_id(q)[:20]))
    user = request.user

    def row(r):
        d = reg_dict(r, user)
        d["feedback_sent"] = hasattr(r, "feedback")
        d["certificate_id"] = r.certificate.public_id if hasattr(r, "certificate") else None
        return d

    return JsonResponse(_page(request, qs.order_by("join_order"), row))


@api({"GET": "events.export_registrations"})
def staff_export(request, pk):
    ev = _event_or_404(pk)
    with_access = request.user.has_perm("events.view_accessibility_needs")
    buf = io.StringIO()
    writer = csv.writer(buf)
    n = 0
    with_details = request.user.has_perm("events.view_registration_details")  # field-level permission applies to the export too
    for n, row in enumerate(svc.registration_csv_rows(ev, with_access, with_details)):
        writer.writerow(row)
    svc.audit(request.user, "registrations.export", ev.pk, {"rows": max(0, n), "accessibility_included": with_access, "details_included": with_details}, client_ip(request))
    resp = HttpResponse("﻿" + buf.getvalue(), content_type="text/csv; charset=utf-8")  # BOM so Excel reads UTF-8
    resp["Content-Disposition"] = f'attachment; filename="registrations-{ev.pk}.csv"'
    return resp


@api({"POST": "events.cancel_registration"})
def staff_cancel(request, pk):
    return JsonResponse({"registration": reg_dict(svc.cancel_registration(pk, request.user, client_ip(request)), request.user)})


@api({"POST": "events.cancel_registration"})  # the same people who may take a seat away may give it
def staff_promote(request, pk):
    reg = svc.promote_registration(pk, request.user, client_ip(request))
    mailer.send_soon()
    return JsonResponse({"registration": reg_dict(reg, request.user)})


@api({"POST": "events.check_in_registration"})
def staff_check_in(request):
    d = request.json
    event_id = _int_or_404(d.get("event_id"))
    if event_id is None:  # fail closed: a missing or unparseable id must never skip the which-door check
        raise svc.ServiceError("validation", "Choose the event you are checking in for.", fields={"event_id": "Choose the event you are checking in for."})
    reg, already = svc.check_in(token=d.get("ticket_token"), event_id=event_id, student_id=d.get("student_id"), staff=request.user)
    return JsonResponse({"already_checked_in": already, "registration": {
        "full_name": reg.full_name, "student_id": reg.student_id_display, "status": reg.status, "checked_in_at": svc.iso(reg.checked_in_at),
        "event": {"id": reg.event_id, "name": reg.event.name}}})


@api({"POST": "events.check_in_registration"})
def staff_attendance(request, pk):
    reg, created, already = svc.manual_attendance(pk, request.json, request.user, client_ip(request))
    return JsonResponse({"created": created, "already_checked_in": already, "registration": reg_dict(reg, request.user)}, status=201 if created else 200)


def idea_dict(i):
    return {"id": i.pk, "title": i.title, "description": i.description, "event_type": i.event_type, "name": i.name, "email": i.email,
            "status": i.status, "created_at": svc.iso(i.created_at), "updated_at": svc.iso(i.updated_at)}


@api({"GET": "events.review_ideas"})
def staff_ideas(request):
    qs = EventIdea.objects.all()
    status = request.GET.get("status")
    if status:
        if status not in dict(EventIdea.STATUSES):
            raise svc.ServiceError("invalid_filter", "status must be new, review, planned or archived.")
        qs = qs.filter(status=status)
    data = _page(request, qs, idea_dict)
    counts = dict.fromkeys(dict(EventIdea.STATUSES), 0)
    counts.update({r["status"]: r["n"] for r in EventIdea.objects.values("status").annotate(n=Count("id"))})
    data["counts"] = counts
    return JsonResponse(data)


@api({"PATCH": "events.review_ideas", "DELETE": "events.review_ideas"})
def staff_idea(request, pk):
    idea = EventIdea.objects.filter(pk=pk).first()
    if not idea:
        raise svc.ServiceError("idea_not_found", "Idea not found.", status=404)
    if request.method == "DELETE":
        svc.audit(request.user, "idea.delete", idea.pk, {}, client_ip(request))
        idea.delete()
        return JsonResponse({"deleted": True})
    status = request.json.get("status")
    if status not in dict(EventIdea.STATUSES):
        raise svc.ServiceError("validation", "status must be new, review, planned or archived.", fields={"status": "Invalid."})
    old, idea.status = idea.status, status
    idea.save(update_fields=["status", "updated_at"])
    svc.audit(request.user, "idea.update", idea.pk, {"from": old, "to": status}, client_ip(request))
    return JsonResponse({"idea": idea_dict(idea)})


@api({"GET": "events.view_feedback"})
def staff_feedback(request):
    qs = Feedback.objects.select_related("registration__event")
    if _int_or_404(request.GET.get("event")) is not None:
        qs = qs.filter(registration__event_id=int(request.GET["event"]))
    avg = qs.aggregate(a=Avg("rating"))["a"]
    data = _page(request, qs, lambda f: {"id": f.pk, "rating": f.rating, "usefulness": f.usefulness, "comment": f.comment, "student_name": f.registration.full_name,
                                         "student_id": f.registration.student_id_display, "event_id": f.registration.event_id,
                                         "event_name": f.registration.event.name, "created_at": svc.iso(f.created_at)})
    data["average_rating"] = round(avg, 2) if avg else None
    useful = qs.aggregate(a=Avg("usefulness"))["a"]
    data["average_usefulness"] = round(useful, 2) if useful else None
    return JsonResponse(data)


@api({"DELETE": "events.delete_feedback"})
def staff_feedback_delete(request, pk):
    fb = Feedback.objects.select_related("registration").filter(pk=pk).first()
    if not fb:
        raise svc.ServiceError("feedback_not_found", "Feedback not found.", status=404)
    svc.audit(request.user, "feedback.delete", fb.pk, {"registration_id": fb.registration_id, "event_id": fb.registration.event_id}, client_ip(request))
    fb.delete()
    return JsonResponse({"deleted": True})


@api({"GET": "events.view_certificate", "POST": "events.issue_certificate"})
def staff_certificates(request):
    if request.method == "POST":
        rid = _int_or_404(request.json.get("registration_id"))
        reg = Registration.objects.select_related("event").filter(pk=rid).first() if rid else None
        if not reg:
            raise svc.ServiceError("registration_not_found", "Registration not found.", status=404)
        cert, created = svc.issue_certificate(reg, request.user, ip=client_ip(request))
        cert = Certificate.objects.select_related("registration__event").get(pk=cert.pk)
        return JsonResponse({"certificate": cert_dict(cert), "created": created}, status=201 if created else 200)
    qs = Certificate.objects.select_related("registration__event")
    if _int_or_404(request.GET.get("event")) is not None:
        qs = qs.filter(registration__event_id=int(request.GET["event"]))
    return JsonResponse(_page(request, qs, cert_dict))


@api({"POST": "events.issue_certificate"})
def staff_bulk_issue(request, pk):
    return JsonResponse({"issued": svc.bulk_issue(pk, request.user, ip=client_ip(request))})


def _revoke(request, pk, revoked):
    c = svc.set_certificate_revoked(pk, revoked, request.user, ip=client_ip(request))
    return JsonResponse({"certificate": cert_dict(Certificate.objects.select_related("registration__event").get(pk=c.pk))})


@api({"POST": "events.revoke_certificate"})
def staff_cert_revoke(request, pk):
    return _revoke(request, pk, True)


@api({"POST": "events.revoke_certificate"})
def staff_cert_restore(request, pk):
    return _revoke(request, pk, False)


def testimonial_dict(t):
    return {"id": t.pk, "quote": t.quote, "attribution": t.attribution, "rating": t.rating, "approved": t.approved, "created_at": svc.iso(t.created_at)}


def _apply_testimonial(t, d):
    if "quote" in d or not t.pk:
        q = svc.clean_text(d.get("quote"))
        if not q or len(q) > 300:
            raise svc.ServiceError("validation", "quote is required (up to 300 characters).", fields={"quote": "Required."})
        t.quote = q
    if "attribution" in d:
        a = svc.clean_text(d["attribution"])[:60]
        t.attribution = a or "A student"
    if "rating" in d:
        r = d["rating"]
        if r is not None and (isinstance(r, bool) or not isinstance(r, int) or not 1 <= r <= 5):
            raise svc.ServiceError("validation", "rating must be 1 to 5 or null.", fields={"rating": "Invalid."})
        t.rating = r
    if "approved" in d:
        if not isinstance(d["approved"], bool):
            raise svc.ServiceError("validation", "approved must be true or false.", fields={"approved": "Boolean required."})
        t.approved = d["approved"]


@api({"GET": "events.view_testimonial", "POST": "events.add_testimonial"})
def staff_testimonials(request):
    if request.method == "POST":
        t = Testimonial(created_by=request.user)
        _apply_testimonial(t, request.json)
        t.save()
        svc.audit(request.user, "testimonial.create", t.pk, {"approved": t.approved}, client_ip(request))
        return JsonResponse({"testimonial": testimonial_dict(t)}, status=201)
    return JsonResponse(_page(request, Testimonial.objects.all(), testimonial_dict))


@api({"PATCH": "events.change_testimonial", "DELETE": "events.delete_testimonial"})
def staff_testimonial(request, pk):
    t = Testimonial.objects.filter(pk=pk).first()
    if not t:
        raise svc.ServiceError("testimonial_not_found", "Testimonial not found.", status=404)
    if request.method == "DELETE":
        svc.audit(request.user, "testimonial.delete", t.pk, {}, client_ip(request))
        t.delete()
        return JsonResponse({"deleted": True})
    _apply_testimonial(t, request.json)
    t.save()
    svc.audit(request.user, "testimonial.update", t.pk, {"approved": t.approved}, client_ip(request))
    return JsonResponse({"testimonial": testimonial_dict(t)})


@api({"GET": "events.view_auditlog"})
def staff_audit_log(request):
    qs = AuditLog.objects.select_related("actor")
    if request.GET.get("action"):
        qs = qs.filter(action=request.GET["action"][:60])
    return JsonResponse(_page(request, qs, lambda a: {
        "id": a.pk, "actor": a.actor.get_username() if a.actor else None, "action": a.action, "object": a.object, "detail": a.detail,
        "ip": a.ip, "at": svc.iso(a.at)}))
