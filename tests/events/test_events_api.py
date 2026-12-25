"""HTTP layer: public endpoints, CSRF, rate limits, permission matrix, CSV, privacy of feedback."""
import csv
import io
import json
from datetime import timedelta

import pytest
from django.test import Client

from events import services as s
from events.models import AuditLog, Certificate, Event, Feedback, OutboxMessage, Registration
from events.models import Testimonial as Quote

pytestmark = pytest.mark.django_db
JSON = "application/json"


def post(c, path, data=None, method="post", **kw):
    return getattr(c, method)(path, json.dumps(data if data is not None else {}), content_type=JSON, **kw)


def body(r):
    return json.loads(r.content)


@pytest.fixture
def live_event(mk_event, base):
    """Check-in window is open right now."""
    return mk_event(starts_at=base + timedelta(minutes=30), registration_closes_at=base + timedelta(minutes=20),
                    registration_opens_at=base - timedelta(days=2))


@pytest.fixture
def past_event(mk_event, base):
    return mk_event(name="Old Talk", registration_opens_at=base - timedelta(days=10), registration_closes_at=base - timedelta(days=3),
                    starts_at=base - timedelta(days=2))


def attend(ev, i=1, comment=None, now=None):
    reg, token, _ = s.register(ev.pk, {"full_name": "Ayesha Khan", "father_name": "Imran Khan", "email": f"s{i}@college.edu", "student_id": f"CS-{10000 + i}",
                                       "department": "[DEPARTMENT 1]", "semester": 3, "consent": True}, now=ev.registration_opens_at)
    s.check_in(token=token, now=ev.starts_at)
    if comment:
        s.submit_feedback(ev.pk, reg.student_id_display, reg.email, 5, 4, comment)
    return reg, token


# ------------------------------------------------------------------ public events


def test_events_list_shape_state_and_privacy(mk_event, register, base):
    open_ev = mk_event(capacity=1)
    register(open_ev, 1)
    register(open_ev, 2)
    mk_event(name="Soon", registration_opens_at=base + timedelta(days=1), registration_closes_at=base + timedelta(days=2), starts_at=base + timedelta(days=3))
    mk_event(name="Hidden", published=False)
    r = Client().get("/api/v1/events/?when=upcoming")
    data = body(r)
    assert r.status_code == 200 and data["server_now"].endswith("Z") and len(data["events"]) == 2
    by = {e["name"]: e for e in data["events"]}
    assert by["Hack Night"]["state"] == "full" and by["Hack Night"]["seats_taken"] == 1 and by["Hack Night"]["seats_left"] == 0
    assert by["Soon"]["state"] == "soon" and by["Soon"]["seats_left"] == 60
    text = r.content.decode()
    assert "college.edu" not in text and "Ayesha" not in text and "CS-1000" not in text
    assert Client().get(f"/api/v1/events/{open_ev.pk}/").status_code == 200
    assert Client().get("/api/v1/events/9999/").status_code == 404


def test_closed_state_uses_server_clock(mk_event, base, monkeypatch):
    ev = mk_event()
    monkeypatch.setattr(s, "server_now", lambda: ev.registration_cutoff + timedelta(seconds=1))
    assert body(Client().get(f"/api/v1/events/{ev.pk}/"))["event"]["state"] == "closed"


def test_meta_lists_departments():
    d = body(Client().get("/api/v1/meta/"))
    assert d["departments"] == ["[DEPARTMENT 1]", "[DEPARTMENT 2]", "[DEPARTMENT 3]"] and d["semester_max"] == 12


# ------------------------------------------------------------------ registration over HTTP


