"""/cron/ auth, reminders (once), retention (right rows, certificates stay verifiable), daily."""
from datetime import timedelta

import pytest
from django.core import mail
from django.test import Client

from events import cron, services as s
from events.models import AuditLog, Certificate, Feedback, OutboxMessage, Registration

pytestmark = pytest.mark.django_db
JOBS = ["outbox", "reminders", "retention", "daily"]


@pytest.fixture(autouse=True)
def _secret(settings):
    settings.CRON_SECRET = "s3cret-value"


def call(job, auth="Bearer s3cret-value", method="get"):
    kw = {"HTTP_AUTHORIZATION": auth} if auth is not None else {}
    return getattr(Client(), method)(f"/cron/{job}/", **kw)


@pytest.mark.parametrize("job", JOBS)
def test_cron_auth(job, settings):
    assert call(job, None).status_code == 401
    assert call(job, "Bearer wrong").status_code == 401
    assert call(job, "s3cret-value").status_code == 401  # scheme required
    assert call(job, "Bearer s3cret-value ").status_code == 401
    assert call(job, "Bearer \u00e9\u00e9").status_code == 401  # non-ASCII must not raise
    ok = call(job)
    assert ok.status_code == 200 and ok.json()["ok"] is True and "no-store" in ok["Cache-Control"]
    assert call(job, method="post").status_code == 200  # Vercel sends GET; POST allowed
    assert call(job, method="put").status_code == 405
    settings.CRON_SECRET = ""
    assert call(job, "Bearer ").status_code == 503 and call(job, None).status_code == 503 and call(job, "Bearer s3cret-value").status_code == 503


# --------------------------------------------------------------------------- reminders


def test_reminders_for_events_in_the_next_24h_only_and_only_once(mk_event, base, rd):
    soon = mk_event(name="Soon", registration_opens_at=base - timedelta(days=2), registration_closes_at=base + timedelta(hours=1), starts_at=base + timedelta(hours=20))
    later = mk_event(name="Later", registration_closes_at=base + timedelta(hours=2), starts_at=base + timedelta(hours=30))
    past = mk_event(name="Past", registration_opens_at=base - timedelta(days=9), registration_closes_at=base - timedelta(days=4), starts_at=base - timedelta(days=3))
    for ev in (soon, later, past):
        s.register(ev.pk, rd(1), now=base - timedelta(days=1) if ev is not past else base - timedelta(days=5))
    s.register(soon.pk, rd(2), now=base)
    wait = mk_event(capacity=1, name="Full", registration_closes_at=base + timedelta(hours=1), starts_at=base + timedelta(hours=10))
    s.register(wait.pk, rd(3), now=base)
    s.register(wait.pk, rd(4), now=base)  # waitlisted: no reminder
    r = call("reminders").json()
    assert r["queued"] == 3 and OutboxMessage.objects.filter(kind="reminder").count() == 3
    assert call("reminders").json() == {"ok": True, "queued": 0, "already_queued": 3}
    call("outbox")
    texts = [m for m in mail.outbox if m.subject.startswith("Reminder")]
    assert len(texts) == 3 and all("TKT-" in m.body for m in texts)


# --------------------------------------------------------------------------- retention


@pytest.fixture
def old_world(mk_event, base, rd):
    old = mk_event(name="Old", registration_opens_at=base - timedelta(days=500), registration_closes_at=base - timedelta(days=450), starts_at=base - timedelta(days=400))
    recent = mk_event(name="Recent", registration_opens_at=base - timedelta(days=60), registration_closes_at=base - timedelta(days=40), starts_at=base - timedelta(days=30))
    future = mk_event(name="Future")
    out = {}
    for label, ev in (("old", old), ("recent", recent), ("future", future)):
        reg, token, _ = s.register(ev.pk, rd(1, accessibility_needs="wheelchair", photo_consent=True), now=max(base - timedelta(days=0), ev.registration_opens_at + timedelta(hours=1)) if label == "future" else ev.registration_opens_at + timedelta(hours=1))
        out[label] = (reg, token)
    return out


