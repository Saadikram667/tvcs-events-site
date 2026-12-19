"""Per-event switches, manual attendance, the feedback and certificate-link rework, private event ideas and event covers."""
import json
import uuid
from datetime import timedelta

import pytest
from django.core import mail
from django.test import Client

from events import cron, mailer, services as s
from events.models import AuditLog, Certificate, Event, EventIdea, Feedback, OutboxMessage, Registration
from society.models import MediaAsset

pytestmark = pytest.mark.django_db
JSON = "application/json"
PUBLIC_KEYS = ("registration_enabled", "feedback_enabled", "certificates_enabled")


def post(c, path, data=None, method="post"):
    return getattr(c, method)(path, json.dumps(data if data is not None else {}), content_type=JSON)


def body(r):
    return json.loads(r.content)


def code(r):
    return body(r)["error"]["code"]


def present(ev, register, i=1):
    """A registered, checked-in student; returns the fresh Registration."""
    reg, token = register(ev, i)
    s.check_in(token=token, now=ev.starts_at)
    return Registration.objects.select_related("event").get(pk=reg.pk)


def cover_asset(status="ready", kind="image", category="cover"):
    return MediaAsset.objects.create(kind=kind, category=category, storage_path=f"media/2026/{uuid.uuid4().hex}.png", original_name="c.png",
                                     content_type="image/png" if kind == "image" else "video/mp4", size_bytes=10, status=status)


# ------------------------------------------------------------------ switches


def test_switches_default_on_and_show_in_public_and_staff_json(mk_event, staff_client):
    ev = mk_event()
    public = body(Client().get(f"/api/v1/events/{ev.pk}/"))["event"]
    assert all(public[k] is True for k in PUBLIC_KEYS) and public["cover"] is None and public["state"] == "open"
    staff = body(staff_client("Organiser").get(f"/api/v1/staff/events/{ev.pk}/"))["event"]
    assert all(staff[k] is True for k in PUBLIC_KEYS) and staff["cover_id"] is None


def test_registration_off_refuses_but_the_event_stays_visible(mk_event, rd):
    ev = mk_event(registration_enabled=False)
    r = post(Client(), "/api/v1/registrations/", {**rd(1), "event_id": ev.pk})
    assert r.status_code == 409 and code(r) == "registration_off" and not Registration.objects.exists()
    listed = body(Client().get("/api/v1/events/"))["events"]
    assert [e["id"] for e in listed] == [ev.pk] and listed[0]["state"] == "off" and listed[0]["registration_enabled"] is False


def test_staff_create_and_edit_accept_the_switches(staff_client, base):
    c = staff_client("Organiser")
    data = {"name": "Walk-in night", "category": "Socials", "venue": "Hall", "capacity": 20, "registration_enabled": False, "feedback_enabled": False,
            "starts_at": (base + timedelta(days=5)).isoformat(), "registration_opens_at": (base - timedelta(days=1)).isoformat(),
            "registration_closes_at": (base + timedelta(days=4)).isoformat()}
    r = post(c, "/api/v1/staff/events/", data)
    ev = body(r)["event"]
    assert r.status_code == 201 and ev["registration_enabled"] is False and ev["feedback_enabled"] is False and ev["certificates_enabled"] is True
    r = post(c, f"/api/v1/staff/events/{ev['id']}/", {"certificates_enabled": False, "registration_enabled": True}, method="patch")
    assert body(r)["event"]["certificates_enabled"] is False and body(r)["event"]["registration_enabled"] is True
    bad = post(c, f"/api/v1/staff/events/{ev['id']}/", {"feedback_enabled": "no"}, method="patch")
    assert bad.status_code == 400 and code(bad) == "validation"


def test_feedback_off_refuses_and_certificates_ignore_the_feedback_policy(mk_event, register):
    ev = mk_event(feedback_enabled=False, requires_feedback=True)
    reg = present(ev, register)
    r = post(Client(), "/api/v1/feedback/", {"event_id": ev.pk, "student_id": reg.student_id_display, "email": reg.email,
                                              "rating": 5, "usefulness": 5, "comment": "x"})
    assert r.status_code == 409 and code(r) == "feedback_off" and not Feedback.objects.exists()
    assert s.certificate_ineligible(reg) is None  # requires_feedback only applies while feedback is on
    assert s.bulk_issue(ev.pk) == 1


