"""Service-level rules: validators, window, duplicates, waitlist, check-in, feedback, certificates."""
from datetime import timedelta

import pytest

from events import services as s
from events.models import Certificate, Event, Feedback, OutboxMessage, Registration

pytestmark = pytest.mark.django_db


def code_of(exc):
    return exc.value.code


# ------------------------------------------------------------------ normalisation and validators


@pytest.mark.parametrize("raw", ["CS-12345", " cs-12345 ", "cs‐12345", "CS–12345", "cs−12345", "ＣＳ－12345", "c s - 1 2 3 4 5", "‮cs-12345​"])
def test_student_id_normalisation_lookalikes(raw):
    assert s.normalize_student_id(raw) == "CS12345"


@pytest.mark.parametrize("raw", ["CS-123", "CS 123", "cs123", " c-s 1-2-3 ", "CS–123"])
def test_dash_space_and_plain_spellings_are_one_student(raw):
    assert s.normalize_student_id(raw) == "CS123"  # one seat per student, however the ID is typed


def test_student_id_validation_bounds():
    ok = lambda v: bool(s.SID_RE.match(s.normalize_student_id(v)))
    assert ok("ABC") and ok("A" * 20) and ok("1-23")
    assert not ok("AB") and not ok("1-2") and not ok("A" * 21) and not ok("CS_123") and not ok("") and not ok("CS 12345é")


def test_all_field_errors_and_first_message(rd):
    bad = {"full_name": "", "father_name": "J0hn", "email": "nope", "student_id": "x", "department": "Magic", "semester": 13, "consent": False}
    with pytest.raises(s.ServiceError) as e:
        s.validate_registration(bad)
    assert set(e.value.fields) == {"full_name", "father_name", "email", "student_id", "department", "semester", "consent"}
    assert e.value.message == "Enter your full name."


@pytest.mark.parametrize("field,value", [
    ("full_name", ""), ("full_name", "A"), ("full_name", "Ali3"), ("full_name", "<script>alert(1)</script>"), ("full_name", "A" * 600),
    ("full_name", "Ali \U0001F600"), ("father_name", ""), ("email", ""), ("email", "a@b"), ("email", "a b@c.de"),
    ("student_id", ""), ("student_id", "ab"), ("department", ""), ("department", "Nope"), ("semester", 0), ("semester", 13),
    ("semester", ""), ("semester", "1.5"), ("semester", "abc"), ("semester", True), ("consent", False), ("consent", "yes")])
def test_rejected_inputs(rd, field, value):
    with pytest.raises(s.ServiceError) as e:
        s.validate_registration(rd(**{field: value}))
    assert field in e.value.fields


@pytest.mark.parametrize("name", ["Ayesha Khan", "O'Brien", "Anne-Marie", "Zoë", "محمد علی", "D’Souza Jr.", "李小龍"])
def test_names_accepted(rd, name):
    assert s.validate_registration(rd(full_name=name))["full_name"] == name


def test_email_is_lowercased_and_semester_bounds(rd):
    c = s.validate_registration(rd(email="  Ali@College.EDU ", semester="12"))
    assert c["email"] == "ali@college.edu" and c["semester"] == 12
    assert s.validate_registration(rd(semester=1))["semester"] == 1


# ------------------------------------------------------------------ registration window (server clock only)


def test_window_enforced_with_injected_now(mk_event, rd, base):
    ev = mk_event()
    before, after = ev.registration_opens_at - timedelta(seconds=1), ev.starts_at - timedelta(seconds=1)
    with pytest.raises(s.ServiceError) as e:
        s.register(ev.pk, rd(1), now=before)
    assert e.value.code == "registration_not_open" and e.value.status == 409 and "opens_at" in e.value.extra
    assert s.register(ev.pk, rd(2), now=ev.registration_opens_at)[0].status == "confirmed"  # opening instant is open
    with pytest.raises(s.ServiceError) as e:
        s.register(ev.pk, rd(3), now=ev.registration_closes_at)  # closes_at <= starts_at: cutoff is closes_at
    assert e.value.code == "registration_closed"
    assert Registration.objects.count() == 1
    assert after > ev.registration_closes_at  # (documents that "after" is also closed)