def test_register_replay_and_server_clock(mk_event, rd, monkeypatch):
    ev = mk_event()
    c = Client()
    payload = {**rd(1), "event_id": ev.pk}
    r = post(c, "/api/v1/registrations/", payload, headers={"Idempotency-Key": "abcdefgh1234"})
    reg = body(r)["registration"]
    assert r.status_code == 201 and reg["status"] == "confirmed" and reg["ticket_token"].startswith("TKT-") and reg["qr_png"].startswith("data:image/png")
    r2 = post(c, "/api/v1/registrations/", payload, headers={"Idempotency-Key": "abcdefgh1234"})
    assert r2.status_code == 200 and body(r2)["registration"]["ticket_token"] == reg["ticket_token"] and body(r2)["registration"]["replayed"]
    assert Registration.objects.count() == 1
    dup = post(c, "/api/v1/registrations/", {**rd(2, student_id="cs\u201010001"), "event_id": ev.pk})
    assert dup.status_code == 409 and body(dup)["error"]["code"] == "duplicate_registration"
    # a browser claiming a different time changes nothing: only the server clock counts
    monkeypatch.setattr(s, "server_now", lambda: ev.registration_opens_at - timedelta(minutes=1))
    early = post(c, "/api/v1/registrations/", {**rd(3), "event_id": ev.pk, "client_now": "2999-01-01T00:00:00Z"}, headers={"Date": "Mon, 01 Jan 2999 00:00:00 GMT"})
    assert early.status_code == 409 and body(early)["error"]["code"] == "registration_not_open"


def test_register_validation_errors_are_json(mk_event, rd):
    ev = mk_event()
    r = post(Client(), "/api/v1/registrations/", {**rd(1, semester=13), "event_id": ev.pk})
    err = body(r)["error"]
    assert r.status_code == 400 and err["code"] == "validation" and "semester" in err["fields"]
    assert post(Client(), "/api/v1/registrations/", rd(1)).status_code == 400  # no event
    bad = Client().post("/api/v1/registrations/", "{nope", content_type=JSON)
    assert bad.status_code == 400 and body(bad)["error"]["code"] == "invalid_json"


def test_waitlist_position_in_response(mk_event, rd):
    ev = mk_event(capacity=1)
    c = Client()
    post(c, "/api/v1/registrations/", {**rd(1), "event_id": ev.pk})
    reg = body(post(c, "/api/v1/registrations/", {**rd(2), "event_id": ev.pk}))["registration"]
    assert reg["status"] == "waitlisted" and reg["waitlist_position"] == 1


def test_method_not_allowed_and_correlation_id():
    r = Client().get("/api/v1/registrations/", headers={"X-Correlation-ID": "trace-1"})
    assert r.status_code == 405 and r["Allow"] == "POST" and r["X-Correlation-ID"] == "trace-1" and r["Cache-Control"] == "no-store"


def test_csrf_enforced_and_token_endpoint(mk_event, rd):
    ev = mk_event()
    c = Client(enforce_csrf_checks=True)
    r = post(c, "/api/v1/registrations/", {**rd(1), "event_id": ev.pk})
    assert r.status_code == 403 and body(r)["error"]["code"] == "csrf_failed"
    tok = body(c.get("/api/v1/csrf/"))["csrf_token"]
    ok = post(c, "/api/v1/registrations/", {**rd(1), "event_id": ev.pk}, headers={"X-CSRFToken": tok})
    assert ok.status_code == 201


# ------------------------------------------------------------------ recovery, feedback, certificate, verify


def test_recovery_endpoint_is_uniform_and_hides_ticket(mk_event, register):
    ev = mk_event()
    reg, token = register(ev, 1)
    hit = post(Client(), "/api/v1/tickets/recover/", {"student_id": "cs-10001", "email": "s1@college.edu"})
    miss = post(Client(), "/api/v1/tickets/recover/", {"student_id": "CS-55555", "email": "x@y.zz"})
    assert hit.status_code == miss.status_code == 202 and hit.content == miss.content
    assert token not in hit.content.decode()
    url = OutboxMessage.objects.get(kind="recovery").payload["recovery_url"]
    signed = url.rstrip("/").rsplit("/", 1)[1]
    r = post(Client(), "/api/v1/tickets/recover/redeem/", {"token": signed})
    assert r.status_code == 200 and body(r)["registration"]["ticket_token"] == token
    assert post(Client(), "/api/v1/tickets/recover/redeem/", {"token": "junk"}).status_code == 400


