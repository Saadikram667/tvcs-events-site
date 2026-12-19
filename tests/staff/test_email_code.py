"""Emailed six-digit sign-in code for designated accounts (staff/emailcode.py) and the /admin/ bookmark."""
import logging
import re
import smtplib
from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.core import mail
from django.test import Client, RequestFactory
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice

from events.models import AuditLog
from staff import emailcode
from staff.models import StaffLoginCode
from staff.views import GENERIC_EMAIL_CODE, safe_next

from staff_helpers import PASSWORD, code_for

pytestmark = pytest.mark.django_db
TO = "owner@example.test"
NEXT = "/#admin"


@pytest.fixture
def email_on(settings):
    settings.STAFF_EMAIL_2FA_TO = TO
    settings.STAFF_EMAIL_2FA_ACCOUNTS = []
    settings.STAFF_EMAIL_CODE_TTL_SECONDS = 300
    settings.STAFF_EMAIL_CODE_RESEND_SECONDS = 60
    settings.STAFF_EMAIL_CODE_MAX_ATTEMPTS = 5
    settings.DEFAULT_FROM_EMAIL = "site@example.test"


@pytest.fixture
def boss(make_user, email_on):
    """A superuser (designated by default) with no authenticator at all, and a profile address that must NOT receive the code."""
    u, _ = make_user(superuser=True, enrolled=False, name="boss")
    u.email = "profile@example.test"
    u.save()
    return u


def signin(c, u, password=PASSWORD, **extra):
    return c.post("/staff/login/", {"username": u.username, "password": password, **extra}, REMOTE_ADDR="10.0.0.1")


def sent_code(i=-1) -> str:
    return re.search(r"\n(\d{6})\n", mail.outbox[i].body).group(1)


def age(seconds=120):
    """Pretend the last send happened `seconds` ago (the resend delay counts from last_sent_at)."""
    StaffLoginCode.objects.update(last_sent_at=timezone.now() - timedelta(seconds=seconds))


def resend(c, **extra):
    return c.post("/staff/2fa/resend/", {"next": "/staff/", **extra})


def me(c):
    return c.get("/api/v1/staff/me/")


# ---------------------------------------------------------------- the happy path and what it must not do


def test_correct_code_grants_access(boss):
    c = Client()
    r = signin(c, boss)
    assert r.status_code == 302 and r["Location"].startswith("/staff/2fa/verify/")
    assert len(mail.outbox) == 1 and mail.outbox[0].to == [TO]  # the private address only, not the profile address
    assert "profile@example.test" not in str(mail.outbox[0].message())
    code = sent_code()
    assert re.fullmatch(r"\d{6}", code) and code not in mail.outbox[0].subject
    assert me(c).status_code == 403 and c.get("/staff/").status_code == 302 and c.get("/django-admin/").status_code == 302  # password alone: nothing
    before = c.cookies["sessionid"].value
    r = c.post("/staff/2fa/verify/", {"token": code, "next": "/staff/"})
    assert r.status_code == 302 and r["Location"] == "/staff/"
    assert c.cookies["sessionid"].value != before  # session id rotated
    assert me(c).status_code == 200 and c.get("/staff/").status_code == 200 and c.get("/django-admin/").status_code == 200
    assert AuditLog.objects.filter(action="auth.email_code_ok").exists()


def test_page_shows_masked_destination_never_the_code_or_the_address(boss):
    c = Client()
    signin(c, boss)
    page = c.get("/staff/2fa/verify/").content.decode()
    assert emailcode.mask(TO) == "o***@e***.test" and "o***@e***.test" in page and "configured admin address" in page
    assert TO not in page and sent_code() not in page


def test_wrong_code_is_denied_and_counted(boss):
    c = Client()
    signin(c, boss)
    code = sent_code()
    wrong = "000000" if code != "000000" else "111111"
    r = c.post("/staff/2fa/verify/", {"token": wrong})
    assert r.status_code == 200 and GENERIC_EMAIL_CODE in r.content.decode() and me(c).status_code == 403
    assert StaffLoginCode.objects.get().failed_attempts == 1
    assert c.post("/staff/2fa/verify/", {"token": "12ab"}).status_code == 200  # malformed counts too
    assert StaffLoginCode.objects.get().failed_attempts == 2
    assert c.post("/staff/2fa/verify/", {"token": code}).status_code == 302  # the right one still works while attempts remain


