from django.contrib.admin.apps import AdminConfig


class StaffAdminConfig(AdminConfig):
    """Replaces django.contrib.admin in INSTALLED_APPS so admin.site is the OTP-enforcing site."""

    default_site = "staff.admin_site.StaffAdminSite"