def test_recovery_per_student_limit_keeps_answer_identical(mk_event, register, settings):
    ev = mk_event()
    register(ev, 1)
    settings.EVENTS_RATE_LIMITS = {"recover-student": (1, 60)}
    first = post(Client(), "/api/v1/tickets/recover/", {"student_id": "CS-10001", "email": "s1@college.edu"})
    OutboxMessage.objects.all().delete()
    second = post(Client(), "/api/v1/tickets/recover/", {"student_id": "CS-10001", "email": "s1@college.edu"})
    assert first.content == second.content and second.status_code == 202 and OutboxMessage.objects.count() == 0


def test_feedback_and_claim_flow(live_event):
    reg, token, _ = s.register(live_event.pk, {"full_name": "Ayesha Khan", "father_name": "Imran Khan", "email": "a@b.cc", "student_id": "CS-777",
                                               "department": "[DEPARTMENT 1]", "semester": 3, "consent": True}, now=live_event.registration_opens_at)
    c = Client()
    ids = {"event_id": live_event.pk, "student_id": "cs-777", "email": "A@B.cc"}
    fb = {"rating": 5, "usefulness": 4, "comment": "Great"}
    r = post(c, "/api/v1/feedback/", {**ids, **fb})
    assert r.status_code == 404 and body(r)["error"]["code"] == "attendance_not_found"  # not checked in yet: the neutral answer
    s.check_in(token=token, now=live_event.starts_at)
    ok = post(c, "/api/v1/feedback/", {**ids, **fb})
    assert ok.status_code == 201 and body(ok) == {"status": "received", "certificate_available": True}
    again = post(c, "/api/v1/feedback/", {**ids, **fb})
    assert again.status_code == 409 and body(again)["error"]["code"] == "feedback_exists"
    wrong = post(c, "/api/v1/feedback/", {**ids, "email": "other@b.cc", **fb})
    unknown = post(c, "/api/v1/feedback/", {**ids, "student_id": "CS-999", **fb})
    assert wrong.status_code == unknown.status_code == 404 and body(wrong) == body(unknown)  # one answer: no enumeration
    # the certificate: event + student id + the registered email returns it directly, and nothing is emailed
    wrong_mail = post(c, "/api/v1/certificates/claim/", {**ids, "email": "other@b.cc"})
    nomatch = post(c, "/api/v1/certificates/claim/", {**ids, "student_id": "CS-999"})
    no_mail = post(c, "/api/v1/certificates/claim/", {"event_id": live_event.pk, "student_id": "cs-777"})
    assert wrong_mail.status_code == nomatch.status_code == 404 and body(wrong_mail) == body(nomatch)  # one neutral answer
    assert no_mail.status_code == 400 and body(no_mail)["error"]["code"] == "missing_fields"
    cert = body(post(c, "/api/v1/certificates/claim/", ids))["certificate"]
    assert not OutboxMessage.objects.filter(kind="certificate_link").exists()
    assert cert["public_id"].startswith("CERT-") and cert["holder_name"] == "Ayesha Khan" and cert["verify_url"].endswith(f"/verify/{cert['public_id']}/")
    v = body(Client().get(f"/api/v1/verify/{cert['public_id']}/"))
    assert v["valid"] and v["holder"] == "Ayesha K." and set(v) == {"valid", "status", "holder", "event", "issued_on"}
    unknown = Client().get("/api/v1/verify/CERT-AAAA-AAAA/")
    assert unknown.status_code == 200 and set(body(unknown)) == set(v) and body(unknown)["status"] == "unknown"


