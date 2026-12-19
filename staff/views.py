"""Staff sign-in: password (/staff/login/), then a TOTP or backup code (/staff/2fa/verify/).
Designated accounts (staff/emailcode.py: STAFF_EMAIL_2FA_TO set, superusers or STAFF_EMAIL_2FA_ACCOUNTS) get a six-digit code by
email instead of the authenticator step, and never reach authenticator enrolment. /admin/ is the bookmarkable entry to the dashboard.
Enrolment (/staff/2fa/setup/) is open to a password-only session only while the account has NO confirmed
device; once one exists, the session must be verified before anything about 2FA can change."""
import base64
import logging

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from django_otp import devices_for_user, match_token
from django_otp import login as otp_login
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from . import emailcode, permissions as gate
from .ratelimit import clear_slots, client_ip, take_slot, throttle_ip

log = logging.getLogger("staff.auth")
GENERIC = "Incorrect username or password."  # one text for wrong user, wrong password, non-staff and locked
GENERIC_CODE = "That code is not valid."
GENERIC_EMAIL_CODE = "That code is not valid or has expired. Ask for a new code if you need one."
SEND_NOTICES = {  # what the verify page says after a send attempt (never anything about the code or the full address)
    emailcode.SENT: ("ok", "A new code was sent."),
    emailcode.FAILED: ("err", "We could not send the code right now. Try again shortly."),
    emailcode.LIMITED: ("err", "Too many codes were requested. Try again later."),
}
ADMIN_TARGET = "/#admin"  # the site root with the dashboard overlay
BACKUP_CODES = 10


