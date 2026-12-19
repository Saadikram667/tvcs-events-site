"""The staff check-in page gate and render, and the door rule that a ticket for another event never checks anyone in."""
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group, User
from django.utils import timezone

from events import services as svc
from events.models import Event

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _assets(settings):
    settings.VITE_DEV_SERVER = "http://localhost:5173"  # templates render without a production build
    settings.STAFF_REQUIRE_OTP = False


@pytest.fixture
def event():
    now = timezone.now()
    return Event.objects.create(
        name="Intro to Rust", category="Talks", venue="Hall A", starts_at=now + timedelta(minutes=10),
        registration_opens_at=now - timedelta(days=2), registration_closes_at=now - timedelta(days=1), capacity=10)


def user(role=None, **kw):
    u = User.objects.create_user(kw.pop("username", "u"), password="x", **kw)
    if role:
        u.groups.add(Group.objects.get(name=role))
    return u


def url(e):
    return f"/staff/checkin/{e.pk}/"


def test_anonymous_goes_to_login(client, event):
    r = client.get(url(event))
    assert r.status_code == 302 and r["Location"].startswith("/staff/login/?next=/staff/checkin/")


def test_non_staff_is_not_let_in(client, event):
    client.force_login(user(is_staff=False))
    assert client.get(url(event)).status_code == 302  # treated as not signed in as staff


def test_staff_without_second_factor_is_sent_to_verify(client, event, settings):
    settings.STAFF_REQUIRE_OTP = True
    client.force_login(user("Check-in volunteer", is_staff=True))
    r = client.get(url(event))
    assert r.status_code == 302 and r["Location"].startswith("/staff/2fa/verify/?next=")


def test_staff_without_checkin_permission_gets_403(client, event):
    client.force_login(user(is_staff=True, username="norole"))
    assert client.get(url(event)).status_code == 403


def test_volunteer_sees_the_page(client, event, settings):
    settings.SOCIETY_TIMEZONE = "Asia/Karachi"
    client.force_login(user("Check-in volunteer", is_staff=True))
    r = client.get(url(event))
    assert r.status_code == 200
    html = r.content.decode()
    assert "Intro to Rust" in html and f'data-event-id="{event.pk}"' in html
    assert 'id="ci-start"' in html and 'id="ci-sid"' in html and 'aria-live="polite"' in html
    assert "ts/checkin.ts" in html and "passcode" not in html.lower()
    assert r["Cache-Control"].startswith("max-age=0") and "no-store" in r["Cache-Control"]


def test_unknown_event_is_404(client, event):
    client.force_login(user("Check-in volunteer", is_staff=True))
    assert client.get("/staff/checkin/999999/").status_code == 404


def _register(event, student_id):
    data = {"full_name": "Ayesha Khan", "father_name": "Imran Khan", "email": "a@college.edu", "student_id": student_id,
            "department": svc.departments()[0], "semester": 3, "consent": True}
    now = timezone.now()
    Event.objects.filter(pk=event.pk).update(registration_closes_at=now + timedelta(minutes=5), registration_opens_at=now - timedelta(days=1))
    event.refresh_from_db()
    _reg, token, _ = svc.register(event.pk, data, None)
    return token


@pytest.mark.parametrize("bad", ["abc", None, "", -1, 10**12, "1; DROP"])
def test_checkin_fails_closed_without_a_usable_event_id(client, event, bad):
    # R3: a token for another event used to be accepted when event_id was missing or unparseable
    token = _register(event, "CS-101")
    client.force_login(user("Check-in volunteer", is_staff=True))
    body = {"ticket_token": token} if bad is None else {"ticket_token": token, "event_id": bad}
    r = client.post("/api/v1/staff/check-in/", body, content_type="application/json")
    assert r.status_code in (400, 404, 409), r.content
    from events.models import Registration
    assert Registration.objects.get(event=event, student_id_normalized="CS101").checked_in_at is None


def test_ticket_for_another_event_never_checks_in(client, event):
    other = Event.objects.create(
        name="Other", category="Talks", venue="B", starts_at=event.starts_at, registration_opens_at=event.registration_opens_at,
        registration_closes_at=event.starts_at, capacity=5)
    token = _register(event, "CS-100")
    client.force_login(user("Check-in volunteer", is_staff=True))
    wrong = client.post("/api/v1/staff/check-in/", {"ticket_token": token, "event_id": other.pk}, content_type="application/json")
    assert wrong.status_code == 409 and wrong.json()["error"]["code"] == "wrong_event"
    ok = client.post("/api/v1/staff/check-in/", {"ticket_token": token, "event_id": event.pk}, content_type="application/json")
    assert ok.status_code == 200 and ok.json()["already_checked_in"] is False
    again = client.post("/api/v1/staff/check-in/", {"ticket_token": token, "event_id": event.pk}, content_type="application/json")
    assert again.json()["already_checked_in"] is True