def test_student_endpoints_are_rate_limited(settings, mk_event):
    settings.EVENTS_RATE_LIMITS = {"verify": (3, 60), "ticket-student": (2, 60)}
    c = Client()
    codes = [c.get("/api/v1/verify/CERT-X/").status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]
    r = c.get("/api/v1/verify/CERT-X/")
    assert body(r)["error"]["code"] == "rate_limited" and r["Retry-After"] == "60"
    ev = mk_event()
    ids = {"event_id": ev.pk, "student_id": "CS-1", "email": "x@y.zz", "rating": 5, "usefulness": 5, "comment": "x"}
    got = [post(Client(), "/api/v1/feedback/", ids).status_code for _ in range(4)]
    assert got[:2] == [404, 404] and got[2:] == [429, 429]  # per-student guard stops token guessing


@pytest.mark.parametrize("bad_id", ["²", True, -1, "1e3", "99999999999999999999", 99999999999999999999, [1], {"a": 1}, None, "", 1.5])
@pytest.mark.parametrize("path", ["/api/v1/registrations/", "/api/v1/feedback/", "/api/v1/certificates/claim/", "/api/v1/staff/check-in/"])
def test_hostile_event_ids_never_cause_a_server_error(path, bad_id, rd, staff_client):
    payload = {**rd(1), "event_id": bad_id, "rating": 5, "usefulness": 5, "comment": "x"}
    client = staff_client("Organiser") if "staff" in path else Client()
    r = post(client, path, payload)
    assert 400 <= r.status_code < 500 and "error" in body(r), (r.status_code, r.content[:120])


def test_pathological_json_and_pagination_are_clean_errors(staff_client):
    r = Client().post("/api/v1/registrations/", "[" * 30000, content_type=JSON)
    assert r.status_code == 400 and body(r)["error"]["code"] == "invalid_json"
    c = staff_client("Admin")
    for qs in ("page=99999999999999999999", "page=²", "page_size=-5", "event=²"):
        assert c.get(f"/api/v1/staff/audit-log/?{qs}").status_code < 500
        assert c.get(f"/api/v1/staff/feedback/?{qs}").status_code < 500


def test_no_feedback_in_any_public_response(past_event, base, mk_event, rd):
    secret = "SECRETFEEDBACKTEXT-9d41"
    reg, token = attend(past_event, 1, comment=secret)
    other, other_token = attend(past_event, 2)
    c = Client()
    Quote.objects.create(quote="Public quote", approved=True)
    cert, _ = s.issue_certificate(Registration.objects.get(pk=reg.pk), now=base)
    ids = {"event_id": past_event.pk, "student_id": other.student_id_display, "email": other.email, "usefulness": 3}
    open_ev = mk_event(name="Open one")
    responses = [
        post(c, "/api/v1/registrations/", {**rd(50), "event_id": open_ev.pk}), c.get("/api/v1/events/?when=upcoming"),
        c.get("/api/v1/meta/"), c.get("/api/v1/csrf/"), c.get("/api/v1/events/"), c.get("/api/v1/events/?when=past"),
        c.get(f"/api/v1/events/{past_event.pk}/"), c.get("/api/v1/testimonials/"), c.get(f"/api/v1/verify/{cert.public_id}/"),
        post(c, "/api/v1/tickets/recover/", {"student_id": reg.student_id_display, "email": reg.email}),
        post(c, "/api/v1/tickets/recover/redeem/", {"token": s.build_recovery_link(reg.pk).rstrip("/").rsplit("/", 1)[1]}),
        post(c, "/api/v1/feedback/", {**ids, "rating": 4, "comment": "another-private-comment"}),
        post(c, "/api/v1/feedback/", {**ids, "rating": 4, "comment": "again"}),
        post(c, "/api/v1/certificates/claim/", {"event_id": past_event.pk, "student_id": reg.student_id_display, "email": reg.email}),
        post(c, "/api/v1/ideas/", {"title": "Private idea", "description": "Private idea text", "email": "who@example.test"}),
    ]
    assert all(r.status_code in (200, 201, 202, 409) for r in responses), [r.status_code for r in responses]

    def keys(o):
        if isinstance(o, dict):
            for k, v in o.items():
                yield k
                yield from keys(v)
        elif isinstance(o, list):
            for v in o:
                yield from keys(v)

    for r in responses:
        text = r.content.decode()
        assert secret not in text and "another-private-comment" not in text
        if "testimonials" not in body(r):  # a testimonial may carry its own staff-approved rating
            assert not {"comment", "feedback", "rating"} & set(keys(body(r)))


