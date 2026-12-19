"""Staff check-in page: /staff/checkin/<event_id>/. A server-rendered shell; frontend/ts/checkin does the scanning
and calls POST /api/v1/staff/check-in/. Gate = staff.permissions.check (the one shared staff gate)."""
from datetime import timedelta
from urllib.parse import quote

from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache

from staff.permissions import check

from .models import Event


@never_cache
def checkin_page(request, event_id):
    denied = check(request.user, "events.check_in_registration")
    if denied:
        nxt = quote(request.get_full_path(), safe="/")
        if denied[0] == "not_authenticated":
            return redirect(f"/staff/login/?next={nxt}")
        if denied[0] == "two_factor_required":
            return redirect(f"/staff/2fa/verify/?next={nxt}")
        return HttpResponse("Your role cannot check students in.", status=403, content_type="text/plain; charset=utf-8")
    event = get_object_or_404(Event, pk=event_id)
    return render(request, "staff/checkin.html", {
        "event": event,
        "opens_at": event.starts_at - timedelta(minutes=event.check_in_opens_minutes_before),
        "closes_at": event.starts_at + timedelta(minutes=event.check_in_closes_minutes_after),
    })