def test_cutoff_is_the_earlier_of_close_and_start(mk_event, rd, base):
    ev = mk_event(registration_closes_at=base + timedelta(days=8), starts_at=base + timedelta(days=8))
    assert ev.registration_cutoff == ev.starts_at
    with pytest.raises(s.ServiceError):
        s.register(ev.pk, rd(1), now=ev.starts_at)


def test_unpublished_or_missing_event_is_404(mk_event, rd, base):
    ev = mk_event(published=False)
    for pk in (ev.pk, 9999):
        with pytest.raises(s.ServiceError) as e:
            s.register(pk, rd(1), now=base)
        assert e.value.code == "event_not_found" and e.value.status == 404


def test_db_rejects_bad_event_times(base):
    from django.db import IntegrityError, transaction

    with pytest.raises(IntegrityError), transaction.atomic():
        Event.objects.create(name="x", category="c", venue="v", capacity=5, registration_opens_at=base, registration_closes_at=base,
                             starts_at=base + timedelta(days=1))


# ------------------------------------------------------------------ duplicates and idempotency


def test_duplicate_normalised_id_is_refused(mk_event, rd, base):
    ev = mk_event()
    s.register(ev.pk, rd(1, student_id="CS-12345"), now=base)
    for variant in ("cs-12345", " CS-12345 ", "CS‐12345", "cs−12345"):
        with pytest.raises(s.ServiceError) as e:
            s.register(ev.pk, rd(2, student_id=variant), now=base)
        assert e.value.code == "duplicate_registration" and "already registered" in e.value.message
    assert Registration.objects.count() == 1


def test_same_student_can_join_another_event_and_reregister_after_cancel(mk_event, rd, base):
    a, b = mk_event(), mk_event(name="Other")
    reg, _, _ = s.register(a.pk, rd(1), now=base)
    s.register(b.pk, rd(1), now=base)
    s.cancel_registration(reg.pk, now=base)
    again, _, _ = s.register(a.pk, rd(1), now=base)
    assert again.pk != reg.pk and again.join_order > reg.join_order


def test_idempotent_replay_returns_same_result(mk_event, rd, base):
    ev = mk_event()
    r1, t1, rep1 = s.register(ev.pk, rd(1), "key-12345678", now=base)
    r2, t2, rep2 = s.register(ev.pk, rd(1), "key-12345678", now=base + timedelta(days=30))  # even after the window closed
    assert (r1.pk, t1, rep1, rep2) == (r2.pk, t2, False, True)
    assert Registration.objects.count() == 1 and OutboxMessage.objects.filter(kind="ticket").count() == 1


def test_idempotency_key_reuse_for_other_request_conflicts(mk_event, rd, base):
    ev = mk_event()
    s.register(ev.pk, rd(1), "key-12345678", now=base)
    with pytest.raises(s.ServiceError) as e:
        s.register(ev.pk, rd(2), "key-12345678", now=base)
    assert e.value.code == "idempotency_conflict"
    with pytest.raises(s.ServiceError) as e:
        s.register(ev.pk, rd(2), "bad key!", now=base)
    assert e.value.code == "invalid_idempotency_key"


def test_ticket_token_is_hashed_and_stable(mk_event, rd, base):
    ev = mk_event()
    reg, token, _ = s.register(ev.pk, rd(1), now=base)
    assert token.startswith("TKT-") and token not in str(reg.ticket_token_hash) and len(reg.ticket_token_hash) == 64
    assert reg.ticket_token_hash == s.hash_token(token.lower().replace("-", " "))  # spacing/case forgiven
    assert s.ticket_token_for(reg) == token
    assert s.qr_png(token)[:8] == b"\x89PNG\r\n\x1a\n"


# ------------------------------------------------------------------ waitlist


