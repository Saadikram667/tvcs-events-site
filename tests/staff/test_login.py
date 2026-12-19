import re

import pytest
from django.contrib.auth.models import User
from django.core.cache import cache, caches
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice

from staff import ratelimit
from staff.views import GENERIC

from staff_helpers import PASSWORD, code_for

pytestmark = pytest.mark.django_db


def login(c, u, password=PASSWORD, ip="10.0.0.1", **extra):
    return c.post("/staff/login/", {"username": getattr(u, "username", u), "password": password, **extra}, REMOTE_ADDR=ip)


def test_login_then_totp(otp_on, make_user):
    u, dev = make_user()
    c = Client()
    r = login(c, u)
    assert r.status_code == 302 and r["Location"].startswith("/staff/2fa/verify/")
    assert c.get("/staff/").status_code == 302  # password alone is not a staff session
    bad = c.post("/staff/2fa/verify/", {"token": "000000"})
    assert bad.status_code == 200 and "That code is not valid." in bad.content.decode()
    assert c.post("/staff/2fa/verify/", {"token": code_for(dev)}).status_code == 302
    page = c.get("/staff/")
    assert page.status_code == 200 and u.username in page.content.decode() and page["Cache-Control"].startswith("max-age=0")
    assert "no-store" in page["Cache-Control"]


def test_same_generic_text_for_every_failure(otp_on, make_user):
    u, _ = make_user()
    plain = User.objects.create_user("student", password=PASSWORD)  # right password, not staff
    texts = set()
    for name, pw in ((u.username, "nope"), ("ghost", PASSWORD), (plain.username, PASSWORD)):
        r = login(Client(), name, pw)
        assert r.status_code == 200
        texts.add(re.search(r'class="err"[^>]*>([^<]+)<', r.content.decode()).group(1).strip())
    assert texts == {GENERIC}


def test_lockout_per_user_and_ip_hides_correct_password(otp_on, make_user):
    u, _ = make_user()
    for _i in range(5):
        assert login(Client(), u, "wrong").status_code == 200
    r = login(Client(), u, PASSWORD)  # correct password, but locked: same text, no session, no oracle
    assert r.status_code == 429 and GENERIC in r.content.decode() and "sessionid" not in r.cookies
    assert login(Client(), u, PASSWORD, ip="10.0.0.2").status_code == 302  # another address is not locked by the pair rule


def test_lockout_per_ip_across_usernames(otp_on, make_user):
    for i in range(20):
        assert login(Client(), f"nobody{i}", "x", ip="10.9.9.9").status_code == 200
    u, _ = make_user()
    assert login(Client(), u, PASSWORD, ip="10.9.9.9").status_code == 429


def test_success_clears_the_pair_counter(otp_on, make_user):
    u, _ = make_user()
    for _i in range(4):
        login(Client(), u, "wrong")
    assert login(Client(), u).status_code == 302
    for _i in range(4):
        assert login(Client(), u, "wrong").status_code == 200  # fresh budget, not 429


def test_lock_cools_down_exponentially(db):
    key = ("x", 1, 1, 60)
    assert ratelimit.take_slot("t", "k", 1, 60) and not ratelimit.take_slot("t", "k", 1, 60)  # first lock: 15 min
    base = ratelimit._k("slot", "t", "k")
    assert cache.get(base + ":strikes") == 1
    cache.delete_many([base + ":lock", base + ":0"])  # pretend the lock expired
    assert ratelimit.take_slot("t", "k", 1, 60) and not ratelimit.take_slot("t", "k", 1, 60)
    assert cache.get(base + ":strikes") == 2  # next lock lasts twice as long


def test_cache_is_the_shared_database_cache(settings):
    assert settings.CACHES["default"]["BACKEND"].endswith("db.DatabaseCache")
    ratelimit.take_slot("shared", "ip", 3, 600)
    other_instance = caches.create_connection("default")  # what another serverless instance would hold
    assert other_instance.get(ratelimit._k("slot", "shared", "ip") + ":0") == 1
    with connection.cursor() as cur:
        cur.execute("SELECT count(*) FROM django_cache")
        assert cur.fetchone()[0] >= 1


def test_events_limiter_counts_across_instances_and_keeps_its_window():
    from events.views import allow

    for _i in range(5):
        assert allow("recover-student", "S1")
    assert not allow("recover-student", "S1")  # 5 per hour
    n, expires = caches.create_connection("default").get(ratelimit._k("allow", "recover-student", "S1"))
    import time

    assert n == 6 and expires - time.time() > 3000  # DatabaseCache.incr alone would have cut the window to 300 s


@pytest.mark.parametrize("evil", ["https://evil.example/x", "//evil.example", "/\\evil.example", "javascript:alert(1)", "http://testserver.evil/", "///evil.example"])
def test_next_is_never_an_open_redirect(evil, otp_on, make_user):
    u, _ = make_user()
    r = login(Client(), u, next=evil)
    assert r.status_code == 302 and "evil" not in r["Location"] and "javascript" not in r["Location"]
    assert "next=%2Fstaff%2F" in r["Location"]