def test_expired_code_is_rejected(boss):
    c = Client()
    signin(c, boss)
    StaffLoginCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    r = c.post("/staff/2fa/verify/", {"token": sent_code()})
    assert r.status_code == 200 and GENERIC_EMAIL_CODE in r.content.decode() and me(c).status_code == 403


def test_used_code_cannot_be_reused(boss):
    c = Client()
    signin(c, boss)
    code = sent_code()
    assert c.post("/staff/2fa/verify/", {"token": code}).status_code == 302
    c2 = Client()
    signin(c2, boss)  # inside the resend delay: no new mail, and the old code is spent
    assert len(mail.outbox) == 1
    assert c2.post("/staff/2fa/verify/", {"token": code}).status_code == 200 and me(c2).status_code == 403


def test_replaced_code_is_rejected(boss, monkeypatch):
    values = iter([123456, 654321])
    monkeypatch.setattr(emailcode.secrets, "randbelow", lambda n: next(values))
    c = Client()
    signin(c, boss)
    first = sent_code()
    age()
    assert resend(c).status_code == 302 and len(mail.outbox) == 2
    second = sent_code()
    assert (first, second) == ("123456", "654321")
    assert StaffLoginCode.objects.filter(used_at__isnull=True).count() == 1
    assert c.post("/staff/2fa/verify/", {"token": first}).status_code == 200 and me(c).status_code == 403
    assert c.post("/staff/2fa/verify/", {"token": second}).status_code == 302 and me(c).status_code == 200


def test_max_attempts_kills_the_code_until_a_new_one_is_requested(boss):
    c = Client()
    signin(c, boss)
    code = sent_code()
    wrong = "000000" if code != "000000" else "111111"
    for _i in range(5):
        assert c.post("/staff/2fa/verify/", {"token": wrong}).status_code == 200
    assert StaffLoginCode.objects.get().used_at is not None  # dead
    assert c.post("/staff/2fa/verify/", {"token": code}).status_code == 200 and me(c).status_code == 403  # even the right code
    resend(c)
    assert len(mail.outbox) == 1  # resend delay still applies after a dead code
    age()
    resend(c)
    assert len(mail.outbox) == 2
    assert c.post("/staff/2fa/verify/", {"token": sent_code()}).status_code == 302 and me(c).status_code == 200


def test_resend_delay_is_enforced_everywhere(boss):
    c = Client()
    signin(c, boss)
    signin(c, boss)  # re-posting the password inside the delay must not mint a code either
    resend(c)
    resend(c)
    assert len(mail.outbox) == 1
    page = c.get("/staff/2fa/verify/?next=/staff/").content.decode()
    assert "Send a new code in" in page and "disabled" in page
    age()
    resend(c)
    assert len(mail.outbox) == 2
    assert "Send a new code in 60 s" in c.get("/staff/2fa/verify/").content.decode()  # the delay restarts with every send
    age()
    assert "disabled" not in c.get("/staff/2fa/verify/").content.decode().split('action="/staff/2fa/resend/"')[1].split("</form>")[0]


def test_resend_needs_a_session_and_a_designated_account(boss, make_user):
    assert Client().post("/staff/2fa/resend/").status_code == 302 and not mail.outbox
    assert Client().get("/staff/2fa/resend/").status_code == 405
    plain, _ = make_user(role="Organiser")
    c = Client()
    signin(c, plain)
    resend(c)
    assert not mail.outbox  # not designated: no mail from this route


# ---------------------------------------------------------------- delivery failure


