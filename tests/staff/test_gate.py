"""SEC-01, M16, A4: ONE gate. A password-only session is refused everywhere when STAFF_REQUIRE_OTP is on."""
import json

import pytest
from django.contrib.auth.models import Permission, User
from django.test import Client

from society import storage
from society.models import MediaAsset
from society.tests.conftest import FakeStorage

from staff_helpers import PASSWORD, code_for

pytestmark = pytest.mark.django_db


@pytest.fixture
def fake(monkeypatch, settings):
    settings.SUPABASE_URL = "https://abc.supabase.co"
    f = FakeStorage()
    monkeypatch.setattr(storage, "get_client", lambda: f)
    return f


def media_routes(asset_id):
    return [("get", "/api/v1/media/staff/", None), ("post", "/api/v1/media/sign/", {"filename": "a.png", "content_type": "image/png", "size": 10}),
            ("post", "/api/v1/media/complete/", {"asset_id": asset_id}), ("delete", f"/api/v1/media/{asset_id}/", None)]


def call(c, verb, url, data):
    kw = {"data": json.dumps(data), "content_type": "application/json"} if data is not None else {}
    return getattr(c, verb)(url, **kw)


def test_media_requires_otp_on_every_route(otp_on, password_only, fake):
    c, u, dev = password_only
    u.user_permissions.add(Permission.objects.get(codename="manage_media"))
    a = MediaAsset.objects.create(storage_path="media/2026/x.png", kind="image", content_type="image/png", size_bytes=1, status="pending")
    for verb, url, data in media_routes(a.pk):
        r = call(c, verb, url, data)
        assert r.status_code == 403 and r.json()["error"] == "two_factor_required", (url, r.status_code)
        assert r["Cache-Control"] == "no-store"
    assert fake.signed == [] and MediaAsset.objects.count() == 1 and fake.deleted == []


def test_media_works_after_second_factor(otp_on, verified, fake):
    c, u, dev = verified
    u.user_permissions.add(Permission.objects.get(codename="manage_media"))
    assert c.get("/api/v1/media/staff/").status_code == 200
    assert call(c, "post", "/api/v1/media/sign/", {"filename": "a.png", "content_type": "image/png", "size": 10}).status_code == 201


def test_events_staff_api_requires_otp(otp_on, password_only):
    c, u, dev = password_only
    for url in ("/api/v1/staff/me/", "/api/v1/staff/events/", "/api/v1/staff/audit-log/"):
        r = c.get(url)
        assert r.status_code == 403 and r.json()["error"]["code"] == "two_factor_required"


def test_events_staff_api_after_second_factor(otp_on, verified):
    assert verified[0].get("/api/v1/staff/me/").status_code == 200


def test_otp_off_lets_password_session_in(settings, make_user):
    settings.STAFF_REQUIRE_OTP = False
    u, _ = make_user(enrolled=False)
    c = Client()
    c.force_login(u)
    assert c.get("/api/v1/staff/me/").status_code == 200


def test_django_admin_requires_otp(otp_on, make_user):
    u, dev = make_user(superuser=True)
    c = Client()
    c.post("/staff/login/", {"username": u.username, "password": PASSWORD})
    r = c.get("/django-admin/")
    assert r.status_code == 302 and "/django-admin/login/" in r["Location"]
    r = c.get("/django-admin/login/?next=/django-admin/")  # no password form of its own: hands over to /staff/login/
    assert r.status_code == 302 and r["Location"].startswith("/staff/login/")
    assert c.get("/django-admin/auth/user/").status_code == 302
    assert c.post("/staff/2fa/verify/", {"token": code_for(dev)}).status_code == 302
    assert c.get("/django-admin/").status_code == 200


def test_admin_no_longer_has_a_password_form(otp_on, make_user):
    u, _ = make_user(superuser=True)
    r = Client().post("/django-admin/login/", {"username": u.username, "password": PASSWORD})
    assert r.status_code == 302 and r["Location"].startswith("/staff/login/")  # nothing was authenticated
    assert "sessionid" not in r.cookies


def test_inactive_and_non_staff_are_refused(otp_on, make_user):
    u, dev = make_user(role=None)
    u.is_staff = False
    u.save()
    c = Client()
    c.force_login(u)
    assert c.get("/api/v1/staff/me/").status_code == 401
    assert c.get("/api/v1/media/staff/").status_code == 403