# ------------------------------------------------------------------ staff: permission matrix


@pytest.fixture
def world(live_event, mk_event):
    """One live event with a confirmed, checked-in student with feedback, plus ids used by the matrix."""
    reg, token = attend(live_event, 1, comment="private words")
    Registration.objects.filter(pk=reg.pk).update(accessibility_needs="wheelchair ramp")
    cert = Certificate.objects.create(registration=reg, public_id=s.new_certificate_id(), issued_at=live_event.starts_at)
    fb = Feedback.objects.get(registration=reg)
    t = Quote.objects.create(quote="q")
    return {"event": live_event, "reg": reg, "token": token, "cert": cert, "fb": fb, "t": t}


# (method, path template, body, roles that may call it)
ALL, ORG, ADMIN = {"v", "o", "a"}, {"o", "a"}, {"a"}
MATRIX = [
    ("get", "/api/v1/staff/me/", None, ALL),
    ("get", "/api/v1/staff/events/", None, ALL),
    ("get", "/api/v1/staff/events/{e}/", None, ALL),
    ("get", "/api/v1/staff/events/{e}/registrations/", None, ALL),
    ("post", "/api/v1/staff/check-in/", {"event_id": "{e}", "student_id": "CS-10001"}, ALL),
    ("get", "/api/v1/staff/events/{e}/registrations/export.csv", None, ORG),
    ("post", "/api/v1/staff/events/{e}/certificates/bulk-issue/", {}, ORG),
    ("get", "/api/v1/staff/feedback/", None, ORG),
    ("get", "/api/v1/staff/certificates/", None, ORG),
    ("post", "/api/v1/staff/certificates/{c}/revoke/", {}, ORG),
    ("post", "/api/v1/staff/certificates/{c}/restore/", {}, ORG),
    ("get", "/api/v1/staff/testimonials/", None, ORG),
    ("patch", "/api/v1/staff/testimonials/{t}/", {"approved": True}, ORG),
    ("patch", "/api/v1/staff/events/{e}/", {"about": "hi"}, ORG),
    ("post", "/api/v1/staff/registrations/{r}/cancel/", {}, ORG),
    ("delete", "/api/v1/staff/feedback/{f}/", None, ORG),
    ("get", "/api/v1/staff/audit-log/", None, ADMIN),
    ("delete", "/api/v1/staff/testimonials/{t}/", None, ORG),
    ("delete", "/api/v1/staff/events/{e}/", None, ADMIN),
]
ROLES = {"v": "Check-in volunteer", "o": "Organiser", "a": "Admin"}


@pytest.mark.parametrize("method,path,data,allowed", MATRIX, ids=[f"{m} {p}" for m, p, _, _ in MATRIX])
def test_permission_matrix(method, path, data, allowed, world, staff_client):
    ids = {"e": world["event"].pk, "r": world["reg"].pk, "c": world["cert"].pk, "f": world["fb"].pk, "t": world["t"].pk}
    url = path.format(**ids)
    payload = json.loads(json.dumps(data).replace('"{e}"', str(ids["e"]))) if data is not None else None
    anon = Client()
    assert getattr(anon, method)(url, **({"data": json.dumps(payload), "content_type": JSON} if payload is not None else {})).status_code == 401
    for key, role in ROLES.items():
        c = staff_client(role)
        kw = {"data": json.dumps(payload), "content_type": JSON} if payload is not None else {}
        r = getattr(c, method)(url, **kw)
        if key in allowed:
            assert r.status_code < 400, (role, r.status_code, r.content[:200])
        else:
            assert r.status_code == 403 and body(r)["error"]["code"] == "forbidden", (role, r.status_code)
        if method == "delete" and key in allowed:
            return  # the object is gone for the next role; permission already proven
    # non-staff users and inactive users never get in
    from django.contrib.auth.models import User

    plain = User.objects.create_user("plain", password="x")
    c = Client()
    c.force_login(plain)
    assert getattr(c, method)(url).status_code == 401