def test_staff_choose_who_leaves_the_waitlist(mk_event, register, base):
    ev = mk_event(capacity=2)
    regs = [register(ev, i)[0] for i in range(1, 6)]
    assert [r.status for r in regs] == ["confirmed", "confirmed", "waitlisted", "waitlisted", "waitlisted"]
    assert [r.join_order for r in regs] == [1, 2, 3, 4, 5]
    with pytest.raises(s.ServiceError) as e:
        s.promote_registration(regs[3].pk, now=base)
    assert e.value.code == "no_free_seat"
    s.cancel_registration(regs[0].pk, now=base)
    s.cancel_registration(regs[0].pk, now=base)  # repeat cancel is a no-op
    st = lambda: {r.join_order: r.status for r in Registration.objects.filter(event=ev)}
    assert st() == {1: "cancelled", 2: "confirmed", 3: "waitlisted", 4: "waitlisted", 5: "waitlisted"}  # nobody moves up alone
    assert not OutboxMessage.objects.filter(kind="waitlist_promotion").exists()
    assert register(ev, 6)[0].status == "waitlisted"  # the freed seat is staff's to give, not the next visitor's
    s.promote_registration(regs[3].pk, now=base)  # not the first in line: staff decide
    assert st() == {1: "cancelled", 2: "confirmed", 3: "waitlisted", 4: "confirmed", 5: "waitlisted", 6: "waitlisted"}
    mail = OutboxMessage.objects.get(kind="waitlist_promotion")
    assert mail.to_email == regs[3].email and mail.status == "queued"
    for pk in (regs[3].pk, regs[0].pk):  # already on the list, cancelled
        with pytest.raises(s.ServiceError) as e:
            s.promote_registration(pk, now=base)
        assert e.value.code == "not_waitlisted"


@pytest.mark.parametrize("places", [0, 2])
def test_registration_closes_when_the_waitlist_is_full(mk_event, register, rd, base, places):
    ev = mk_event(capacity=1, waitlist_capacity=places)
    regs = [register(ev, i)[0] for i in range(1, places + 2)]
    assert [r.status for r in regs] == ["confirmed"] + ["waitlisted"] * places
    assert s.event_state(ev, 1, ev.registration_opens_at, places) == "sold"
    with pytest.raises(s.ServiceError) as e:
        s.register(ev.pk, rd(9), now=base)
    assert e.value.code == "event_full" and Registration.objects.count() == places + 1
    s.update_event(ev.pk, {"waitlist_capacity": places + 1})
    assert register(ev, 9)[0].status == "waitlisted"


def test_seats_beyond_the_waitlist_are_open_to_everyone(mk_event, register):
    ev = mk_event(capacity=1)
    register(ev, 1), register(ev, 2)
    s.update_event(ev.pk, {"capacity": 3})  # one new seat is held for the waiting student, one is open
    assert register(ev, 3)[0].status == "confirmed" and register(ev, 4)[0].status == "waitlisted"


def test_capacity_lowered_keeps_everyone_raised_moves_nobody(mk_event, register):
    ev = mk_event(capacity=3)
    for i in range(1, 6):
        register(ev, i)
    s.update_event(ev.pk, {"capacity": 1})
    assert Registration.objects.filter(status="confirmed").count() == 3  # nobody removed
    ev.refresh_from_db()
    assert s.event_state(ev, 3, ev.registration_opens_at) == "full"
    s.update_event(ev.pk, {"capacity": 4})
    assert Registration.objects.filter(event=ev, status="waitlisted").count() == 2


def test_event_update_validates_times(mk_event, base):
    ev = mk_event()
    with pytest.raises(s.ServiceError) as e:
        s.update_event(ev.pk, {"registration_closes_at": (ev.registration_opens_at - timedelta(hours=1)).isoformat()})
    assert "Opening must come before closing" in e.value.message


# ------------------------------------------------------------------ check-in


