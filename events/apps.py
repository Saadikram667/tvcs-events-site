from django.apps import AppConfig
from django.db.models.signals import post_migrate

ROLE_ADMIN, ROLE_ORGANISER, ROLE_VOLUNTEER = "Admin", "Organiser", "Check-in volunteer"

_VOLUNTEER = ["view_event", "view_registration", "check_in_registration"]
_ORGANISER = _VOLUNTEER + [
    "add_event", "change_event", "view_registration_details", "view_accessibility_needs", "export_registrations",
    "cancel_registration", "view_feedback", "delete_feedback", "view_certificate", "issue_certificate",
    "revoke_certificate", "view_testimonial", "add_testimonial", "change_testimonial", "delete_testimonial", "review_ideas",
]
ROLE_PERMISSIONS = {ROLE_VOLUNTEER: _VOLUNTEER, ROLE_ORGANISER: _ORGANISER, ROLE_ADMIN: _ORGANISER + ["delete_event", "view_auditlog"]}
# Memories and the Our Team page live in the society app. Check-in volunteers get neither.
_SOCIETY = ["manage_media", "manage_team", "manage_content"]
SOCIETY_PERMISSIONS = {ROLE_ORGANISER: _SOCIETY, ROLE_ADMIN: _SOCIETY}


def create_roles(sender, **kwargs):
    from django.apps import apps
    from django.contrib.auth.models import Group, Permission
    from django.contrib.auth.management import create_permissions
    from django.db.models import Q

    for label in ("events", "society"):  # make sure the permissions exist before we look them up
        create_permissions(apps.get_app_config(label), verbosity=0, using=kwargs.get("using", "default"))
    for role, codenames in ROLE_PERMISSIONS.items():
        group, _ = Group.objects.get_or_create(name=role)
        perms = Permission.objects.filter(
            Q(content_type__app_label="events", codename__in=codenames)
            | Q(content_type__app_label="society", codename__in=SOCIETY_PERMISSIONS.get(role, [])))
        group.permissions.set(perms)


class EventsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "events"

    def ready(self):
        post_migrate.connect(create_roles, sender=self, dispatch_uid="events.create_roles")