def test_feedback_requirement_still_applies_when_feedback_is_on(mk_event, register):
    reg = present(mk_event(), register)
    assert s.certificate_ineligible(reg)[0] == "feedback_required"


def test_certificates_off_refuses_claim_issue_bulk_and_redeem_but_feedback_works(mk_event, register, make_staff):
    ev = mk_event(certificates_enabled=False)
    reg = present(ev, register)
    c = Client()
    r = post(c, "/api/v1/certificates/claim/", {"event_id": ev.pk, "student_id": reg.student_id_display, "email": reg.email})
    assert r.status_code == 409 and code(r) == "certificates_off" and not OutboxMessage.objects.filter(kind="certificate_link").exists()
    with pytest.raises(s.ServiceError) as e:
        s.issue_certificate(reg, make_staff("Organiser"))
    assert e.value.code == "certificates_off"
    with pytest.raises(s.ServiceError) as e:
        s.bulk_issue(ev.pk, make_staff("Organiser"))
    assert e.value.code == "certificates_off"
    with pytest.raises(s.ServiceError) as e:
        s.claim_certificate(reg.event_id, reg.student_id_display, reg.email)
    assert e.value.code == "certificates_off"
    ok = post(c, "/api/v1/feedback/", {"event_id": ev.pk, "student_id": reg.student_id_display, "email": reg.email,
                                       "rating": 4, "usefulness": 4, "comment": "fine"})
    assert ok.status_code == 201 and body(ok)["certificate_available"] is False


def test_event_with_everything_off_is_listed_and_its_media_stays_in_the_gallery(mk_event):
    ev = mk_event(registration_enabled=False, feedback_enabled=False, certificates_enabled=False)
    MediaAsset.objects.create(kind="image", category="bts", storage_path="events/1/x.jpg", original_name="x.jpg", content_type="image/jpeg",
                              size_bytes=5, status="ready", event=ev)
    assert [e["id"] for e in body(Client().get("/api/v1/events/"))["events"]] == [ev.pk]
    assert len(body(Client().get(f"/api/v1/media/?event={ev.pk}"))["items"]) == 1


# ------------------------------------------------------------------ manual attendance


def attendance(c, ev, **kw):
    return post(c, f"/api/v1/staff/events/{ev.pk}/attendance/", {"student_id": "ab-123", "full_name": "Walk In", "email": "walk@example.test", **kw})


def test_manual_attendance_creates_a_confirmed_checked_in_registration(mk_event, staff_client):
    ev = mk_event(registration_enabled=False, capacity=1)
    c = staff_client("Check-in volunteer")
    r = attendance(c, ev)
    reg = body(r)["registration"]
    assert r.status_code == 201 and body(r)["created"] and reg["status"] == "confirmed" and reg["source"] == "manual" and reg["semester"] is None
    assert reg["checked_in_at"] and reg["student_id"] == "ab-123"
    again = attendance(c, ev, student_id="AB 123")  # same student: found, never duplicated
    assert again.status_code == 200 and body(again)["already_checked_in"] and not body(again)["created"]
    assert attendance(c, ev, student_id="XY-9", full_name="Second Walk In").status_code == 201  # capacity is ignored
    assert Registration.objects.filter(event=ev).count() == 2 and AuditLog.objects.filter(action="attendance.manual").count() == 3


def test_manual_attendance_promotes_a_waitlisted_student_and_keeps_the_email(mk_event, register, staff_client):
    ev = mk_event(capacity=1)
    register(ev, 1)
    wl, _ = register(ev, 2)
    assert wl.status == "waitlisted"
    r = attendance(staff_client("Organiser"), ev, student_id=wl.student_id_display, email="other@example.test")
    reg = Registration.objects.get(pk=wl.pk)
    assert r.status_code == 200 and reg.status == "confirmed" and reg.checked_in_at and reg.email == wl.email and reg.source == "online"


