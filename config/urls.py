from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path
from django.views import defaults

from events.checkin_views import checkin_page
from staff.views import admin_link


def _api_json(status, code, message, default):
    """Unknown or failing /api/ paths answer in the API's JSON error shape; every other page keeps Django's default."""
    def view(request, *args, **kwargs):
        if request.path.startswith("/api/"):
            return JsonResponse({"error": {"code": code, "message": message}}, status=status)
        return default(request, *args, **kwargs)
    return view


handler404 = _api_json(404, "not_found", "No such endpoint.", defaults.page_not_found)
handler500 = _api_json(500, "server_error", "Something went wrong. Try again in a moment.", defaults.server_error)

urlpatterns = [
    path("django-admin/", admin.site.urls),  # Django's own admin; the public dashboard is the custom overlay
    path("admin/", admin_link, name="admin-link"),  # bookmarkable dashboard link (not /django-admin/); sign-in then the overlay at /#admin
    path("staff/checkin/<int:event_id>/", checkin_page, name="staff-checkin"),  # before staff/ so it is never shadowed
    path("staff/", include("staff.urls")),  # sign-in, two-step verification, enrolment
    path("api/v1/", include("events.urls")),
    path("", include("events.site_urls")),  # /verify/, /ticket/recover/, /certificates/<id>.pdf, /cron/
    path("", include("society.urls")),
]