def test_two_factor_required_when_enabled(settings, staff_client):
    settings.STAFF_REQUIRE_OTP = True
    r = staff_client("Admin").get("/api/v1/staff/events/")
    assert r.status_code == 403 and body(r)["error"]["code"] == "two_factor_required"


def test_volunteer_sees_no_accessibility_or_contact(world, staff_client):
    path = f"/api/v1/staff/events/{world['event'].pk}/registrations/"
    vol = body(staff_client("Check-in volunteer").get(path))["results"][0]
    assert "accessibility_needs" not in vol and "email" not in vol and "father_name" not in vol and vol["full_name"] == "Ayesha Khan"
    org = body(staff_client("Organiser").get(path))["results"][0]
    assert org["accessibility_needs"] == "wheelchair ramp" and org["email"] == "s1@college.edu"
    r = staff_client("Check-in volunteer").post("/api/v1/staff/check-in/", json.dumps({"ticket_token": world["token"], "event_id": world["event"].pk}), content_type=JSON)
    assert r.status_code == 200 and body(r)["already_checked_in"] is True and "email" not in r.content.decode() and "wheelchair" not in r.content.decode()


def test_registration_list_pagination_and_filters(live_event, register, staff_client):
    for i in range(1, 8):
        register(live_event, i)
    c = staff_client("Organiser")
    d = body(c.get(f"/api/v1/staff/events/{live_event.pk}/registrations/?page=2&page_size=3"))
    assert d["total"] == 7 and d["pages"] == 3 and [r["join_order"] for r in d["results"]] == [4, 5, 6]
    assert body(c.get(f"/api/v1/staff/events/{live_event.pk}/registrations/?q=cs-10003"))["total"] == 1
    assert body(c.get(f"/api/v1/staff/events/{live_event.pk}/registrations/?page_size=1000"))["page_size"] == 100
    assert c.get(f"/api/v1/staff/events/{live_event.pk}/registrations/?page=x").status_code == 400


# ------------------------------------------------------------------ CSV export


def test_csv_export_protects_formulas_and_survives_hostile_text(live_event, staff_client, rd):
    hostile = ["=HYPERLINK(\"http://evil\",\"x\")", "+1+1", "-2+3", "@SUM(A1)", "\t=1", "<script>alert(1)</script>", "Ali \U0001F600 \U0001F468\u200d\U0001F469", "A" * 80,
               'quote"comma,newline\nend']
    for i, name in enumerate(hostile, start=1):
        Registration.objects.create(event=live_event, student_id_normalized=f"X-{i}", student_id_display=f"x-{i}", full_name=name, father_name=name,
                                    email=f"e{i}@x.yy", department="[DEPARTMENT 1]", semester=1, accessibility_needs=name, consented_at=live_event.starts_at,
                                    status="confirmed", join_order=i, ticket_token_hash=f"{i:064d}")
    r = staff_client("Organiser").get(f"/api/v1/staff/events/{live_event.pk}/registrations/export.csv")
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv") and "attachment" in r["Content-Disposition"]
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    header, data = rows[0], rows[1:]
    assert len(data) == len(hostile) and "accessibility_needs" in header
    name_col, access_col = header.index("full_name"), header.index("accessibility_needs")
    for row, original in zip(data, hostile):
        assert row[name_col] == ("'" + original if original[0] in "=+-@\t\r" else original)
        assert row[access_col] == row[name_col]
        assert not row[name_col].startswith(("=", "+", "-", "@", "\t", "\r"))
    entry = AuditLog.objects.get(action="registrations.export")
    assert entry.detail["rows"] == len(hostile) and entry.actor is not None and entry.object == str(live_event.pk)