def test_manual_attendance_rules(mk_event, staff_client):
    c = staff_client("Organiser")
    ev = mk_event()
    r = post(c, f"/api/v1/staff/events/{ev.pk}/attendance/", {"student_id": "AB-1", "full_name": "No Mail"})
    assert r.status_code == 400 and "email" in body(r)["error"]["fields"]  # feedback or certificates are on: an address is needed
    quiet = mk_event(feedback_enabled=False, certificates_enabled=False)
    assert post(c, f"/api/v1/staff/events/{quiet.pk}/attendance/", {"student_id": "AB-1", "full_name": "No Mail"}).status_code == 201
    for bad in ({"student_id": "", "full_name": "A B"}, {"student_id": "AB-2", "full_name": ""}, {"student_id": "AB-2", "full_name": "X", "email": "nope"},
                {"student_id": 5, "full_name": "A B"}):
        assert post(c, f"/api/v1/staff/events/{quiet.pk}/attendance/", bad).status_code == 400
    assert post(c, "/api/v1/staff/events/9999/attendance/", {"student_id": "AB-2", "full_name": "A B"}).status_code == 404


def test_manual_attendance_is_gated_by_the_check_in_permission(mk_event):
    ev = mk_event()
    assert attendance(Client(), ev).status_code == 401


def test_a_walk_in_can_send_feedback_and_unlock_a_certificate(mk_event, staff_client):
    ev = mk_event(registration_enabled=False)
    attendance(staff_client("Organiser"), ev)
    r = post(Client(), "/api/v1/feedback/", {"event_id": ev.pk, "student_id": "AB123", "email": "WALK@example.test", "rating": 5, "usefulness": 5, "comment": "ok"})
    assert r.status_code == 201 and body(r)["certificate_available"] is True


def test_walk_ins_without_semester_show_in_lists_and_csv(mk_event, staff_client):
    ev = mk_event(feedback_enabled=False, certificates_enabled=False)
    c = staff_client("Organiser")
    post(c, f"/api/v1/staff/events/{ev.pk}/attendance/", {"student_id": "AB-1", "full_name": "No Mail"})
    rows = body(c.get(f"/api/v1/staff/events/{ev.pk}/registrations/"))["results"]
    assert rows[0]["semester"] is None and rows[0]["source"] == "manual"
    assert c.get(f"/api/v1/staff/events/{ev.pk}/registrations/export.csv").status_code == 200


def test_retention_also_wipes_walk_ins_without_an_email(mk_event, settings, base):
    settings.RETENTION_DAYS = 30
    ev = mk_event(feedback_enabled=False, certificates_enabled=False, registration_opens_at=base - timedelta(days=100),
                  registration_closes_at=base - timedelta(days=60), starts_at=base - timedelta(days=50))
    reg, _, _ = s.manual_attendance(ev.pk, {"student_id": "AB-1", "full_name": "No Mail"}, now=ev.starts_at)
    assert cron.run_retention()["anonymised"] == 1
    reg.refresh_from_db()
    assert reg.full_name == "Removed" and reg.student_id_normalized.startswith("ANON-")


# ------------------------------------------------------------------ feedback


def test_feedback_needs_usefulness_and_shows_it_to_staff(mk_event, register, staff_client):
    ev = mk_event()
    reg = present(ev, register)
    ids = {"event_id": ev.pk, "student_id": reg.student_id_display, "email": reg.email, "rating": 4, "comment": "Keep the pizza"}
    assert code(post(Client(), "/api/v1/feedback/", ids)) == "validation"  # usefulness is required on new submissions
    assert post(Client(), "/api/v1/feedback/", {**ids, "usefulness": 6}).status_code == 400
    assert post(Client(), "/api/v1/feedback/", {**ids, "usefulness": 3}).status_code == 201
    row = body(staff_client("Organiser").get("/api/v1/staff/feedback/"))
    assert row["results"][0]["usefulness"] == 3 and row["average_usefulness"] == 3


def test_old_feedback_without_usefulness_is_valid_and_ticket_id_is_ignored(mk_event, register, staff_client):
    reg = present(mk_event(), register)
    Feedback.objects.create(registration=reg, rating=5, comment="old")
    assert body(staff_client("Organiser").get("/api/v1/staff/feedback/"))["results"][0]["usefulness"] is None
    reg2 = present(reg.event, register, 2)
    r = post(Client(), "/api/v1/feedback/", {"event_id": reg2.event_id, "student_id": reg2.student_id_display, "ticket_token": "TKT-X",
                                             "rating": 5, "usefulness": 5, "comment": "x"})
    assert r.status_code == 400 and code(r) == "missing_fields"  # the ticket no longer identifies anyone: the email does