def test_check_in_window_and_repeat(mk_event, register, make_staff, base):
    ev = mk_event()
    reg, token = register(ev, 1)
    staff = make_staff("Check-in volunteer")
    early = ev.starts_at - timedelta(minutes=61)
    with pytest.raises(s.ServiceError) as e:
        s.check_in(token=token, staff=staff, now=early)
    assert e.value.code == "check_in_not_open"
    with pytest.raises(s.ServiceError) as e:
        s.check_in(token=token, staff=staff, now=ev.starts_at + timedelta(minutes=241))
    assert e.value.code == "check_in_closed"
    t0 = ev.starts_at - timedelta(minutes=60)  # window opens exactly 60 minutes before
    r, already = s.check_in(token=token, staff=staff, now=t0)
    assert not already and r.checked_in_at == t0 and r.checked_in_by == staff
    r2, already2 = s.check_in(event_id=ev.pk, student_id=" cs-10001 ", staff=staff, now=ev.starts_at + timedelta(days=3))  # repeat, any time
    assert already2 and r2.checked_in_at == t0


def test_check_in_refuses_waitlisted_cancelled_unknown(mk_event, register, make_staff, base):
    ev = mk_event(capacity=1)
    register(ev, 1)
    w, wtoken = register(ev, 2)
    now = ev.starts_at
    with pytest.raises(s.ServiceError) as e:
        s.check_in(token=wtoken, now=now)
    assert e.value.code == "waitlisted"
    with pytest.raises(s.ServiceError) as e:
        s.check_in(event_id=ev.pk, student_id="NOPE-1", now=now)
    assert e.value.code == "not_registered"
    with pytest.raises(s.ServiceError) as e:
        s.check_in(token="TKT-AAAA", now=now)
    assert e.value.code == "ticket_not_found"
    s.cancel_registration(Registration.objects.get(event=ev, join_order=1).pk, now=now)
    s.promote_registration(w.pk, now=now)
    assert s.check_in(token=wtoken, now=now)[0].status == "confirmed"


def test_custom_check_in_window(mk_event, register, base):
    ev = mk_event(check_in_opens_minutes_before=10, check_in_closes_minutes_after=5)
    _, token = register(ev, 1)
    with pytest.raises(s.ServiceError):
        s.check_in(token=token, now=ev.starts_at - timedelta(minutes=11))
    with pytest.raises(s.ServiceError):
        s.check_in(token=token, now=ev.starts_at + timedelta(minutes=6))
    assert s.check_in(token=token, now=ev.starts_at + timedelta(minutes=5))[1] is False


# ------------------------------------------------------------------ feedback


def attend(ev, register, i=1):
    reg, token = register(ev, i)
    s.check_in(token=token, now=ev.starts_at)
    return reg, token


def test_feedback_gating(mk_event, register):
    ev = mk_event(capacity=1)
    reg, token = register(ev, 1)
    sid = reg.student_id_display
    fb = lambda **kw: s.submit_feedback(**{"event_id": ev.pk, "student_id": sid, "email": reg.email, "rating": 5, "usefulness": 4, "comment": "Great", **kw})
    neutral = []
    for kw in (dict(email="wrong@college.edu"), dict(student_id="CS-99999"), {}):  # wrong email, unknown student, not checked in yet
        with pytest.raises(s.ServiceError) as e:
            fb(**kw)
        neutral.append((e.value.code, e.value.message, e.value.status))
    assert len(set(neutral)) == 1 and neutral[0][0] == "attendance_not_found"  # one answer: records cannot be enumerated
    wl, wl_token = register(ev, 2)
    with pytest.raises(s.ServiceError) as e:
        fb(student_id=wl.student_id_display, email=wl.email)  # waitlisted: the same answer
    assert (e.value.code, e.value.message, e.value.status) == neutral[0]
    s.check_in(token=token, now=ev.starts_at)
    for bad in (dict(rating=0), dict(rating=6), dict(rating=None), dict(rating="12"), dict(usefulness=None), dict(usefulness=0), dict(usefulness=True),
                dict(comment="   "), dict(comment="x" * 601)):
        with pytest.raises(s.ServiceError) as e:
            fb(**bad)
        assert e.value.code == "validation"
    assert fb(rating="4").rating == 4
    with pytest.raises(s.ServiceError) as e:
        fb()
    assert e.value.code == "feedback_exists" and Feedback.objects.count() == 1


