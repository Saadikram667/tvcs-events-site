"""Email rendering and the outbox drain: success, failure with backoff, give-up, leases, concurrency (PostgreSQL)."""
import re
import threading
from datetime import timedelta

import pytest
from django.core import mail
from django.db import connection, connections
from django.utils import timezone

from events import mailer, services as s
from events.models import OutboxMessage, Registration

pytestmark = pytest.mark.django_db


def one(kind, **kw):
    return OutboxMessage.objects.filter(kind=kind, **kw).get()


# --------------------------------------------------------------------------- rendering


def test_registration_queues_a_ticket_email_once(register, mk_event):
    reg, _ = register(mk_event())
    assert OutboxMessage.objects.filter(kind="ticket", dedupe_key=f"ticket:{reg.public_id}").count() == 1


def test_send_soon_delivers_now_but_never_on_the_console_backend(register, mk_event, settings):
    register(mk_event())
    settings.EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
    mailer.send_soon()
    assert mail.outbox == [] and one("ticket").status == "queued"  # console prints, so the row must stay for a real sender
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    mailer.send_soon()
    assert len(mail.outbox) == 1 and one("ticket").status == "sent"


def test_send_soon_skips_an_old_backlog_and_sends_the_new_mail(register, mk_event):
    ev = mk_event()
    old, _ = register(ev)
    OutboxMessage.objects.filter(dedupe_key=f"ticket:{old.public_id}").update(created_at=timezone.now() - timedelta(hours=5))
    register(ev, i=2)
    mailer.send_soon()
    assert OutboxMessage.objects.filter(status="sent").count() == len(mail.outbox) == 1
    assert OutboxMessage.objects.get(dedupe_key=f"ticket:{old.public_id}").status == "queued"  # left for the daily cron


def test_ticket_email_has_text_html_inline_qr_and_the_token(register, mk_event):
    reg, token = register(mk_event(name="Hack Night"))
    assert mailer.drain()["sent"] == 1
    m = mail.outbox[0]
    assert m.to == ["s1@college.edu"] and m.subject == "Your ticket for Hack Night"
    assert token in m.body and "Hack Night" in m.body
    html = m.alternatives[0][0]
    assert token in html and "cid:ticket-qr" in html
    parts = [p for p in m.message().walk()]
    assert any(p.get("Content-ID") == "<ticket-qr>" and p.get_content_type() == "image/png" for p in parts)
    assert one("ticket").status == "sent"


def test_ticket_email_button_opens_the_ticket_and_outlives_the_one_hour_link(register, mk_event, client, settings):
    reg, token = register(mk_event())
    mailer.drain()
    html = mail.outbox[0].alternatives[0][0]
    link = re.search(r'href="([^"]*/ticket/recover/[^"]+/)"', html).group(1)
    settings.TICKET_RECOVERY_TTL_SECONDS = -1  # the one-hour link is long dead, the email's link is not
    r = client.get(link[len(settings.PUBLIC_SITE_URL):])
    assert r.status_code == 302 and r["Location"].startswith("/#recover=") and "invalid" not in r["Location"]
    got, tok = s.redeem_recovery(link.rstrip("/").rsplit("/", 1)[1])
    assert got.pk == reg.pk and tok == token


def test_html_is_escaped_and_subject_is_one_line(register, mk_event):
    evil = "<script>alert(1)</script> & \"co\""
    reg, token = register(mk_event(name=evil))
    Registration.objects.filter(pk=reg.pk).update(full_name="<b>Eve</b>")
    mailer.drain()
    m = mail.outbox[0]
    html = m.alternatives[0][0]
    assert "<script>" not in html and "&lt;script&gt;" in html and "<b>Eve</b>" not in html and "&lt;b&gt;Eve" in html
    assert "\n" not in m.subject and "\r" not in m.subject


def test_event_name_with_newline_cannot_inject_headers(register, mk_event):
    reg, _ = register(mk_event(name="Night\r\nBcc: attacker@example.com"))
    assert mailer.drain()["sent"] == 1
    assert mail.outbox[0].bcc == [] and "attacker" not in mail.outbox[0].message()["Subject"].replace(" ", "").split("Bcc:")[0]


def test_waitlisted_ticket_has_no_ticket_id_or_qr(mk_event, register):
    ev = mk_event(capacity=1)
    register(ev, 1)
    reg2, _ = register(ev, 2)
    mailer.drain()
    m = next(x for x in mail.outbox if x.to == ["s2@college.edu"])
    assert "waitlist" in m.subject and "TKT-" not in m.body and "cid:ticket-qr" not in m.alternatives[0][0]


def test_recovery_email_uses_a_fresh_link(register, mk_event):
    reg, token = register(mk_event())
    s.request_recovery(reg.student_id_display, reg.email)
    mailer.drain()
    m = next(x for x in mail.outbox if "link" in x.subject)
    link = re.search(r"https?://\S+/ticket/recover/\S+/", m.body).group(0)
    assert s.redeem_recovery(link.rstrip("/").rsplit("/", 1)[1])[1] == token
    assert token not in m.body  # the ticket itself is never in the recovery email


def test_promotion_email_after_staff_move_someone_up(mk_event, register):
    ev = mk_event(capacity=1)
    first, _ = register(ev, 1)
    second, _ = register(ev, 2)
    s.cancel_registration(first.pk)
    s.promote_registration(second.pk)
    mailer.drain()
    promo = [m for m in mail.outbox if m.subject.startswith("A seat opened up")]
    assert len(promo) == 1 and promo[0].to == ["s2@college.edu"] and "TKT-" in promo[0].body