def test_a_blank_email_never_matches_a_walk_in_without_one(mk_event, staff_client):
    ev = mk_event(feedback_enabled=True, certificates_enabled=False)
    s.manual_attendance(ev.pk, {"student_id": "AB-1", "full_name": "No Mail", "email": "n@example.test"})
    Registration.objects.update(email="")
    r = post(Client(), "/api/v1/feedback/", {"event_id": ev.pk, "student_id": "AB-1", "email": "", "rating": 5, "usefulness": 5, "comment": "x"})
    assert r.status_code == 400 and code(r) == "missing_fields"


# ------------------------------------------------------------------ certificate claim (download on the site, nothing emailed)


def test_claim_returns_the_certificate_only_to_an_eligible_student_with_the_right_email(mk_event, register):
    ev = mk_event()
    reg = present(ev, register)  # no feedback yet: not eligible
    c = Client()
    ask = lambda sid=reg.student_id_display, email=reg.email, eid=ev.pk: post(c, "/api/v1/certificates/claim/", {"event_id": eid, "student_id": sid, "email": email})
    first = ask()
    assert first.status_code == 409 and code(first) == "feedback_required"
    s.submit_feedback(ev.pk, reg.student_id_display, reg.email, 5, 5, "ok")
    strangers = [ask("NOBODY-1"), ask(email="other@example.test"), ask(eid=99999)]
    assert all(r.status_code == 404 and code(r) == "attendance_not_found" for r in strangers) and len({r.content for r in strangers}) == 1
    r = ask()
    card = body(r)["certificate"]
    assert r.status_code == 200 and card["public_id"].startswith("CERT-") and card["holder_name"] == reg.full_name and card["qr"]
    assert body(ask())["certificate"]["public_id"] == card["public_id"]  # the same certificate on every claim
    assert body(c.get(f"/api/v1/verify/{card['public_id']}/"))["valid"]
    assert not OutboxMessage.objects.filter(kind="certificate_link").exists()


@pytest.mark.parametrize("fields", [{"student_id": "", "email": "a@b.cc"}, {"student_id": "AB-1", "email": ""}])
def test_claim_without_a_student_id_or_email_is_a_validation_error(mk_event, fields):
    r = post(Client(), "/api/v1/certificates/claim/", {"event_id": mk_event().pk, **fields})
    assert r.status_code == 400 and code(r) == "missing_fields"


def test_claim_rechecks_eligibility_and_revocation(mk_event, register, make_staff):
    ev = mk_event()
    reg = present(ev, register)
    ids = {"event_id": ev.pk, "student_id": reg.student_id_display, "email": reg.email}
    r = post(Client(), "/api/v1/certificates/claim/", ids)
    assert r.status_code == 409 and code(r) == "feedback_required"
    s.submit_feedback(ev.pk, reg.student_id_display, reg.email, 5, 5, "ok")
    cert, _ = s.claim_certificate(reg.event_id, reg.student_id_display, reg.email)
    s.set_certificate_revoked(cert.pk, True, make_staff("Admin"))
    assert code(post(Client(), "/api/v1/certificates/claim/", ids)) == "certificate_revoked"


def test_old_queued_certificate_link_emails_are_skipped(mk_event, register):
    reg = present(mk_event(requires_feedback=False), register)
    OutboxMessage.objects.create(kind="certificate_link", to_email=reg.email, payload={"registration_id": reg.pk}, dedupe_key="old-link",
                                  available_at=s.server_now())
    assert mailer.drain()["skipped"] >= 1 and not [m for m in mail.outbox if "certificate" in m.subject.lower()]


def test_previously_issued_certificates_stay_verifiable_and_unchanged(mk_event, register, make_staff):
    ev = mk_event(requires_feedback=False)
    reg = present(ev, register)
    cert, _ = s.issue_certificate(reg, make_staff("Organiser"))
    Event.objects.filter(pk=ev.pk).update(certificates_enabled=False)
    assert body(Client().get(f"/api/v1/verify/{cert.public_id}/"))["valid"]
    with pytest.raises(s.ServiceError) as e:  # switching certificates off stops collection, never the verification of what was issued
        s.claim_certificate(reg.event_id, reg.student_id_display, reg.email)
    assert e.value.code == "certificates_off" and Certificate.objects.count() == 1