def test_feedback_accepts_exactly_600_chars_and_cleans_text(mk_event, register):
    ev = mk_event()
    reg, token = attend(ev, register)
    f = s.submit_feedback(ev.pk, reg.student_id_display, reg.email.upper(), 3, 5, "  a‮\nb  " + "x" * 596)
    assert len(f.comment) == 600 and "‮" not in f.comment and "\n" not in f.comment


# ------------------------------------------------------------------ certificates


def test_certificate_policy_default_needs_checkin_and_feedback(mk_event, register):
    ev = mk_event(capacity=1)
    reg, token = register(ev, 1)
    wl, wl_token = register(ev, 2)
    claim = lambda r: s.claim_certificate(r.event_id, r.student_id_display, r.email)  # what the emailed link does
    for r, code in ((wl, "waitlisted"), (reg, "not_checked_in")):
        with pytest.raises(s.ServiceError) as e:
            claim(r)
        assert e.value.code == code
    s.check_in(token=token, now=ev.starts_at)
    with pytest.raises(s.ServiceError) as e:
        claim(reg)
    assert e.value.code == "feedback_required"
    s.submit_feedback(ev.pk, reg.student_id_display, reg.email, 5, 5, "ok")
    cert, _ = claim(reg)[0], None
    assert claim(reg)[0].pk == cert.pk  # idempotent, one per registration
    assert cert.public_id.startswith("CERT-") and len(cert.public_id.replace("-", "")) - 4 >= 26  # >= 128 bits of symbols
    assert cert.public_id != token and Certificate.objects.count() == 1


def test_policy_flags_relax_requirements_but_never_waitlist(mk_event, register):
    ev = mk_event(capacity=1, requires_checkin=False, requires_feedback=False)
    reg, token = register(ev, 1)
    wl, wl_token = register(ev, 2)
    assert s.claim_certificate(reg.event_id, reg.student_id_display, reg.email)[0]
    with pytest.raises(s.ServiceError) as e:
        s.claim_certificate(wl.event_id, wl.student_id_display, wl.email)
    assert e.value.code == "waitlisted"
    ev2 = mk_event(requires_checkin=True, requires_feedback=False)
    r2, t2 = register(ev2, 3)
    with pytest.raises(s.ServiceError):
        s.claim_certificate(r2.event_id, r2.student_id_display, r2.email)
    s.check_in(token=t2, now=ev2.starts_at)
    assert s.claim_certificate(r2.event_id, r2.student_id_display, r2.email)[0]


def test_verify_valid_unknown_revoked_cancelled_and_deleted(mk_event, register, make_staff, base):
    ev = mk_event()
    reg, token = attend(ev, register)
    s.submit_feedback(ev.pk, reg.student_id_display, reg.email, 5, 5, "good")
    cert, _ = s.claim_certificate(reg.event_id, reg.student_id_display, reg.email)
    v = s.verify_certificate(cert.public_id.lower())
    assert v == {"valid": True, "status": "valid", "holder": "Ayesha K.", "event": "Hack Night", "issued_on": v["issued_on"]}
    unknown = s.verify_certificate("CERT-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA")
    assert set(unknown) == set(v) and unknown["status"] == "unknown" and unknown["holder"] is None
    assert set(s.verify_certificate("garbage")) == set(v)
    staff = make_staff("Admin")
    s.set_certificate_revoked(cert.pk, True, staff, now=base)
    r = s.verify_certificate(cert.public_id)
    assert r["status"] == "revoked" and r["valid"] is False and r["holder"] is None and r["event"] is None
    with pytest.raises(s.ServiceError) as e:
        s.claim_certificate(reg.event_id, reg.student_id_display, reg.email)
    assert e.value.code == "certificate_revoked"
    s.set_certificate_revoked(cert.pk, False, staff, now=base)
    assert s.verify_certificate(cert.public_id)["valid"] is True
    s.cancel_registration(reg.pk, now=base)
    assert s.verify_certificate(cert.public_id)["status"] == "revoked"
    s.delete_event(ev.pk, staff, now=base)
    assert s.verify_certificate(cert.public_id)["status"] == "unknown" and Feedback.objects.count() == 0


