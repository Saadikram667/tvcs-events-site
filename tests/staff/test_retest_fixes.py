"""Regression tests for the security re-test findings R1, R2 and R5 (docs/verification/security-retest.md).
R3 (check-in fails closed) is in tests/checkin/test_checkin_page.py."""
from datetime import timedelta

import pytest
from django.test import RequestFactory
from django.utils import timezone

from config.settings import env_bool
from staff import ratelimit

pytestmark = pytest.mark.django_db  # tests/staff/conftest.py clears the DatabaseCache around every test


@pytest.mark.parametrize("value, default, expected", [
    (None, True, True), ("", True, True), ("   ", True, True),   # unset or empty means "use the default"
    (None, False, False), ("", False, False),
    ("true", False, True), ("1", False, True), ("false", True, False), ("0", True, False),
])
def test_env_bool_empty_means_default(monkeypatch, value, default, expected):
    # R1: `STAFF_REQUIRE_OTP=` (empty, as in .env.example) used to turn 2FA enforcement off in production
    if value is None:
        monkeypatch.delenv("TVCS_T", raising=False)
    else:
        monkeypatch.setenv("TVCS_T", value)
    assert env_bool("TVCS_T", default) is expected


def _ip(addr, **meta):
    return ratelimit.client_ip(RequestFactory().get("/", REMOTE_ADDR=addr, **meta))


def test_ipv4_mapped_ipv6_is_the_same_client_as_ipv4():
    assert _ip("::ffff:1.2.3.4") == "1.2.3.4"


def test_audit_ip_stays_a_valid_ip_and_throttle_key_collapses_a_slash_64():
    a = RequestFactory().get("/", REMOTE_ADDR="2001:db8:abcd:12::1")
    b = RequestFactory().get("/", REMOTE_ADDR="2001:db8:abcd:12:ffff:ffff:ffff:ffff")
    c = RequestFactory().get("/", REMOTE_ADDR="2001:db8:abcd:13::1")
    assert ratelimit.client_ip(a) == "2001:db8:abcd:12::1"           # audit column is a GenericIPAddressField
    assert ratelimit.throttle_ip(a) == ratelimit.throttle_ip(b)       # R2: one user owns the whole /64
    assert ratelimit.throttle_ip(a) != ratelimit.throttle_ip(c)       # a different /64 is a different client
    assert ratelimit.throttle_ip(RequestFactory().get("/", REMOTE_ADDR="1.2.3.4")) == "1.2.3.4"


@pytest.mark.django_db
def test_login_is_limited_across_a_rotating_ipv6_network(client, otp_on):
    from django.contrib.auth.models import User
    User.objects.create_user("rot", password="x" * 20, is_staff=True)
    codes = [client.post("/staff/login/", {"username": "rot", "password": "wrong"}, REMOTE_ADDR=f"2001:db8:abcd:12::{i:x}").status_code
             for i in range(1, 31)]
    assert 429 in codes  # R2: 60 attempts from one /64 were never limited before


@pytest.mark.django_db
def test_public_media_list_hides_media_of_unpublished_events(client):
    # R5: the existence of an unpublished event and its photos must not be public
    from events.models import Event
    from society.models import MediaAsset
    now = timezone.now()
    kw = dict(category="Talks", venue="[VENUE]", starts_at=now + timedelta(days=5), registration_opens_at=now,
              registration_closes_at=now + timedelta(days=4), capacity=10)
    pub, draft = Event.objects.create(name="Pub", published=True, **kw), Event.objects.create(name="Draft", published=False, **kw)
    mk = lambda path, event=None: MediaAsset.objects.create(  # noqa: E731
        kind="image", category="prep", storage_path=path, original_name="a.jpg", content_type="image/jpeg", size_bytes=10,
        status="ready", event=event)
    mk("media/2026/free.jpg"), mk("events/1/pub.jpg", pub), mk("events/2/draft.jpg", draft)
    urls = [i["url"].rsplit("/", 1)[-1] for i in client.get("/api/v1/media/").json()["items"]]
    assert sorted(urls) == ["free.jpg", "pub.jpg"]
    assert client.get(f"/api/v1/media/?event={draft.pk}").json()["items"] == []