# ------------------------------------------------------------------ ideas


IDEA = {"title": "Retro game night", "description": "A relaxed evening of old games.", "event_type": "Social", "name": "Sam", "email": "Sam@Example.test"}


def test_public_idea_is_saved_privately_with_a_neutral_answer(staff_client):
    r = post(Client(), "/api/v1/ideas/", IDEA)
    assert r.status_code == 201 and body(r) == s.GENERIC_IDEA
    idea = EventIdea.objects.get()
    assert idea.status == "new" and idea.email == "sam@example.test" and len(idea.fingerprint) == 64 and "127.0.0.1" not in idea.fingerprint
    for path in ("/api/v1/events/", "/api/v1/testimonials/", "/api/v1/meta/", "/api/v1/site/"):
        assert "Retro game night" not in Client().get(path).content.decode()


def test_a_filled_honeypot_is_answered_the_same_and_still_saved_but_archived():
    r = post(Client(), "/api/v1/ideas/", {**IDEA, "website": "http://spam.example"})
    assert r.status_code == 201 and body(r) == s.GENERIC_IDEA and EventIdea.objects.get().status == "archived"


@pytest.mark.parametrize("bad", [{"title": ""}, {"title": "x" * 121}, {"description": ""}, {"description": "x" * 1001}, {"event_type": "x" * 61},
                                 {"name": "x" * 81}, {"email": "not-an-email"}, {"title": 5}, {"email": "=cmd@x.yz"}])
def test_idea_validation(bad):
    r = post(Client(), "/api/v1/ideas/", {**IDEA, **bad})
    assert r.status_code == 400 and code(r) == "validation" and not EventIdea.objects.exists()


def test_optional_idea_fields_may_be_empty():
    assert post(Client(), "/api/v1/ideas/", {"title": "T", "description": "D"}).status_code == 201


def test_idea_rate_limit_per_address(settings):
    settings.EVENTS_RATE_LIMITS = {"idea": (2, 60)}
    got = [post(Client(), "/api/v1/ideas/", IDEA).status_code for _ in range(3)]
    assert got == [201, 201, 429]


def test_staff_review_flow_and_permissions(staff_client):
    for i in range(3):
        EventIdea.objects.create(title=f"Idea {i}", description="d")
    EventIdea.objects.filter(title="Idea 2").update(status="planned")
    org, vol = staff_client("Organiser"), staff_client("Check-in volunteer")
    assert vol.get("/api/v1/staff/ideas/").status_code == 403 and Client().get("/api/v1/staff/ideas/").status_code == 401
    data = body(org.get("/api/v1/staff/ideas/"))
    assert data["total"] == 3 and data["counts"] == {"new": 2, "review": 0, "planned": 1, "archived": 0}
    assert body(org.get("/api/v1/staff/ideas/?status=planned"))["total"] == 1
    assert org.get("/api/v1/staff/ideas/?status=bogus").status_code == 400
    pk = EventIdea.objects.get(title="Idea 0").pk
    assert body(post(org, f"/api/v1/staff/ideas/{pk}/", {"status": "review"}, method="patch"))["idea"]["status"] == "review"
    assert post(org, f"/api/v1/staff/ideas/{pk}/", {"status": "nope"}, method="patch").status_code == 400
    assert post(vol, f"/api/v1/staff/ideas/{pk}/", {"status": "new"}, method="patch").status_code == 403
    assert org.delete(f"/api/v1/staff/ideas/{pk}/").status_code == 200 and not EventIdea.objects.filter(pk=pk).exists()
    assert org.delete("/api/v1/staff/ideas/9999/").status_code == 404
    assert {"idea.update", "idea.delete"} <= set(AuditLog.objects.values_list("action", flat=True))
    assert body(org.get("/api/v1/staff/me/"))["permissions"]["review_ideas"] is True and body(vol.get("/api/v1/staff/me/"))["permissions"]["review_ideas"] is False


