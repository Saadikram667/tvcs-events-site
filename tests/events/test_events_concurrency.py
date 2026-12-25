"""Seat allocation under real concurrency. Needs PostgreSQL row locks (skipped on SQLite)."""
import json
import threading
from collections import Counter

import pytest
from django.db import connection, connections
from django.test import Client

from events import services as s
from events.models import OutboxMessage, Registration

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def _need_postgres():
    if connection.vendor != "postgresql":
        pytest.skip("concurrency tests need real PostgreSQL row locks; no PostgreSQL source (DATABASE_URL, Docker, pgserver) was available")


def max_workers(want):
    with connection.cursor() as cur:
        cur.execute("SHOW max_connections")
        limit = int(cur.fetchone()[0])
    return max(2, min(want, limit - 25))  # leave room for the admin, test and server connections


def run_parallel(jobs, workers):
    """Run every job on its own thread-local DB connection; all workers are released by one barrier."""
    barrier, results, errors = threading.Barrier(workers), [None] * len(jobs), []
    chunks = [list(range(i, len(jobs), workers)) for i in range(workers)]

    def work(idx):
        try:
            barrier.wait(timeout=120)
            for i in idx:
                results[i] = jobs[i]()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=work, args=(c,)) for c in chunks]
    [t.start() for t in threads]
    [t.join(timeout=300) for t in threads]
    assert not errors, errors
    return results


def post_register(event_id, i, key=None, student=None):
    def job():
        data = {"event_id": event_id, "full_name": "Ayesha Khan", "father_name": "Imran Khan", "email": f"s{i}@college.edu",
                "student_id": student or f"CS-{10000 + i}", "department": "[DEPARTMENT 1]", "semester": 3, "consent": True}
        r = Client().post("/api/v1/registrations/", json.dumps(data), content_type="application/json",
                          **({"headers": {"Idempotency-Key": key}} if key else {}))
        return r.status_code, json.loads(r.content)

    return job


def test_100_students_60_seats(mk_event):
    ev = mk_event(capacity=60, waitlist_capacity=30)
    workers = max_workers(100)
    out = run_parallel([post_register(ev.pk, i) for i in range(1, 101)], workers)
    assert Counter(code for code, _ in out) == {201: 90, 409: 10}
    assert {b["error"]["code"] for code, b in out if code == 409} == {"event_full"}
    regs = list(Registration.objects.filter(event=ev).order_by("join_order"))
    assert Counter(r.status for r in regs) == {"confirmed": 60, "waitlisted": 30}
    assert [r.join_order for r in regs] == list(range(1, 91))  # unique and gap-free
    assert len({r.student_id_normalized for r in regs}) == 90 and len({r.ticket_token_hash for r in regs}) == 90
    assert all(r.status == "confirmed" for r in regs[:60]) and all(r.status == "waitlisted" for r in regs[60:])  # joining order wins
    assert Counter(b["registration"]["status"] for code, b in out if code == 201) == {"confirmed": 60, "waitlisted": 30}
    print(f"\n100 requests on {workers} concurrent connections")


def test_same_student_double_submit_gives_one_row(mk_event):
    ev = mk_event(capacity=5)
    jobs = [post_register(ev.pk, 1, student=sid) for sid in ["CS-777", "cs-777", " CS -777 ", "cs‐777"] * 3]
    out = run_parallel(jobs, max_workers(12))
    codes = Counter(code for code, _ in out)
    assert codes == {201: 1, 409: 11}, codes
    assert Registration.objects.filter(event=ev).count() == 1
    assert {b["error"]["code"] for code, b in out if code == 409} == {"duplicate_registration"}


def test_same_idempotency_key_concurrently_returns_one_result(mk_event):
    ev = mk_event(capacity=5)
    out = run_parallel([post_register(ev.pk, 1, key="same-key-123456") for _ in range(10)], max_workers(10))
    assert Counter(code for code, _ in out) == {201: 1, 200: 9}
    assert len({b["registration"]["ticket_token"] for _, b in out}) == 1
    assert Registration.objects.filter(event=ev).count() == 1 and OutboxMessage.objects.filter(kind="ticket").count() == 1


def test_concurrent_promotions_fill_exactly_the_free_seats(mk_event, base):
    ev = mk_event(capacity=20, waitlist_capacity=20)
    for i in range(1, 41):
        s.register(ev.pk, {"full_name": "Ayesha Khan", "father_name": "Imran Khan", "email": f"s{i}@college.edu", "student_id": f"CS-{10000 + i}",
                           "department": "[DEPARTMENT 1]", "semester": 3, "consent": True}, now=base)
    first_ten = list(Registration.objects.filter(event=ev, status="confirmed").order_by("join_order").values_list("pk", flat=True)[:10])
    run_parallel([(lambda pk=pk: s.cancel_registration(pk, now=base)) for pk in first_ten] * 2, max_workers(20))  # every cancel twice

    def promote(pk):
        try:
            s.promote_registration(pk, now=base)
        except s.ServiceError as e:
            return e.code

    waiting = list(Registration.objects.filter(event=ev, status="waitlisted").values_list("pk", flat=True))
    assert len(waiting) == 20
    out = run_parallel([(lambda pk=pk: promote(pk)) for pk in waiting], max_workers(20))  # 20 clicks for 10 seats
    assert Counter(out) == {None: 10, "no_free_seat": 10}
    regs = Registration.objects.filter(event=ev)
    assert Counter(r.status for r in regs) == {"confirmed": 20, "waitlisted": 10, "cancelled": 10}
    assert OutboxMessage.objects.filter(kind="waitlist_promotion").count() == 10  # one email per promoted student, no repeats