def test_cancelled_registration_email_is_skipped_not_retried(register, mk_event):
    reg, _ = register(mk_event())
    s.cancel_registration(reg.pk)
    assert mailer.drain() == {"sent": 0, "failed": 0, "skipped": 1}
    row = one("ticket")
    assert row.status == "failed" and row.attempts == mailer.MAX_ATTEMPTS and row.last_error.startswith("Skip:")
    assert mailer.drain() == {"sent": 0, "failed": 0, "skipped": 0} and mail.outbox == []


# --------------------------------------------------------------------------- failure, backoff, leases


def test_failure_marks_failed_backs_off_and_retries_then_gives_up(register, mk_event, monkeypatch):
    register(mk_event())
    calls = []

    def boom(m, conn):
        calls.append(1)
        raise OSError("smtp down password=hunter2")

    monkeypatch.setattr(mailer, "_deliver", boom)
    assert mailer.drain()["failed"] == 1
    row = one("ticket")
    assert row.status == "failed" and row.attempts == 1 and "OSError" in row.last_error
    assert row.available_at > timezone.now() + timedelta(minutes=1)  # backoff
    assert mailer.drain() == {"sent": 0, "failed": 0, "skipped": 0}  # not due yet
    for expected in (2, 3, 4, 5):  # each retry once its backoff has passed
        OutboxMessage.objects.update(available_at=timezone.now() - timedelta(seconds=1))
        assert mailer.drain()["failed"] == 1
        assert one("ticket").attempts == expected
    OutboxMessage.objects.update(available_at=timezone.now() - timedelta(seconds=1))
    assert mailer.drain() == {"sent": 0, "failed": 0, "skipped": 0} and len(calls) == 5  # gave up
    assert one("ticket").status == "failed"


def test_retry_after_failure_succeeds(register, mk_event, monkeypatch):
    register(mk_event())
    real = mailer._deliver
    monkeypatch.setattr(mailer, "_deliver", lambda m, c: (_ for _ in ()).throw(OSError("down")))
    mailer.drain()
    monkeypatch.setattr(mailer, "_deliver", real)
    OutboxMessage.objects.update(available_at=timezone.now() - timedelta(seconds=1))
    assert mailer.drain()["sent"] == 1 and one("ticket").status == "sent" and len(mail.outbox) == 1


def test_sent_messages_are_never_sent_again(register, mk_event):
    register(mk_event())
    mailer.drain()
    mailer.drain()
    OutboxMessage.objects.update(available_at=timezone.now() - timedelta(days=1))
    mailer.drain()
    assert len(mail.outbox) == 1


def test_a_claimed_message_is_leased_until_the_lease_expires(register, mk_event):
    register(mk_event())
    ids = mailer.claim(10)
    assert len(ids) == 1 and mailer.claim(10) == []  # a second drain in the lease window gets nothing
    row = OutboxMessage.objects.get(pk=ids[0])
    assert row.attempts == 1 and row.available_at > timezone.now() + timedelta(seconds=mailer.LEASE_SECONDS - 5)
    OutboxMessage.objects.update(available_at=timezone.now() - timedelta(seconds=1))  # sender died: lease expires
    assert mailer.claim(10) == ids and OutboxMessage.objects.get(pk=ids[0]).attempts == 2


def test_crash_loop_ends_as_failed_not_stuck_queued(register, mk_event):
    register(mk_event())
    for _ in range(mailer.MAX_ATTEMPTS):
        mailer.claim(10)
        OutboxMessage.objects.update(available_at=timezone.now() - timedelta(seconds=1))
    assert mailer.claim(10) == []
    row = one("ticket")
    assert row.status == "failed" and "Gave up" in row.last_error


def test_batch_and_time_budget_are_respected(register, mk_event):
    ev = mk_event(capacity=50)
    for i in range(1, 8):
        register(ev, i)
    assert mailer.drain(limit=3)["sent"] == 3 and OutboxMessage.objects.filter(status="queued").count() == 4
    assert mailer.drain(budget_seconds=0)["sent"] == 0  # no time left: claims nothing (so nothing is left leased)
    assert OutboxMessage.objects.filter(status="queued", attempts=0).count() == 4


def test_logs_do_not_contain_addresses_or_tokens(register, mk_event, monkeypatch, caplog):
    reg, token = register(mk_event())
    monkeypatch.setattr(mailer, "_deliver", lambda m, c: (_ for _ in ()).throw(OSError("535 bad credentials for s1@college.edu")))
    with caplog.at_level("DEBUG"):
        mailer.drain()
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "college.edu" not in logged and token not in logged and "OSError" in logged


# --------------------------------------------------------------------------- concurrency (PostgreSQL only)


@pytest.mark.django_db(transaction=True)
def test_two_concurrent_drains_never_send_a_message_twice(mk_event, base, rd):
    if connection.vendor != "postgresql":
        pytest.skip("needs real PostgreSQL row locks (skip_locked)")
    ev = mk_event(capacity=100)
    for i in range(1, 41):
        s.register(ev.pk, rd(i), now=base)
    sent, errors, gate = [], [], threading.Barrier(2)
    real = mailer._deliver

    def record(m, conn):
        sent.append(m.to[0])
        return real(m, conn)

    mailer._deliver = record
    try:
        def work():
            try:
                gate.wait(timeout=30)
                mailer.drain(limit=40, chunk=3)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
            finally:
                connections.close_all()

        ts = [threading.Thread(target=work) for _ in range(2)]
        [t.start() for t in ts]
        [t.join(timeout=120) for t in ts]
    finally:
        mailer._deliver = real
    assert not errors, errors
    assert len(sent) == 40 and len(set(sent)) == 40  # every address exactly once
    assert OutboxMessage.objects.filter(status="sent", attempts=1).count() == 40
