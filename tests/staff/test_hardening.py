"""SEC-07 (partial), SEC-11, SEC-13, SEC-15, M19: smaller fixes."""
import json
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth.models import Permission, User
from django.test import Client
from django.utils import timezone

from events import services
from events.models import AuditLog, Event
from society import media_rules, storage
from society.models import MediaAsset
from society.tests.conftest import FakeStorage

pytestmark = pytest.mark.django_db
SIGN = {"filename": "a.png", "content_type": "image/png", "size": 10}


@pytest.fixture
def media_client(monkeypatch, settings):
    settings.SUPABASE_URL = "https://abc.supabase.co"
    monkeypatch.setattr(storage, "get_client", lambda: FakeStorage())
    u = User.objects.create_user("m", password="x", is_staff=True)
    u.user_permissions.add(Permission.objects.get(codename="manage_media"))
    c = Client()
    c.force_login(u)
    return c, u


def post(c, data):
    return c.post("/api/v1/media/sign/", json.dumps(data), content_type="application/json")


def test_pending_uploads_are_capped_per_user_and_actions_are_audited(media_client):
    c, u = media_client
    for _i in range(20):
        assert post(c, SIGN).status_code == 201
    r = post(c, SIGN)
    assert r.status_code == 429 and r.json()["error"] == "too_many_pending"
    assert MediaAsset.objects.filter(uploaded_by=u).count() == 20
    assert AuditLog.objects.filter(action="media.sign", actor=u).count() == 20
    first = MediaAsset.objects.first()
    assert c.delete(f"/api/v1/media/{first.pk}/").status_code == 200
    assert AuditLog.objects.filter(action="media.delete").exists()


def test_bidi_overrides_are_stripped_from_captions():
    clean, errors = media_rules.validate_sign_payload({**SIGN, "caption": "a\u202eb\u2066c"})
    assert not errors and clean["caption"] == "abc"


def test_ticket_does_not_open_another_events_door():
    now = timezone.now()
    mk = lambda n: Event.objects.create(name=n, category="Talks", venue="Hall", capacity=10, registration_opens_at=now - timedelta(days=1),
                                        registration_closes_at=now + timedelta(minutes=5), starts_at=now + timedelta(minutes=10))
    a, b = mk("A"), mk("B")
    reg, token, _ = services.register(a.pk, {"full_name": "Ayesha Khan", "father_name": "Imran Khan", "email": "a@x.edu", "student_id": "CS-1000",
                                              "department": "[DEPARTMENT 1]", "semester": 3, "consent": True})
    staff = User.objects.create(username="door", is_staff=True, is_superuser=True)
    c = Client()
    c.force_login(staff)
    post_ci = lambda body: c.post("/api/v1/staff/check-in/", json.dumps(body), content_type="application/json")
    r = post_ci({"ticket_token": token, "event_id": b.pk})
    assert r.status_code == 409 and r.json()["error"]["code"] == "wrong_event"
    assert post_ci({"ticket_token": token, "event_id": a.pk}).status_code == 200


def test_storage_client_never_follows_redirects_with_the_service_key():
    session = mock.Mock()
    session.request.return_value = mock.Mock(status_code=200)
    storage.StorageClient("https://abc.supabase.co", "svc", session=session)._request("GET", "/bucket/x")
    assert session.request.call_args.kwargs["allow_redirects"] is False
    assert storage.TIMEOUT[1] <= 8


def test_settings_refuse_unsafe_production_values(monkeypatch):
    """SEC-13a, SEC-14, SEC-22: import settings in a clean interpreter with bad values."""
    import os
    import subprocess
    import sys

    base = {**os.environ, "DJANGO_DEBUG": "false", "DJANGO_SECRET_KEY": "k" * 60, "DATABASE_URL": "postgresql://u:p@localhost:5432/x"}
    for k in ("VERCEL_ENV", "SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY"):
        base.pop(k, None)
    cases = [({"SUPABASE_URL": "http://abc.supabase.co"}, "https://"), ({"SUPABASE_ANON_KEY": "same", "SUPABASE_SERVICE_ROLE_KEY": "same"}, "service-role"),
             ({"VERCEL_ENV": "production", "DJANGO_SECRET_KEY": "short"}, "at least 50")]
    for extra, needle in cases:
        r = subprocess.run([sys.executable, "-c", "import config.settings"], env={**base, **extra}, capture_output=True, text=True)
        assert r.returncode != 0 and needle in r.stderr, (extra, r.stderr[-300:])
    ok = subprocess.run([sys.executable, "-c", "import config.settings as s; print(s.VITE_DEV_SERVER == '', s.SECURE_HSTS_SECONDS)"],
                        env={**base, "VITE_DEV_SERVER": "http://evil:5173"}, capture_output=True, text=True)
    assert ok.returncode == 0 and ok.stdout.split() == ["True", "300"], ok.stderr[-300:]
