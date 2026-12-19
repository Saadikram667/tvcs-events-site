"""THE staff gate. Every staff-only endpoint (events API, media API, /django-admin/) calls `check`
(or a decorator built on it): active + is_staff, an OTP-verified session whenever
settings.STAFF_REQUIRE_OTP (always for an account that uses the emailed code), then the Django permission. Nothing else decides who is staff."""
from functools import wraps

from django.conf import settings
from django.http import JsonResponse

ANY = None  # "any staff user, no specific permission"

NOT_AUTHENTICATED = ("not_authenticated", "Sign in as staff to continue.", 401)
TWO_FACTOR = ("two_factor_required", "Complete two-step sign-in to continue.", 403)
FORBIDDEN = ("forbidden", "Your role does not allow this action.", 403)


def otp_required() -> bool:
    return bool(getattr(settings, "STAFF_REQUIRE_OTP", False))


def uses_email_code(user) -> bool:
    """Designated account: signs in with an emailed code instead of an authenticator (staff/emailcode.py)."""
    from .emailcode import applies  # lazy: this module is imported before the app registry is ready

    return applies(user)


def is_verified(user) -> bool:
    fn = getattr(user, "is_verified", None)  # set by django_otp's OTPMiddleware
    if not (fn and fn()):
        return False
    from .models import EmailCodeDevice

    # A designated account counts only when its session was verified by an emailed code (not by an older authenticator session),
    # and an emailed-code session counts only while the account is still designated.
    return isinstance(getattr(user, "otp_device", None), EmailCodeDevice) == uses_email_code(user)


def check(user, perm=ANY):
    """None when allowed, else (code, message, http_status)."""
    if not (user.is_authenticated and user.is_active and user.is_staff):
        return NOT_AUTHENTICATED
    if (otp_required() or uses_email_code(user)) and not is_verified(user):  # a designated account needs its code even when STAFF_REQUIRE_OTP is off
        return TWO_FACTOR
    if perm is not ANY and not user.has_perm(perm):
        return FORBIDDEN
    return None


def require_perm(perm=ANY):
    """Decorator for plain Django views answering JSON {"error": code, "message": text}."""

    def deco(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            denied = check(request.user, perm)
            if denied is NOT_AUTHENTICATED and request.user.is_authenticated:
                denied = FORBIDDEN  # signed in but not (active) staff: 403 for the JSON media API
            if denied:
                resp = JsonResponse({"error": denied[0], "message": denied[1]}, status=denied[2])
                resp["Cache-Control"] = "no-store"
                return resp
            return view(request, *args, **kwargs)

        return wrapper

    return deco