def test_same_site_next_is_kept(otp_on, make_user):
    u, dev = make_user()
    c = Client()
    r = login(c, u, next="/django-admin/")
    assert "next=%2Fdjango-admin%2F" in r["Location"]
    assert c.post("/staff/2fa/verify/", {"token": code_for(dev), "next": "/django-admin/"})["Location"] == "/django-admin/"
    assert c.get("/staff/login/?next=https://evil.example/")["Location"] == "/staff/"  # signed in already: safe default


def test_enrolment_flow_and_backup_codes(otp_on, make_user):
    u, _ = make_user(enrolled=False)
    c = Client()
    r = login(c, u)
    assert r["Location"].startswith("/staff/2fa/setup/")
    page = c.get("/staff/2fa/setup/").content.decode()
    assert "data:image/png;base64," in page and "Cannot scan?" in page
    dev = TOTPDevice.objects.get(user=u)
    assert not dev.confirmed
    secret = re.search(r'class="staff-secret">([^<]+)<', page).group(1).replace(" ", "")
    import base64

    assert base64.b32decode(secret) == bytes(dev.bin_key)  # the manual key is the real secret
    assert "not valid" in c.post("/staff/2fa/setup/", {"token": "123456"}).content.decode()
    assert not TOTPDevice.objects.get(pk=dev.pk).confirmed
    done = c.post("/staff/2fa/setup/", {"token": code_for(dev)})
    codes = re.findall(r'<li>([a-z2-7]{8})</li>', done.content.decode())
    assert done.status_code == 200 and len(codes) == 10 and TOTPDevice.objects.get(pk=dev.pk).confirmed
    assert c.get("/staff/").status_code == 200  # enrolling also verifies this session
    # a backup code signs in once
    c2 = Client()
    login(c2, u)
    assert c2.post("/staff/2fa/verify/", {"token": codes[0]}).status_code == 302
    assert c2.get("/staff/").status_code == 200
    c3 = Client()
    login(c3, u)
    assert "not valid" in c3.post("/staff/2fa/verify/", {"token": codes[0]}).content.decode()


def test_password_alone_cannot_add_an_authenticator_to_an_enrolled_account(otp_on, password_only):
    c, u, dev = password_only
    before = TOTPDevice.objects.filter(user=u).count()
    r = c.get("/staff/2fa/setup/")
    assert r.status_code == 302 and r["Location"].startswith("/staff/2fa/verify/")
    assert c.post("/staff/2fa/setup/", {"token": "123456"}).status_code == 302
    assert c.post("/staff/2fa/backup-codes/").status_code == 302
    assert TOTPDevice.objects.filter(user=u).count() == before and not StaticDevice.objects.filter(user=u).exists()


def test_otp_step_is_throttled(otp_on, password_only):
    c, u, dev = password_only
    for _i in range(6):
        c.post("/staff/2fa/verify/", {"token": "000000"})
    r = c.post("/staff/2fa/verify/", {"token": code_for(dev)})  # right code, but locked
    assert r.status_code == 429


def test_logout_is_post_only_and_ends_the_session(otp_on, verified):
    c, u, _ = verified
    assert c.get("/staff/logout/").status_code == 405
    assert c.post("/staff/logout/").status_code == 302
    assert c.get("/api/v1/staff/me/").status_code == 401


def test_staff_pages_are_not_cacheable(otp_on, make_user):
    u, _ = make_user()
    c = Client()
    assert "no-store" in c.get("/staff/login/")["Cache-Control"]
    login(c, u)
    assert "no-store" in c.get("/staff/2fa/verify/")["Cache-Control"]


def test_create_staff_user_command(capsys, db):
    call_command("create_staff_user", "newadmin", "--role", "admin", "--superuser", "--generate-password")
    out = capsys.readouterr().out
    u = User.objects.get(username="newadmin")
    assert u.is_staff and u.is_superuser and u.groups.filter(name="Admin").exists() and u.check_password(re.search(r"shown once\): (\S+)", out).group(1))
    assert "/staff/login/" in out and "/staff/2fa/setup/" in out
    call_command("create_staff_user", "door", "--role", "checkin", "--generate-password")
    assert User.objects.get(username="door").groups.get().name == "Check-in volunteer"
    dev = TOTPDevice.objects.create(user=u, name="x", confirmed=True)
    call_command("create_staff_user", "newadmin", "--role", "admin", "--reset-2fa")
    assert not TOTPDevice.objects.filter(pk=dev.pk).exists()


def _req(**meta):
    from django.test import RequestFactory

    return RequestFactory().get("/", **meta)


def test_client_ip_trusts_forwarding_headers_only_when_told_to(settings):
    spoof = {"REMOTE_ADDR": "10.1.1.1", "HTTP_X_FORWARDED_FOR": "6.6.6.6, 203.0.113.9"}
    settings.TRUST_X_FORWARDED_FOR = False
    assert ratelimit.client_ip(_req(**spoof)) == "10.1.1.1"
    settings.TRUST_X_FORWARDED_FOR = True
    assert ratelimit.client_ip(_req(**spoof)) == "203.0.113.9"  # rightmost: what the trusted proxy added, never the client-set leftmost
    assert ratelimit.client_ip(_req(**spoof, HTTP_X_VERCEL_FORWARDED_FOR="198.51.100.4")) == "198.51.100.4"
    assert ratelimit.client_ip(_req(REMOTE_ADDR="10.1.1.1", HTTP_X_FORWARDED_FOR="not-an-ip")) is None