def test_export_denied_to_volunteer_and_logged_nothing(world, staff_client):
    r = staff_client("Check-in volunteer").get(f"/api/v1/staff/events/{world['event'].pk}/registrations/export.csv")
    assert r.status_code == 403 and not AuditLog.objects.filter(action="registrations.export").exists()


def test_export_without_accessibility_permission_omits_column(world, make_staff):
    from django.contrib.auth.models import Permission

    u = make_staff()
    u.user_permissions.add(Permission.objects.get(codename="export_registrations"))
    c = Client()
    c.force_login(u)
    text = c.get(f"/api/v1/staff/events/{world['event'].pk}/registrations/export.csv").content.decode("utf-8-sig")
    assert "accessibility_needs" not in text and "wheelchair" not in text


# ------------------------------------------------------------------ staff actions


def test_event_crud_timezone_and_validation(settings, staff_client):
    settings.SOCIETY_TIMEZONE = "Asia/Karachi"
    c = staff_client("Admin")
    data = {"name": "  Robo Day ", "category": "Competitions", "venue": "Hall", "capacity": 10, "starts_at": "2031-05-02T18:00",
            "registration_opens_at": "2031-04-01T09:00", "registration_closes_at": "2031-05-01T09:00+05:00", "theme": 3}
    r = post(c, "/api/v1/staff/events/", data)
    ev = body(r)["event"]
    assert r.status_code == 201 and ev["name"] == "Robo Day" and ev["starts_at"].startswith("2031-05-02T13:00:00") and ev["theme"] == 3
    assert body(post(c, "/api/v1/staff/events/", {**data, "registration_closes_at": "2031-04-01T09:00"}))["error"]["code"] == "validation"
    assert post(c, "/api/v1/staff/events/", {**data, "capacity": 0}).status_code == 400
    assert post(c, "/api/v1/staff/events/", {**data, "theme": 9}).status_code == 400
    assert post(c, "/api/v1/staff/events/", {**data, "waitlist_capacity": -1}).status_code == 400
    assert post(c, "/api/v1/staff/events/", {**data, "video_url": "javascript:alert(1)"}).status_code == 400
    upd = post(c, f"/api/v1/staff/events/{ev['id']}/", {"capacity": 20, "waitlist_capacity": 4, "about": "<b>hi</b>"}, method="patch")
    assert upd.status_code == 200 and body(upd)["event"]["capacity"] == 20 and body(upd)["event"]["waitlist_capacity"] == 4
    assert AuditLog.objects.filter(action="event.update").exists() and AuditLog.objects.filter(action="event.create").exists()
    assert post(c, f"/api/v1/staff/events/{ev['id']}/", {}, method="patch").status_code == 200


def test_staff_cancel_promote_and_check_in_over_http(live_event, register, staff_client):
    regs = [register(live_event, i)[0] for i in range(1, 3)]
    live_event.capacity = 1
    live_event.save()
    c = staff_client("Organiser")
    wl = register(live_event, 3)
    assert wl[0].status == "waitlisted"
    r = post(c, f"/api/v1/staff/registrations/{regs[0].pk}/cancel/")
    assert body(r)["registration"]["status"] == "cancelled"
    up = f"/api/v1/staff/registrations/{wl[0].pk}/promote/"
    assert body(post(c, up))["error"]["code"] == "no_free_seat"  # capacity 1, 1 still confirmed
    post(c, f"/api/v1/staff/registrations/{regs[1].pk}/cancel/")
    assert Registration.objects.get(pk=wl[0].pk).status == "waitlisted"
    assert post(staff_client("Check-in volunteer"), up).status_code == 403
    assert body(post(c, up))["registration"]["status"] == "confirmed"
    ci = post(c, "/api/v1/staff/check-in/", {"event_id": live_event.pk, "student_id": "CS-10003"})
    assert ci.status_code == 200 and body(ci)["already_checked_in"] is False
    again = post(c, "/api/v1/staff/check-in/", {"ticket_token": wl[1], "event_id": live_event.pk})
    assert body(again)["already_checked_in"] is True
    assert post(c, "/api/v1/staff/check-in/", {"event_id": live_event.pk, "student_id": "NOPE-1"}).status_code == 404