def test_masked_names():
    assert s.mask_name("Ayesha Bibi Khan") == "Ayesha K." and s.mask_name("Madonna") == "M***"


def test_bulk_issue_only_eligible_and_audited(mk_event, register, make_staff, base):
    ev = mk_event(capacity=3)
    a, ta = attend(ev, register, 1)
    b, tb = attend(ev, register, 2)
    c, tc = register(ev, 3)
    s.submit_feedback(ev.pk, a.student_id_display, a.email, 5, 5, "ok")
    staff = make_staff("Organiser")
    assert s.bulk_issue(ev.pk, staff, now=base) == 1  # b has no feedback, c never checked in
    assert s.bulk_issue(ev.pk, staff, now=base) == 0
    with pytest.raises(s.ServiceError) as e:
        s.issue_certificate(Registration.objects.get(pk=b.pk), staff, now=base)
    assert e.value.code == "not_eligible"
    from events.models import AuditLog

    assert AuditLog.objects.filter(action="certificate.bulk_issue", actor=staff).count() == 2


# ------------------------------------------------------------------ recovery and outbox


def test_recovery_generic_answer_and_signed_link(mk_event, register, base):
    ev = mk_event()
    reg, token = register(ev, 1)
    OutboxMessage.objects.all().delete()
    hit = s.request_recovery(" cs-10001 ", "S1@College.edu", now=base)
    miss = s.request_recovery("CS-99999", "s1@college.edu", now=base)
    wrong_email = s.request_recovery("CS-10001", "other@college.edu", now=base)
    assert hit == miss == wrong_email
    msgs = OutboxMessage.objects.filter(kind="recovery")
    assert msgs.count() == 1
    url = msgs[0].payload["recovery_url"]
    assert "/ticket/recover/" in url and token not in str(msgs[0].payload)
    s.request_recovery("CS-10001", "s1@college.edu", now=base)  # deduped within the hour
    assert OutboxMessage.objects.filter(kind="recovery").count() == 1
    signed = url.rstrip("/").rsplit("/", 1)[1]
    got_reg, got_token = s.redeem_recovery(signed)
    assert got_reg.pk == reg.pk and got_token == token
    with pytest.raises(s.ServiceError) as e:
        s.redeem_recovery(signed + "x")
    assert e.value.code == "recovery_link_invalid"


def test_recovery_link_expires(mk_event, register, settings):
    ev = mk_event()
    reg, _ = register(ev, 1)
    settings.TICKET_RECOVERY_TTL_SECONDS = -1
    from django.core import signing

    link = signing.dumps({"r": reg.pk}, salt=s.RECOVERY_SALT)
    with pytest.raises(s.ServiceError):
        s.redeem_recovery(link)


def test_outbox_helpers_backoff(mk_event, register, base):
    ev = mk_event()
    register(ev, 1)
    msg = OutboxMessage.objects.get()
    s.mark_outbox_failed(msg, "smtp down", now=base)
    assert msg.status == "failed" and msg.attempts == 1 and msg.available_at > base
    assert s.claim_outbox_batch(now=base) == []
    assert len(s.claim_outbox_batch(now=base + timedelta(hours=1))) == 1
    s.mark_outbox_sent(msg)
    assert OutboxMessage.objects.get().status == "sent"


# ------------------------------------------------------------------ CSV


@pytest.mark.parametrize("raw", ["=1+1", "+1", "-1", "@SUM(A1)", "\tx", "\rx"])
def test_csv_safe_prefixes_formulas(raw):
    assert s.csv_safe(raw) == "'" + raw
    assert s.csv_safe("hello") == "hello" and s.csv_safe(None) == ""
