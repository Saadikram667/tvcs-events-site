"""python manage.py create_staff_user <username> --role admin|organiser|checkin [--superuser] [--reset-2fa]

Creates (or updates) a staff account in the right role group and prints the two-step enrolment URL.
The password is prompted (or generated and printed once with --generate-password). Run it from a trusted shell."""
import getpass
import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django_otp import devices_for_user

from events.apps import ROLE_ADMIN, ROLE_ORGANISER, ROLE_VOLUNTEER

ROLES = {"admin": ROLE_ADMIN, "organiser": ROLE_ORGANISER, "checkin": ROLE_VOLUNTEER}


class Command(BaseCommand):
    help = "Create or update a staff user in a role group and print the 2FA setup URL."

    def add_arguments(self, p):
        p.add_argument("username")
        p.add_argument("--role", required=True, choices=sorted(ROLES))
        p.add_argument("--email", default="")
        p.add_argument("--superuser", action="store_true", help="also grant superuser (first administrator; needed for /django-admin/)")
        p.add_argument("--generate-password", action="store_true", help="print a random password once instead of prompting")
        p.add_argument("--reset-2fa", action="store_true", help="delete the user's authenticators and backup codes (lost phone); they re-enrol at the setup URL")

    def handle(self, *a, username, role, email, superuser, generate_password, reset_2fa, **o):
        User = get_user_model()
        user = User.objects.filter(username=username).first()
        created = user is None
        if created:
            user = User(username=username)
        user.email = email or user.email
        user.is_staff, user.is_active = True, True
        if superuser:
            user.is_superuser = True
        if created or generate_password:
            pw = secrets.token_urlsafe(18) if generate_password else getpass.getpass("Password (12+ characters): ")
            try:
                validate_password(pw, user)
            except ValidationError as e:
                raise CommandError(" ".join(e.messages))
            user.set_password(pw)
            if generate_password:
                self.stdout.write(f"Password (shown once): {pw}")
        user.save()
        user.groups.set([Group.objects.get(name=ROLES[role])])  # groups come from `migrate` (events app)
        if reset_2fa:
            for dev in list(devices_for_user(user, confirmed=None)):
                dev.delete()
        enrolled = any(d.__class__.__name__ != "EmailCodeDevice" for d in devices_for_user(user, confirmed=True))  # the emailed-code marker is not an authenticator
        base = settings.PUBLIC_SITE_URL
        self.stdout.write(self.style.SUCCESS(f"{'Created' if created else 'Updated'} {username} as {ROLES[role]}."))
        if enrolled:
            self.stdout.write("Two-step sign-in is already set up for this user.")
        else:
            self.stdout.write(f"Next: sign in at {base}/staff/login/ then you land on {base}/staff/2fa/setup/ to scan the QR code. "
                              "Do this immediately: until a device is confirmed, the password alone can start enrolment.")