def safe_next(request, raw) -> str:
    """Same-site relative paths only: no scheme, no host, no //host, no backslash tricks (open redirect)."""
    if raw and raw.startswith("/") and url_has_allowed_host_and_scheme(raw, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return raw
    return reverse("staff:home")


def _audit(request, user, action, **detail):
    try:
        from events import services as svc

        svc.audit(user, action, getattr(user, "pk", ""), detail, client_ip(request))
    except Exception:  # noqa: BLE001 - auditing must never break sign-in
        log.exception("audit write failed for %s", action)
    log.info("%s user=%s ip=%s %s", action, getattr(user, "get_username", lambda: "-")(), client_ip(request), detail or "")


def _confirmed(user) -> bool:
    """Has an authenticator or backup codes. (The emailed-code device is a marker only: counting it would lock an account
    out the day the feature is switched off.)"""
    return any(isinstance(d, (TOTPDevice, StaticDevice)) for d in devices_for_user(user, confirmed=True))


def _second_step(user, nxt) -> str:
    """Where a signed-in but unverified staff user goes: the verify page (emailed code or authenticator), enrolment, or on to `nxt`
    when no second step is required. A designated account always gets the verify page."""
    if emailcode.applies(user) or _confirmed(user):
        return f"{reverse('staff:2fa-verify')}?{urlencode({'next': nxt})}"
    if gate.otp_required():
        return f"{reverse('staff:2fa-setup')}?{urlencode({'next': nxt})}"
    return nxt


def _to_login(request):
    return redirect(f"{reverse('staff:login')}?{urlencode({'next': request.get_full_path()})}")


def _staff_user(request):
    u = request.user
    return u if (u.is_authenticated and u.is_active and u.is_staff) else None


def _page(request, template, status=200, **ctx):
    ctx.setdefault("next", safe_next(request, request.POST.get("next") or request.GET.get("next")))  # validated: it is rendered into hrefs
    return render(request, template, ctx, status=status)


def _limit(scope, key):
    attempts, window = settings.LOGIN_THROTTLE[scope]
    return take_slot(scope, key, attempts, window)


@never_cache
@require_http_methods(["GET", "POST"])
def login_view(request):
    if request.method == "GET":
        user = _staff_user(request)
        if user:  # already signed in (for example sent here by /django-admin/): carry on to the next step
            nxt = safe_next(request, request.GET.get("next"))
            if gate.check(user) is None:
                return redirect(nxt)
            return redirect(_second_step(user, nxt))
        return _page(request, "staff/login.html")
    ip = throttle_ip(request) or "unknown"
    username = request.POST.get("username", "")[:150]
    pair = f"{username.strip().lower()}|{ip}"
    if not (_limit("ip", ip) and _limit("user_ip", pair)):
        log.warning("auth.locked ip=%s", ip)
        resp = _page(request, "staff/login.html", status=429, error=GENERIC, username=username)
        resp["Retry-After"] = "900"
        return resp
    user = authenticate(request, username=username, password=request.POST.get("password", ""))
    if not (user and user.is_active and user.is_staff):
        log.info("auth.login_failed username=%r ip=%s", username[:60], ip)
        return _page(request, "staff/login.html", error=GENERIC, username=username)
    clear_slots("user_ip", pair, settings.LOGIN_THROTTLE["user_ip"][0])
    login(request, user)  # new session key
    _audit(request, user, "auth.login")
    nxt = safe_next(request, request.POST.get("next"))
    if emailcode.applies(user):  # password was right: mail the code now (no-op inside the resend delay)
        _send_code(request, user)
    return redirect(_second_step(user, nxt))


def _send_code(request, user):
    outcome = emailcode.issue(user)
    if outcome != emailcode.WAIT:
        _audit(request, user, f"auth.email_code_{outcome}", to=emailcode.mask(emailcode.destination()))
    request.session["staff_email_notice"] = outcome
    return outcome


@never_cache
@require_http_methods(["GET", "POST"])
def verify_view(request):
    user = _staff_user(request)
    if not user:
        return _to_login(request)
    nxt = safe_next(request, request.POST.get("next") or request.GET.get("next"))
    if gate.is_verified(user):
        return redirect(nxt)
    if emailcode.applies(user):
        return _email_verify(request, user)
    if not _confirmed(user):
        return redirect(f"{reverse('staff:2fa-setup')}?{urlencode({'next': nxt})}")
    if request.method == "GET":
        return _page(request, "staff/verify.html")
    if not _limit("otp", user.pk):
        _audit(request, user, "auth.2fa_locked")
        return _page(request, "staff/verify.html", status=429, error=GENERIC_CODE)
    device = match_token(user, request.POST.get("token", "").strip().replace(" ", ""))
    if device is None:
        log.info("auth.2fa_failed user=%s ip=%s", user.get_username(), client_ip(request))
        return _page(request, "staff/verify.html", error=GENERIC_CODE)
    request.session.cycle_key()
    otp_login(request, device)
    clear_slots("otp", user.pk, settings.LOGIN_THROTTLE["otp"][0])
    _audit(request, user, "auth.2fa_ok", device=device.__class__.__name__)
    return redirect(nxt)


def _email_page(request, user, status=200, **ctx):
    ctx.setdefault("masked", emailcode.mask(emailcode.destination()))
    ctx.update(wait=emailcode.resend_wait(user), active=emailcode.has_active_code(user))
    return _page(request, "staff/verify_email.html", status=status, **ctx)


def _email_verify(request, user):
    """Second step for a designated account: the six-digit code from the private mailbox. Nothing here can sign anyone in
    except emailcode.verify() returning "ok"; every other path renders this page again."""
    nxt = safe_next(request, request.POST.get("next") or request.GET.get("next"))
    if request.method == "GET":
        kind, text = SEND_NOTICES.get(request.session.pop("staff_email_notice", None), ("", ""))
        return _email_page(request, user, **({"error": text} if kind == "err" else {"notice": text}))
    if not _limit("email_code", user.pk):
        _audit(request, user, "auth.email_code_locked")
        return _email_page(request, user, status=429, error=GENERIC_EMAIL_CODE)
    reason = emailcode.verify(user, request.POST.get("token", ""))
    if reason != "ok":
        _audit(request, user, "auth.email_code_rejected", reason=reason)
        return _email_page(request, user, error=GENERIC_EMAIL_CODE)
    request.session.cycle_key()
    otp_login(request, emailcode.device_for(user))
    clear_slots("email_code", user.pk, settings.LOGIN_THROTTLE["email_code"][0])
    _audit(request, user, "auth.email_code_ok")
    return redirect(nxt)


@never_cache
@require_POST
def resend_view(request):
    user = _staff_user(request)
    if not user:
        return _to_login(request)
    nxt = safe_next(request, request.POST.get("next"))
    if gate.is_verified(user):
        return redirect(nxt)
    if not emailcode.applies(user):
        return redirect(f"{reverse('staff:2fa-verify')}?{urlencode({'next': nxt})}")
    _send_code(request, user)  # the resend delay and hourly cap are enforced inside emailcode.issue
    return redirect(f"{reverse('staff:2fa-verify')}?{urlencode({'next': nxt})}")


@never_cache
def admin_link(request):
    """GET /admin/: the bookmarkable way to the dashboard. Signed out -> sign in, then the code, then the dashboard;
    signed in but unverified -> the verification step; verified -> straight to the dashboard overlay."""
    user = _staff_user(request)
    if user and gate.check(user) is None:
        return redirect(ADMIN_TARGET)
    if user:
        return redirect(_second_step(user, ADMIN_TARGET))
    return redirect(f"{reverse('staff:login')}?{urlencode({'next': ADMIN_TARGET})}")


def _new_backup_codes(user):
    StaticDevice.objects.filter(user=user, name="backup").delete()
    dev = StaticDevice.objects.create(user=user, name="backup", confirmed=True)
    return [StaticToken.objects.create(device=dev, token=StaticToken.random_token()).token for _ in range(BACKUP_CODES)]


@never_cache
@require_http_methods(["GET", "POST"])
def setup_view(request):
    user = _staff_user(request)
    if not user:
        return _to_login(request)
    nxt = safe_next(request, request.POST.get("next") or request.GET.get("next"))
    if emailcode.applies(user):  # the emailed code replaces the authenticator: a password alone must never be able to enrol one
        return redirect(nxt if gate.is_verified(user) else f"{reverse('staff:2fa-verify')}?{urlencode({'next': nxt})}")
    if _confirmed(user):
        if not gate.is_verified(user):  # a stolen password must not be able to add its own authenticator
            return redirect(f"{reverse('staff:2fa-verify')}?{urlencode({'next': nxt})}")
        return _page(request, "staff/setup_done.html", already=True, next=nxt)
    device = TOTPDevice.objects.filter(user=user, confirmed=False).first() or TOTPDevice.objects.create(user=user, name="authenticator", confirmed=False)
    error = ""
    if request.method == "POST":
        if not _limit("otp", user.pk):
            error = GENERIC_CODE
        elif device.verify_token(request.POST.get("token", "").strip().replace(" ", "")):
            device.confirmed = True
            device.save(update_fields=["confirmed"])
            codes = _new_backup_codes(user)
            request.session.cycle_key()
            otp_login(request, device)
            _audit(request, user, "auth.2fa_enrolled")
            return _page(request, "staff/setup_done.html", codes=codes, next=nxt)  # shown once, never stored in clear again
        else:
            error = GENERIC_CODE
    from events.services import qr_data_uri  # the project's one QR helper

    secret = base64.b32encode(device.bin_key).decode()
    return _page(request, "staff/setup.html", error=error, qr=qr_data_uri(device.config_url),
                 secret=" ".join(secret[i:i + 4] for i in range(0, len(secret), 4)), next=nxt)


@never_cache
@require_http_methods(["GET", "POST"])
def backup_codes_view(request):
    user = _staff_user(request)
    if not user:
        return _to_login(request)
    if not gate.is_verified(user):
        return redirect(reverse("staff:2fa-verify"))
    if emailcode.applies(user):  # backup codes belong to the authenticator flow, which this account does not use
        return redirect(reverse("staff:home"))
    if request.method == "POST":
        codes = _new_backup_codes(user)
        _audit(request, user, "auth.backup_codes_regenerated")
        return _page(request, "staff/setup_done.html", codes=codes)
    return _page(request, "staff/backup_codes.html")


@never_cache
def home_view(request):
    user = _staff_user(request)
    if not user:
        return _to_login(request)
    denied = gate.check(user)
    if denied:  # password-only session where a second factor is required
        return redirect(_second_step(user, reverse("staff:home")))
    return _page(request, "staff/home.html", roles=list(user.groups.values_list("name", flat=True)), has_admin=user.is_superuser, backup_codes=not emailcode.applies(user))


@require_POST
def logout_view(request):
    logout(request)
    return redirect("staff:login")
