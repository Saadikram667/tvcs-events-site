import pytest
from django.contrib.auth.models import Group, User
from django.test import Client
from staff_helpers import PASSWORD, code_for
from django_otp.plugins.otp_totp.models import TOTPDevice

@pytest.fixture(autouse=True)
def _clean_cache():
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def _email_code_off(settings):
    settings.STAFF_EMAIL_2FA_TO = ""  # a developer's local .env must not switch the emailed-code flow on under the authenticator tests
    settings.STAFF_EMAIL_2FA_ACCOUNTS = []


@pytest.fixture
def otp_on(settings):
    settings.STAFF_REQUIRE_OTP = True


@pytest.fixture
def make_user(db):
    def make(role="Admin", enrolled=True, superuser=False, name=None):
        u = User.objects.create_user(name or f"staff{User.objects.count()}", password=PASSWORD, is_staff=True, is_superuser=superuser)
        if role:
            u.groups.add(Group.objects.get(name=role))
        dev = TOTPDevice.objects.create(user=u, name="t", confirmed=True) if enrolled else None
        return u, dev

    return make


@pytest.fixture
def password_only(make_user):
    """A client holding a password-only session (second factor NOT done)."""
    u, dev = make_user()
    c = Client()
    assert c.post("/staff/login/", {"username": u.username, "password": PASSWORD}).status_code == 302
    return c, u, dev


@pytest.fixture
def verified(password_only):
    c, u, dev = password_only
    r = c.post("/staff/2fa/verify/", {"token": code_for(dev)})
    assert r.status_code == 302
    return c, u, dev


@pytest.fixture(autouse=True)
def _no_totp_throttle(settings):
    settings.OTP_TOTP_THROTTLE_FACTOR = 0  # django-otp delays a code right after a failure; tests try wrong then right


@pytest.fixture
def staff_client(db):
    def make(role=None):
        u = User.objects.create(username=f"u{User.objects.count()}", is_staff=True)
        if role:
            u.groups.add(Group.objects.get(name=role))
        c = Client()
        c.force_login(u)
        return c

    return make


@pytest.fixture
def mk_event(db):
    from datetime import timedelta

    from django.utils import timezone

    from events.models import Event

    def make():
        now = timezone.now()
        return Event.objects.create(name="Hack Night", category="Workshops", venue="Lab 1", capacity=60, registration_opens_at=now - timedelta(days=1),
                                    registration_closes_at=now + timedelta(days=7), starts_at=now + timedelta(days=8))

    return make


@pytest.fixture
def register(db):
    from events import services

    def go(event, i=1):
        d = {"full_name": "Ayesha Khan", "father_name": "Imran Khan", "email": f"s{i}@college.edu", "student_id": f"CS-{10000 + i}",
             "department": "[DEPARTMENT 1]", "semester": 3, "consent": True}
        return services.register(event.pk, d)

    return go
