from django.contrib import admin
from django.shortcuts import redirect
from django.utils.http import urlencode

from . import permissions


class StaffAdminSite(admin.AdminSite):
    """Same gate as the APIs, and no password form of its own: sign-in goes through /staff/login/
    (throttled, with the TOTP step)."""

    def has_permission(self, request):
        return permissions.check(request.user) is None

    def login(self, request, extra_context=None):
        from django.conf import settings

        return redirect(f"{settings.LOGIN_URL}?{urlencode({'next': request.GET.get('next', request.path.replace('login/', ''))})}")