def test_delivery_failure_keeps_the_session_unverified_and_never_leaks_the_code(boss, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    seen = []

    def boom(subject, body, *a, **kw):
        seen.append(body)
        raise smtplib.SMTPRecipientsRefused({TO: (550, b"no such mailbox")})

    monkeypatch.setattr(emailcode, "send_mail", boom)
    c = Client()
    r = signin(c, boss)
    assert r.status_code == 302 and r["Location"].startswith("/staff/2fa/verify/")  # no way around the second step
    code = re.search(r"\n(\d{6})\n", seen[0]).group(1)
    page = c.get("/staff/2fa/verify/")
    text = page.content.decode()
    assert "could not send" in text and code not in text and TO not in text
    assert me(c).status_code == 403 and c.get("/staff/").status_code == 302 and c.get("/django-admin/").status_code == 302
    assert c.post("/staff/2fa/verify/", {"token": code}).status_code == 200  # the undelivered code is dead
    assert me(c).status_code == 403
    assert resend(c).status_code == 302 and len(seen) == 1  # retry only after the resend delay
    assert code not in caplog.text and TO not in caplog.text and "no such mailbox" not in caplog.text and PASSWORD not in caplog.text
    audit = str(list(AuditLog.objects.values_list("action", "detail", "object")))
    assert "auth.email_code_failed" in audit and code not in audit and TO not in audit
    monkeypatch.undo()
    age()
    resend(c)
    assert len(mail.outbox) == 1 and c.post("/staff/2fa/verify/", {"token": sent_code()}).status_code == 302 and me(c).status_code == 200


def test_console_backend_is_refused_so_the_code_is_never_printed(boss, settings, capsys, caplog):
    settings.EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
    settings.DEBUG = False
    c = Client()
    signin(c, boss)
    out = capsys.readouterr()
    assert not re.search(r"\b\d{6}\b", out.out + out.err + caplog.text) and "could not send" in c.get("/staff/2fa/verify/").content.decode()
    assert me(c).status_code == 403 and StaffLoginCode.objects.get().used_at is not None


def test_dev_mode_with_console_backend_writes_to_a_file_not_a_console(boss, settings, capsys, tmp_path):
    settings.EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
    settings.DEBUG = True
    settings.EMAIL_FILE_PATH = str(tmp_path)
    signin(Client(), boss)
    out = capsys.readouterr()
    files = list(tmp_path.glob("*.log"))
    assert len(files) == 1 and re.search(r"\n\d{6}\n", files[0].read_text()) and not re.search(r"\b\d{6}\b", out.out + out.err)


# ---------------------------------------------------------------- the code (and the address) appear nowhere but the mail


def test_code_and_address_appear_in_no_response_log_or_audit_row(boss, caplog):
    caplog.set_level(logging.DEBUG)
    c = Client()
    bodies = [signin(c, boss).content, signin(c, boss, password="nope").content]
    bodies.append(c.get("/staff/2fa/verify/?next=/staff/").content)
    code = sent_code()
    wrong = "000000" if code != "000000" else "111111"
    bodies.append(c.post("/staff/2fa/verify/", {"token": wrong}).content)
    age()
    bodies.append(resend(c).content)
    bodies.append(c.get("/staff/2fa/verify/").content)
    code2 = sent_code()
    bodies.append(c.post("/staff/2fa/verify/", {"token": code2}).content)
    bodies.append(c.get("/staff/").content)
    for ex in (code, code2, "000000", TO, PASSWORD):
        if ex in ("000000",):
            continue
        assert all(ex.encode() not in b for b in bodies), ex
        assert ex not in caplog.text, ex
        assert ex not in str(list(AuditLog.objects.values_list("action", "detail", "object", "ip"))), ex
    row = StaffLoginCode.objects.order_by("id").first()
    assert code not in row.code_hash and len(row.code_hash.split("$")) == 2  # a salted keyed hash only


# ---------------------------------------------------------------- who uses it, and what it replaces


def test_totp_is_not_accepted_for_a_designated_account(boss):
    dev = TOTPDevice.objects.create(user=boss, name="t", confirmed=True)
    c = Client()
    signin(c, boss)
    r = c.post("/staff/2fa/verify/", {"token": code_for(dev)})
    assert r.status_code == 200 and me(c).status_code == 403
    assert "Send a new code" in c.get("/staff/2fa/verify/").content.decode() or "Send a new code in" in c.get("/staff/2fa/verify/").content.decode()


def test_password_alone_cannot_enrol_an_authenticator_for_a_designated_account(boss):
    c = Client()
    signin(c, boss)
    for r in (c.get("/staff/2fa/setup/"), c.post("/staff/2fa/setup/", {"token": "123456"})):
        assert r.status_code == 302 and r["Location"].startswith("/staff/2fa/verify/")
    assert not TOTPDevice.objects.filter(user=boss).exists()
    assert c.post("/staff/2fa/backup-codes/").status_code == 302 and me(c).status_code == 403
    assert c.get("/staff/login/?next=/staff/")["Location"].startswith("/staff/2fa/verify/")
    assert c.get("/staff/")["Location"].startswith("/staff/2fa/verify/")


def test_an_older_authenticator_session_stops_counting_once_the_feature_is_on(make_user, settings):
    u, dev = make_user(superuser=True, name="boss")
    c = Client()
    signin(c, u)
    assert c.post("/staff/2fa/verify/", {"token": code_for(dev)}).status_code == 302 and me(c).status_code == 200
    settings.STAFF_EMAIL_2FA_TO = TO
    assert me(c).status_code == 403  # same session, but this account now needs its emailed code
    settings.STAFF_EMAIL_2FA_TO = ""
    assert me(c).status_code == 200


def test_designated_account_is_gated_even_when_otp_is_not_required(boss, settings):
    settings.STAFF_REQUIRE_OTP = False  # DEBUG default
    c = Client()
    signin(c, boss)
    assert me(c).status_code == 403 and c.get("/django-admin/").status_code == 302 and c.get("/staff/").status_code == 302
    c.post("/staff/2fa/verify/", {"token": sent_code()})
    assert me(c).status_code == 200
    other, _ = ((User.objects.create_user("plain", password=PASSWORD, is_staff=True)), None)
    c2 = Client()
    signin(c2, other)  # not designated: unchanged, a password is enough while 2FA is not required
    assert c2.get("/staff/").status_code == 200 and len(mail.outbox) == 1


def test_feature_off_keeps_the_authenticator_flow(make_user, settings):
    settings.STAFF_REQUIRE_OTP = True
    u, dev = make_user(superuser=True, name="boss")
    c = Client()
    r = signin(c, u)
    assert r["Location"].startswith("/staff/2fa/verify/") and not mail.outbox
    assert "authenticator" in c.get("/staff/2fa/verify/").content.decode()
    assert c.post("/staff/2fa/verify/", {"token": code_for(dev)}).status_code == 302 and me(c).status_code == 200
    assert not StaffLoginCode.objects.exists()


def test_other_staff_keep_the_authenticator(boss, make_user, settings):
    settings.STAFF_REQUIRE_OTP = True
    u, dev = make_user(role="Organiser")
    c = Client()
    signin(c, u)
    assert not mail.outbox and c.post("/staff/2fa/verify/", {"token": code_for(dev)}).status_code == 302 and me(c).status_code == 200


def test_designated_account_selection(make_user, settings):
    root, _ = make_user(superuser=True, name="Root")
    org, _ = make_user(role="Organiser", name="organiser1")
    anon = type("A", (), {"is_authenticated": False})()
    settings.STAFF_EMAIL_2FA_TO = ""
    assert not emailcode.applies(root)  # no private address: feature off
    settings.STAFF_EMAIL_2FA_TO = "not-an-address"
    assert not emailcode.applies(root)
    settings.STAFF_EMAIL_2FA_TO = TO
    settings.STAFF_EMAIL_2FA_ACCOUNTS = []
    assert emailcode.applies(root) and not emailcode.applies(org) and not emailcode.applies(anon)  # default: every superuser
    settings.STAFF_EMAIL_2FA_ACCOUNTS = ["ORGANISER1"]
    assert emailcode.applies(org) and not emailcode.applies(root)  # an explicit list replaces the default (case-insensitive)


def test_destination_masking():
    assert emailcode.mask("owner@example.test") == "o***@e***.test" and emailcode.mask("") == "the configured address"


# ---------------------------------------------------------------- throttling


def test_code_entries_are_throttled_per_account(boss, settings):
    settings.LOGIN_THROTTLE = {**settings.LOGIN_THROTTLE, "email_code": (4, 900)}
    c = Client()
    signin(c, boss)
    code = sent_code()
    wrong = "000000" if code != "000000" else "111111"
    for _i in range(4):
        assert c.post("/staff/2fa/verify/", {"token": wrong}).status_code == 200
    r = c.post("/staff/2fa/verify/", {"token": code})  # the right code, but the account is locked (new codes would not help)
    assert r.status_code == 429 and me(c).status_code == 403 and AuditLog.objects.filter(action="auth.email_code_locked").exists()


def test_sending_is_capped_per_hour(boss, settings):
    settings.LOGIN_THROTTLE = {**settings.LOGIN_THROTTLE, "email_send": (3, 3600)}
    outcomes = []
    for _i in range(5):
        outcomes.append(emailcode.issue(boss))
        age()
    assert outcomes == [emailcode.SENT] * 3 + [emailcode.LIMITED] * 2 and len(mail.outbox) == 3


def test_password_login_is_still_throttled(boss):
    for _i in range(5):
        assert signin(Client(), boss, password="wrong").status_code == 200
    assert signin(Client(), boss).status_code == 429 and not mail.outbox  # a locked login sends nothing


# ---------------------------------------------------------------- /admin/ and safe_next


def test_admin_link_signed_out_goes_to_sign_in_then_the_dashboard(boss):
    c = Client()
    r = c.get("/admin/")
    assert r.status_code == 302 and r["Location"] == "/staff/login/?next=%2F%23admin" and "no-store" in r["Cache-Control"]
    form = c.get(r["Location"]).content.decode()
    assert 'name="next" value="/#admin"' in form
    r = signin(c, boss, next=NEXT)
    assert r["Location"] == "/staff/2fa/verify/?next=%2F%23admin"
    page = c.get(r["Location"]).content.decode()
    assert 'name="next" value="/#admin"' in page
    r = c.post("/staff/2fa/verify/", {"token": sent_code(), "next": NEXT})
    assert r.status_code == 302 and r["Location"] == "/#admin"


def test_admin_link_with_a_password_only_session_goes_to_verification(boss):
    c = Client()
    signin(c, boss)
    r = c.get("/admin/")
    assert r.status_code == 302 and r["Location"] == "/staff/2fa/verify/?next=%2F%23admin"
    assert c.get("/#admin").status_code == 200  # the public page itself carries no staff access


def test_admin_link_when_verified_opens_the_dashboard_directly(boss):
    c = Client()
    signin(c, boss)
    c.post("/staff/2fa/verify/", {"token": sent_code()})
    r = c.get("/admin/")
    assert r.status_code == 302 and r["Location"] == "/#admin"


def test_admin_link_for_an_authenticator_account(make_user, settings):
    settings.STAFF_REQUIRE_OTP = True
    u, dev = make_user()
    c = Client()
    signin(c, u)
    assert c.get("/admin/")["Location"] == "/staff/2fa/verify/?next=%2F%23admin"
    c.post("/staff/2fa/verify/", {"token": code_for(dev)})
    assert c.get("/admin/")["Location"] == "/#admin"


def test_admin_link_does_not_shadow_django_admin_or_staff_home(boss):
    c = Client()
    assert c.get("/django-admin/")["Location"].startswith("/django-admin/login/")  # Django's admin, still its own route
    assert c.get("/django-admin/login/?next=/django-admin/")["Location"].startswith("/staff/login/")
    assert c.get("/staff/")["Location"].startswith("/staff/login/")
    signin(c, boss)
    c.post("/staff/2fa/verify/", {"token": sent_code()})
    assert c.get("/staff/").status_code == 200 and c.get("/django-admin/").status_code == 200


def test_safe_next_accepts_the_dashboard_hash_and_still_rejects_the_rest():
    req = RequestFactory().get("/")
    assert safe_next(req, "/#admin") == "/#admin"
    assert safe_next(req, "/staff/") == "/staff/" and safe_next(req, "/django-admin/") == "/django-admin/"
    for evil in ("https://evil.example/", "//evil.example/#admin", "/\\evil.example", "javascript:alert(1)", "#admin", "admin", ""):
        assert safe_next(req, evil) == "/staff/", evil
