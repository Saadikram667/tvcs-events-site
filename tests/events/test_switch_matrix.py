"""All eight combinations of the three per-event switches (registration, feedback, certificates), one full journey each:
public listing, online registration, staff manual attendance, feedback, certificate link request and redeem."""
import json
from itertools import product

import pytest
from django.test import Client

from events import services as s
from events.models import Event, OutboxMessage, Registration

pytestmark = pytest.mark.django_db
JSON = "application/json"
COMBOS = list(product((True, False), repeat=3))


def post(c, path, data):
    return c.post(path, json.dumps(data), content_type=JSON)


def body(r):
    return json.loads(r.content)


def code(r):
    return body(r)["error"]["code"]


@pytest.mark.parametrize("reg_on,fb_on,cert_on", COMBOS, ids=lambda v: "on" if v is True else "off" if v is False else str(v))
def test_every_switch_combination_end_to_end(mk_event, rd, staff_client, reg_on, fb_on, cert_on):
    ev = mk_event(registration_enabled=reg_on, feedback_enabled=fb_on, certificates_enabled=cert_on)
    visitor, staff = Client(), staff_client("Organiser")

    # 1. The event is always listed, with its flags, and "off" is its state only when registration is off.
    listed = {e["id"]: e for e in body(visitor.get("/api/v1/events/?when=all"))["events"]}[ev.pk]
    assert (listed["registration_enabled"], listed["feedback_enabled"], listed["certificates_enabled"]) == (reg_on, fb_on, cert_on)
    assert (listed["state"] == "off") is (not reg_on)

    # 2. Online registration works only when it is on; otherwise a clear code and no row.
    r = post(visitor, "/api/v1/registrations/", {**rd(1), "event_id": ev.pk})
    assert r.status_code == (201 if reg_on else 409)
    if not reg_on:
        assert code(r) == "registration_off" and not Registration.objects.filter(event=ev).exists()

    # 3. Staff can always record attendance by hand (student id, name and the email needed for feedback/certificates).
    walk = {"student_id": "WALK1", "full_name": "Walk In", "email": "walk@example.test"}
    a = post(staff, f"/api/v1/staff/events/{ev.pk}/attendance/", walk)
    assert a.status_code == 201 and body(a)["registration"]["checked_in_at"]
    reg = Registration.objects.get(event=ev, student_id_normalized="WALK1")

    # 4. Certificate before any feedback: only a student who still owes feedback is held back. Nothing is ever emailed.
    claim = {"event_id": ev.pk, "student_id": "WALK1", "email": "walk@example.test"}
    first = post(visitor, "/api/v1/certificates/claim/", claim)
    if not cert_on:
        assert first.status_code == 409 and code(first) == "certificates_off"
    elif fb_on:
        assert first.status_code == 409 and code(first) == "feedback_required"  # feedback is asked for, so not eligible yet
    else:
        assert first.status_code == 200  # feedback is off: its requirement is skipped
    assert not OutboxMessage.objects.filter(kind="certificate_link").exists()

    # 5. Feedback is accepted only when it is on (and needs the registered email).
    fb = post(visitor, "/api/v1/feedback/", {"event_id": ev.pk, "student_id": "WALK1", "email": "walk@example.test",
                                              "rating": 5, "usefulness": 4, "comment": "Keep the hands-on part."})
    assert fb.status_code == (201 if fb_on else 409)
    if not fb_on:
        assert code(fb) == "feedback_off"

    # 6. Now the certificate is returned exactly when certificates are on, and it is verifiable.
    again = post(visitor, "/api/v1/certificates/claim/", claim)
    if not cert_on:
        assert again.status_code == 409
        return
    assert again.status_code == 200
    card = body(again)["certificate"]
    assert body(visitor.get(f"/api/v1/verify/{card['public_id']}/"))["valid"]


def test_all_off_event_still_appears_in_the_public_list(mk_event):
    ev = mk_event(registration_enabled=False, feedback_enabled=False, certificates_enabled=False)
    ids = [e["id"] for e in body(Client().get("/api/v1/events/?when=all"))["events"]]
    assert ev.pk in ids and Event.objects.get(pk=ev.pk).published
