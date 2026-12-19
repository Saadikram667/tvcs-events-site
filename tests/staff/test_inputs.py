"""SEC-09, SEC-10, SEC-04, SEC-21, M14, M15: no HTTP 500 from hostile numbers or JSON; CSV obeys field permissions."""
import csv
import io
import json

import pytest
from django.contrib.auth.models import Permission, User
from django.test import Client

from staff.inputs import clamp_int, parse_int

pytestmark = pytest.mark.django_db


def test_parse_int():
    assert parse_int("12") == 12 and parse_int(7) == 7
    for bad in ("²", "①", "١٢", "-1", "1.5", "", "9" * 5000, " ", None, True, [1], "1e3", 2**40):
        assert parse_int(bad) is None, bad
    assert clamp_int("99999", 1, 1, 100) == 100 and clamp_int("x", 7, 1, 100) == 7


@pytest.mark.parametrize("qs", ["event=%C2%B2", "event=%E2%91%A0", "event=" + "9" * 5000, "offset=99999999999999999999999", "limit=%C2%B2", "offset=%C2%B2", "event=99999999999999999999"])
def test_public_media_list_never_500s(qs):
    r = Client().get(f"/api/v1/media/?{qs}")
    assert r.status_code == 200 and r.json() == {"items": []}


def test_deeply_nested_json_is_a_400_not_a_500(db):
    u = User.objects.create_user("m", password="x", is_staff=True)
    u.user_permissions.add(Permission.objects.get(codename="manage_media"))
    c = Client()
    c.force_login(u)
    r = c.post("/api/v1/media/sign/", "[" * 15000, content_type="application/json")
    assert r.status_code == 400


@pytest.mark.parametrize("path", ["/api/v1/registrations/", "/api/v1/feedback/", "/api/v1/certificates/claim/"])
def test_unicode_digit_event_ids_on_public_posts(path):
    for ev in ("²", "9" * 5000):
        r = Client().post(path, json.dumps({"event_id": ev, "student_id": "CS-1", "ticket_token": "x"}), content_type="application/json")
        assert r.status_code < 500


def _csv(c, ev):
    r = c.get(f"/api/v1/staff/events/{ev.pk}/registrations/export.csv")
    assert r.status_code == 200
    return list(csv.reader(io.StringIO(r.content.decode().lstrip("\ufeff"))))


def test_csv_export_respects_the_details_permission(staff_client, mk_event, register):
    ev = mk_event()
    register(ev, 1)
    full = staff_client("Organiser")
    rows = _csv(full, ev)
    assert "email" in rows[0] and "father_name" in rows[0] and rows[1][3] == "Imran Khan"
    # a role that may export but may not see details (built from the real permission model)
    lead = staff_client(None)
    u = User.objects.get(pk=lead.session["_auth_user_id"])
    u.user_permissions.add(*Permission.objects.filter(codename__in=["export_registrations", "view_event", "view_registration"]))
    rows = _csv(lead, ev)
    assert "email" not in rows[0] and "father_name" not in rows[0] and "accessibility_needs" not in rows[0]
    assert "s1@college.edu" not in json.dumps(rows) and "Imran" not in json.dumps(rows)
    assert rows[1][2] == "Ayesha Khan"


def test_recovery_and_ticket_throttles_are_per_student_and_ip(mk_event):
    """SEC-21: a stranger exhausting one student's budget from their own address does not lock that student out."""
    from events.views import allow

    for _i in range(5):
        allow("recover-student", "CS-1:1.1.1.1")
    assert not allow("recover-student", "CS-1:1.1.1.1")
    assert allow("recover-student", "CS-1:2.2.2.2")
