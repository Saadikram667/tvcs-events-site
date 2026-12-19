"""Extra response fields for the ticket and certificate cards (kept out of views.py so that file stays small)."""
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings

from . import pdf, services as svc


def calendar_dict(event):
    end = event.starts_at + timedelta(minutes=settings.CALENDAR_DEFAULT_MINUTES)  # events have no end time: assumed length
    title, details = event.name, f"{settings.SOCIETY_NAME}. Bring your ticket QR code to check in."
    fmt = lambda dt: dt.strftime("%Y%m%dT%H%M%SZ")
    google = "https://calendar.google.com/calendar/render?" + urlencode(
        {"action": "TEMPLATE", "text": title, "dates": f"{fmt(event.starts_at)}/{fmt(end)}", "details": details, "location": event.venue})
    return {"title": title, "location": event.venue, "description": details, "starts_at": svc.iso(event.starts_at), "ends_at": svc.iso(end),
            "timezone": settings.SOCIETY_TIMEZONE, "google_url": google}


def certificate_card(cert, reg):
    ev = reg.event
    return {
        "public_id": cert.public_id, "status": "valid", "holder_name": reg.full_name, "issued_at": svc.iso(cert.issued_at),
        "event": {"id": reg.event_id, "name": ev.name, "starts_at": svc.iso(ev.starts_at), "venue": ev.venue},
        "event_date": ev.starts_at.astimezone(svc.society_tz()).date().isoformat(), "society_name": settings.SOCIETY_NAME,
        "verify_url": pdf.verify_url(cert.public_id), "qr": svc.qr_data_uri(pdf.verify_url(cert.public_id)),
        "pdf_url": pdf.pdf_url(cert.public_id), "pdf_expires_in_seconds": pdf.pdf_ttl(),
    }