def test_feedback_staff_view_delete_and_certificate_actions(world, staff_client):
    c = staff_client("Organiser")
    fb = body(c.get("/api/v1/staff/feedback/"))
    assert fb["total"] == 1 and fb["results"][0]["comment"] == "private words" and fb["results"][0]["student_name"] == "Ayesha Khan" and fb["average_rating"] == 5.0
    certs = body(c.get("/api/v1/staff/certificates/"))
    assert certs["results"][0]["public_id"] == world["cert"].public_id
    rv = post(c, f"/api/v1/staff/certificates/{world['cert'].pk}/revoke/")
    assert body(rv)["certificate"]["revoked_at"] and body(Client().get(f"/api/v1/verify/{world['cert'].public_id}/"))["status"] == "revoked"
    post(c, f"/api/v1/staff/certificates/{world['cert'].pk}/restore/")
    assert body(Client().get(f"/api/v1/verify/{world['cert'].public_id}/"))["valid"] is True
    assert c.delete(f"/api/v1/staff/feedback/{world['fb'].pk}/").status_code == 200 and Feedback.objects.count() == 0
    actions = set(AuditLog.objects.values_list("action", flat=True))
    assert {"certificate.revoke", "certificate.restore", "feedback.delete"} <= actions
    # issuing through staff obeys the policy: a student who never gave feedback is refused
    other = Registration.objects.get(pk=world["reg"].pk)
    Certificate.objects.all().delete()
    refused = post(c, "/api/v1/staff/certificates/", {"registration_id": other.pk})
    assert refused.status_code == 200 or refused.status_code == 409
    assert refused.status_code == 409 and body(refused)["error"]["code"] == "not_eligible"


def test_testimonials_are_separate_from_feedback(world, staff_client):
    assert body(Client().get("/api/v1/testimonials/"))["testimonials"] == []  # empty by default
    c = staff_client("Organiser")
    r = post(c, "/api/v1/staff/testimonials/", {"quote": "  Loved it ", "attribution": "", "rating": 5})
    t = body(r)["testimonial"]
    assert r.status_code == 201 and t["approved"] is False and t["attribution"] == "A student"
    assert body(Client().get("/api/v1/testimonials/"))["testimonials"] == []
    post(c, f"/api/v1/staff/testimonials/{t['id']}/", {"approved": True}, method="patch")
    pub = body(Client().get("/api/v1/testimonials/"))["testimonials"]
    assert pub == [{"quote": "Loved it", "attribution": "A student", "rating": 5}]
    assert "private words" not in json.dumps(pub)
    assert post(c, "/api/v1/staff/testimonials/", {"quote": "x" * 301}).status_code == 400


def test_audit_log_readable_by_admin_only(world, staff_client):
    staff_client("Organiser").get(f"/api/v1/staff/events/{world['event'].pk}/registrations/export.csv")
    d = body(staff_client("Admin").get("/api/v1/staff/audit-log/?action=registrations.export"))
    assert d["total"] == 1 and d["results"][0]["actor"]
    me = body(staff_client("Check-in volunteer").get("/api/v1/staff/me/"))
    assert me["permissions"]["export_registrations"] is False and me["roles"] == ["Check-in volunteer"]