def test_retention_anonymises_old_events_and_keeps_the_rest(old_world, settings):
    settings.RETENTION_DAYS, settings.ACCESSIBILITY_RETENTION_DAYS = 365, 90
    r = call("retention").json()
    assert r["anonymised"] == 1 and r["accessibility_cleared"] == 1  # old event only; recent is inside 90 days? 30 < 90 -> kept
    old, recent, future = (Registration.objects.get(pk=old_world[k][0].pk) for k in ("old", "recent", "future"))
    assert (old.email, old.father_name, old.accessibility_needs, old.full_name, old.photo_consent) == ("", "", "", "Removed", False)
    assert old.student_id_normalized.startswith("ANON-") and old.ticket_token_hash.startswith("anon-")
    assert old.status == "confirmed" and old.join_order == 1  # the row (and the counts) stay
    for kept in (recent, future):
        assert kept.email and kept.full_name == "Ayesha Khan" and kept.accessibility_needs == "wheelchair"
    # the old ticket no longer works for feedback or claim
    with pytest.raises(s.ServiceError):
        s.submit_feedback(old.event_id, "CS-10001", "s1@college.edu", 5, 5, "ok")
    a = AuditLog.objects.get(action="retention.run")
    assert a.actor is None and a.detail["anonymised"] == 1
    assert call("retention").json()["anonymised"] == 0  # second run changes nothing


def test_accessibility_needs_expire_sooner_than_the_rest(old_world, settings, base):
    settings.RETENTION_DAYS, settings.ACCESSIBILITY_RETENTION_DAYS = 365, 20
    call("retention")
    recent = Registration.objects.get(pk=old_world["recent"][0].pk)  # event 30 days ago
    assert recent.accessibility_needs == "" and recent.email and recent.full_name == "Ayesha Khan"
    assert Registration.objects.get(pk=old_world["future"][0].pk).accessibility_needs == "wheelchair"


def test_zero_disables_both_rules(old_world, settings):
    settings.RETENTION_DAYS = settings.ACCESSIBILITY_RETENTION_DAYS = 0
    assert call("retention").json() == {"ok": True, "accessibility_cleared": 0, "anonymised": 0, "outbox_deleted": 0, "ideas_anonymised": 0}
    assert Registration.objects.filter(email="").count() == 0


def test_certificate_stays_verifiable_after_retention(old_world, settings, base):
    settings.RETENTION_DAYS = 365
    reg = old_world["old"][0]
    Registration.objects.filter(pk=reg.pk).update(checked_in_at=base - timedelta(days=400))
    reg.refresh_from_db()
    reg.event.requires_feedback = False
    reg.event.save()
    cert, _ = s.issue_certificate(reg, now=base - timedelta(days=399))
    before = s.verify_certificate(cert.public_id)
    assert before["valid"]
    call("retention")
    reg.refresh_from_db()
    assert reg.email == "" and reg.full_name == "Ayesha Khan"  # name kept for the certificate holder only
    assert s.verify_certificate(cert.public_id) == before
    assert Client().get(f"/certificates/{cert.public_id}.pdf").status_code == 403  # PDF still needs a signature
    from events import pdf

    assert Client().get(f"/certificates/{cert.public_id}.pdf", {"s": pdf.sign_pdf(cert.public_id)}).status_code == 200


def test_retention_drops_old_outbox_rows_with_addresses(old_world, settings):
    from django.utils import timezone

    settings.RETENTION_DAYS = 365
    old_key = f"ticket:{old_world['old'][0].public_id}"
    OutboxMessage.objects.filter(dedupe_key=old_key).update(created_at=timezone.now() - timedelta(days=400))
    call("retention")
    assert not OutboxMessage.objects.filter(dedupe_key=old_key).exists()
    assert OutboxMessage.objects.count() == 2  # the recent and future registrations' emails stay


# --------------------------------------------------------------------------- daily


def test_daily_runs_all_three_and_survives_a_failing_step(mk_event, base, rd, monkeypatch):
    ev = mk_event(registration_closes_at=base + timedelta(hours=1), starts_at=base + timedelta(hours=5))
    s.register(ev.pk, rd(1), now=base)
    d = call("daily").json()
    assert d["reminders"]["queued"] == 1 and d["outbox"]["sent"] == 2 and "anonymised" in d["retention"]  # ticket + reminder
    monkeypatch.setattr(cron, "run_retention", lambda now=None: (_ for _ in ()).throw(RuntimeError("x")))
    d = call("daily").json()
    assert d["retention"] == {"error": "RuntimeError"} and "sent" in d["outbox"]
