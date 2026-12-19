from django.conf import settings
from django.db import models
from django_otp.models import Device


class EmailCodeDevice(Device):
    """Marks a session as verified by an emailed code (django-otp only needs a confirmed Device in the session).
    It never verifies a token itself: staff/emailcode.py checks the code, then puts this device in the session."""

    def verify_token(self, token):
        return False  # match_token / the authenticator form must never be able to sign in with it


class StaffLoginCode(models.Model):
    """One emailed sign-in code. Only a keyed hash is stored, never the code. Single use: `used_at` is set once, by a
    conditional UPDATE, when the code is accepted, replaced by a newer one, killed by too many wrong tries, or never delivered."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="login_codes")
    code_hash = models.CharField(max_length=128)  # "<salt>$<hmac>"
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    last_sent_at = models.DateTimeField()  # when a send was last attempted: the resend delay counts from here, even after a failed send
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["user", "-created_at"])]