def test_retention_wipes_personal_fields_of_old_ideas_but_keeps_the_text(settings, base):
    settings.RETENTION_DAYS = 30
    old = EventIdea.objects.create(**{k: IDEA[k] for k in ("title", "description", "name", "email")}, fingerprint="f" * 64)
    EventIdea.objects.filter(pk=old.pk).update(created_at=base - timedelta(days=60))
    fresh = EventIdea.objects.create(title="Fresh", description="d", name="Kept", email="k@example.test")
    assert cron.run_retention(now=base)["ideas_anonymised"] == 1
    old.refresh_from_db()
    fresh.refresh_from_db()
    assert (old.name, old.email, old.fingerprint, old.title) == ("", "", "", "Retro game night") and fresh.name == "Kept"
    assert cron.run_retention(now=base)["ideas_anonymised"] == 0


# ------------------------------------------------------------------ covers


def event_body(base, **kw):
    return {"name": "Cover night", "category": "Talks", "venue": "Hall", "capacity": 20, "starts_at": (base + timedelta(days=5)).isoformat(),
            "registration_opens_at": (base - timedelta(days=1)).isoformat(), "registration_closes_at": (base + timedelta(days=4)).isoformat(), **kw}


def test_cover_on_create_and_public_json(staff_client, base):
    a = cover_asset()
    c = staff_client("Organiser")
    r = post(c, "/api/v1/staff/events/", event_body(base, cover_id=a.pk, cover_focus_x=20, cover_focus_y=80))
    ev = body(r)["event"]
    assert r.status_code == 201 and ev["cover_id"] == a.pk
    cover = body(Client().get(f"/api/v1/events/{ev['id']}/"))["event"]["cover"]
    assert set(cover) == {"url", "focus_x", "focus_y"} and cover["focus_x"] == 20 and cover["focus_y"] == 80 and a.storage_path in cover["url"]


@pytest.mark.parametrize("make", [lambda: cover_asset(category="bts"), lambda: cover_asset(status="pending"), lambda: cover_asset(kind="video"), lambda: None])
def test_cover_must_be_a_ready_cover_image(staff_client, base, make):
    a = make()
    r = post(staff_client("Organiser"), "/api/v1/staff/events/", event_body(base, cover_id=a.pk if a else 99999))
    assert r.status_code == 400 and "cover_id" in body(r)["error"]["fields"]


@pytest.mark.parametrize("focus", [-1, 101, "x", 1.5, True])
def test_cover_focus_is_a_percentage(staff_client, base, focus):
    assert post(staff_client("Organiser"), "/api/v1/staff/events/", event_body(base, cover_focus_x=focus)).status_code == 400


def test_replacing_or_clearing_a_cover_removes_the_old_asset_and_deleting_the_event_removes_it_too(staff_client, base, django_capture_on_commit_callbacks):
    first, second = cover_asset(), cover_asset()
    c = staff_client("Admin")
    ev = body(post(c, "/api/v1/staff/events/", event_body(base, cover_id=first.pk)))["event"]
    url = f"/api/v1/staff/events/{ev['id']}/"
    post(c, url, {"cover_id": second.pk}, method="patch")
    assert not MediaAsset.objects.filter(pk=first.pk).exists() and MediaAsset.objects.filter(pk=second.pk).exists()
    post(c, url, {"cover_focus_x": 10}, method="patch")  # unrelated edits keep the cover
    assert Event.objects.get(pk=ev["id"]).cover_id == second.pk
    post(c, url, {"cover_id": None}, method="patch")
    assert not MediaAsset.objects.filter(pk=second.pk).exists() and body(Client().get(f"/api/v1/events/{ev['id']}/"))["event"]["cover"] is None
    third = cover_asset()
    post(c, url, {"cover_id": third.pk}, method="patch")
    with django_capture_on_commit_callbacks(execute=False):
        assert c.delete(url).status_code == 200
    assert not MediaAsset.objects.filter(pk=third.pk).exists()


def test_a_cover_shared_by_two_events_is_kept_until_the_last_one_lets_go(staff_client, base):
    a = cover_asset()
    c = staff_client("Admin")
    e1 = body(post(c, "/api/v1/staff/events/", event_body(base, cover_id=a.pk)))["event"]["id"]
    e2 = body(post(c, "/api/v1/staff/events/", event_body(base, cover_id=a.pk)))["event"]["id"]
    post(c, f"/api/v1/staff/events/{e1}/", {"cover_id": None}, method="patch")
    assert MediaAsset.objects.filter(pk=a.pk).exists()
    post(c, f"/api/v1/staff/events/{e2}/", {"cover_id": None}, method="patch")
    assert not MediaAsset.objects.filter(pk=a.pk).exists()
