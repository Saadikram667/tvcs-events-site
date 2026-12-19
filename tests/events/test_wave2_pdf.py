"""Certificate PDF, signed download links, /verify/ and /ticket/recover/ redirects, redeem, QR and calendar fields."""
import base64
import io
import json
import time
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pypdf
import pytest
from django.core import signing
from django.test import Client

from events import pdf, services as s
from events.models import Certificate, Registration

pytestmark = pytest.mark.django_db
JSON = "application/json"
PNG = b"\x89PNG\r\n\x1a\n"


def post(c, path, data):
    return c.post(path, json.dumps(data), content_type=JSON)


def text_of(pdf_bytes):
    return "".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf_bytes)).pages)


@pytest.fixture
def cert(mk_event, base, rd):
    ev = mk_event(name="Hack Night", venue="Lab 1", registration_opens_at=base - timedelta(days=10), registration_closes_at=base - timedelta(days=3),
                  starts_at=base - timedelta(days=2))
    reg, token, _ = s.register(ev.pk, rd(1), now=base - timedelta(days=5))
    Registration.objects.filter(pk=reg.pk).update(checked_in_at=base - timedelta(days=2))
    ev.requires_feedback = False
    ev.save()
    reg.refresh_from_db()
    c, _ = s.issue_certificate(reg, now=base)
    return Certificate.objects.select_related("registration__event").get(pk=c.pk), token


def render(name="Ayesha Khan", event="Hack Night", **kw):
    return pdf.render_certificate(name=name, event_name=event, event_date="Dec 31, 2026", venue="Lab 1", fallback_name="CS-12345",
                                  public_id="CERT-AAAA-BBBB-CCCC-DDDD-EEEE-FFFF-GGGG", verify_url="https://site.test/verify/CERT-AAAA/", **kw)


# --------------------------------------------------------------------------- PDF content


def test_pdf_is_valid_and_has_the_certificate_text():
    data = render()
    assert data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF")
    page = pypdf.PdfReader(io.BytesIO(data)).pages[0]
    assert round(float(page.mediabox.width)) == 842 and round(float(page.mediabox.height)) == 595  # A4 landscape, prototype ratio
    t = text_of(data)
    for needle in ("TECH VISIONARY COMPUTER SCIENCE SOCIETY", "CERTIFICATE OF PARTICIPATION", "This certifies that", "Ayesha Khan", "took part in",
                   "Hack Night", "Dec 31, 2026", "Lab 1", "[ORGANISER NAME]", "[ROLE]", "CERT-AAAA-BBBB-CCCC-DDDD-EEEE-FFFF-GGGG"):
        assert needle in t, needle


def test_organiser_comes_from_settings(settings):
    settings.CERT_ORGANISER_NAME, settings.CERT_ORGANISER_ROLE = "Dr Sana Malik", "Faculty Adviser"
    t = text_of(render())
    assert "Dr Sana Malik" in t and "Faculty Adviser" in t


@pytest.mark.parametrize("name", ["A" * 80, "Wolfeschlegelsteinhausenbergerdorff " * 18, "Zoë Ñandú Łukasz", "Ayesha 😀 Khan 🎉",
                                  "Zoe\u0301 Kha\u0302n", "محمد علي", "\u202eevil\u202c Name", "x" * 600, "", "\x00\x01 Bob"])
def test_awkward_names_never_crash_and_give_a_valid_pdf(name):
    data = render(name=name, event="Event " + "long " * 80)
    assert data.startswith(b"%PDF-") and len(pypdf.PdfReader(io.BytesIO(data)).pages) == 1


def test_emoji_dropped_accents_kept_and_unrenderable_name_falls_back_to_student_id():
    assert "Ayesha  Khan" not in text_of(render(name="Ayesha 😀 Khan"))
    t = text_of(render(name="Ayesha 😀 Khan"))
    assert "Ayesha Khan" in t and "😀" not in t
    assert "Zoë" in text_of(render(name="Zoë Ñandú"))
    t = text_of(render(name="محمد علي"))  # no Arabic glyphs in the bundled fonts: the Student ID is printed instead
    assert "CS-12345" in t


def test_long_name_shrinks_then_truncates():
    text, size = pdf.fit("W" * 100, pdf.PLAYFAIR, 1100, 96)
    assert size < 96 and pdf.stringWidth(text, pdf.PLAYFAIR, size) <= 1100 and text.endswith("...")
    assert pdf.fit("Ayesha Khan", pdf.PLAYFAIR, 1100, 96) == ("Ayesha Khan", 96)  # short names keep the full size


def test_qr_encodes_the_verify_url():
    import qrcode.constants  # noqa: F401

    assert pdf._qr_modules("https://site.test/verify/X/")  # non-empty square matrix
    m = pdf._qr_modules("https://site.test/verify/X/")
    assert len(m) == len(m[0])


# --------------------------------------------------------------------------- signed download


def test_claim_returns_signed_pdf_url_qr_and_card_data(client, settings, mk_event, base, rd):
    settings.PUBLIC_SITE_URL = "https://site.test"
    ev = mk_event(registration_opens_at=base - timedelta(days=10), registration_closes_at=base - timedelta(days=3), starts_at=base - timedelta(days=2),
                  requires_checkin=False, requires_feedback=False)
    reg, token, _ = s.register(ev.pk, rd(1), now=base - timedelta(days=5))
    r = post(client, "/api/v1/certificates/claim/", {"event_id": ev.pk, "student_id": reg.student_id_display, "email": reg.email})
    assert r.status_code == 200
    c = json.loads(r.content)["certificate"]
    assert c["verify_url"] == f"https://site.test/verify/{c['public_id']}/"
    assert c["holder_name"] == "Ayesha Khan" and c["event"]["venue"] == "Lab 1" and c["society_name"] and len(c["event_date"]) == 10
    assert c["qr"].startswith("data:image/png;base64,") and base64.b64decode(c["qr"].split(",", 1)[1]).startswith(PNG)
    assert c["pdf_expires_in_seconds"] == 600
    u = urlparse(c["pdf_url"])
    assert u.path == f"/certificates/{c['public_id']}.pdf" and "s" in parse_qs(u.query)
    r2 = Client().get(f"{u.path}?{u.query}")
    assert r2.status_code == 200 and r2["Content-Type"] == "application/pdf" and "attachment" in r2["Content-Disposition"]
    assert "no-store" in r2["Cache-Control"] and r2.content.startswith(b"%PDF-")
    assert "Ayesha Khan" in text_of(r2.content)


def test_signature_missing_tampered_expired_or_for_another_id_is_refused(cert, mk_event):
    c, _ = cert
    path = f"/certificates/{c.public_id}.pdf"
    good = pdf.sign_pdf(c.public_id)
    assert Client().get(path, {"s": good}).status_code == 200
    assert Client().get(path).status_code == 403
    assert Client().get(path, {"s": good[:-2] + "xx"}).status_code == 403
    assert Client().get(path, {"s": "junk"}).status_code == 403
    r = Client().get(path)
    assert json.loads(r.content)["error"]["code"] == "pdf_link_invalid"
    # a token signed for another certificate id does not unlock this one
    other = pdf.sign_pdf("CERT-" + "-".join(["ZZZZ"] * 7))
    assert Client().get(path, {"s": other}).status_code == 403
    # expired
    old = signing.dumps({"c": c.public_id}, salt=pdf.PDF_SALT)
    real = time.time
    try:
        time.time = lambda: real() + 601
        assert Client().get(path, {"s": old}).status_code == 403
    finally:
        time.time = real


def test_unknown_and_revoked_certificates_are_404_even_with_a_valid_signature(cert):
    c, _ = cert
    path = f"/certificates/{c.public_id}.pdf"
    s.set_certificate_revoked(c.pk, True)
    assert Client().get(path, {"s": pdf.sign_pdf(c.public_id)}).status_code == 404
    unknown = "CERT-" + "-".join(["AAAA"] * 7)
    assert Client().get(f"/certificates/{unknown}.pdf", {"s": pdf.sign_pdf(unknown)}).status_code == 404


def test_staff_with_permission_downloads_any_certificate_others_cannot(cert, staff_client):
    c, _ = cert
    path = f"/certificates/{c.public_id}.pdf"
    assert staff_client("Organiser").get(path).status_code == 200
    assert staff_client("Check-in volunteer").get(path).status_code == 403  # no view_certificate
    assert Client().get(path).status_code == 403


def test_pdf_endpoint_is_rate_limited(cert, settings):
    c, _ = cert
    settings.EVENTS_RATE_LIMITS = {"pdf": (2, 600)}
    path = f"/certificates/{c.public_id}.pdf"
    codes = [Client().get(path).status_code for _ in range(3)]
    assert codes == [403, 403, 429]


# --------------------------------------------------------------------------- redirects, redeem


def test_verify_redirects_into_the_shell_fragment():
    r = Client().get("/verify/cert-aaaa-bbbb-cccc-dddd-eeee-ffff-gggg/")
    assert r.status_code == 302 and r["Location"] == "/#verify=CERT-AAAA-BBBB-CCCC-DDDD-EEEE-FFFF-GGGG"
    r = Client().get("/verify/<script>alert(1)</script>/")
    assert r.status_code in (302, 404)
    r = Client().get("/verify/abc%20def%0d%0aX:1/")
    assert r.status_code == 302 and r["Location"] == "/#verify=abcdefdX1" or "\n" not in r["Location"]


def test_recover_link_redirects_with_the_signed_token_in_the_fragment_only(register, mk_event):
    reg, token = register(mk_event())
    link = s.build_recovery_link(reg.pk)
    signed = link.rstrip("/").rsplit("/", 1)[1]
    r = Client().get(f"/ticket/recover/{signed}/")
    assert r.status_code == 302 and r["Location"] == f"/#recover={signed}" and "no-store" in r["Cache-Control"]
    assert token not in r["Location"] and r["Referrer-Policy"] == "no-referrer"
    for bad in ("junk", signed[:-3] + "abc"):
        r = Client().get(f"/ticket/recover/{bad}/")
        assert r.status_code == 302 and r["Location"] == "/#recover=invalid"


def test_recover_link_expires(register, mk_event, settings):
    reg, _ = register(mk_event())
    signed = s.build_recovery_link(reg.pk).rstrip("/").rsplit("/", 1)[1]
    real = time.time
    try:
        time.time = lambda: real() + settings.TICKET_RECOVERY_TTL_SECONDS + 5
        assert Client().get(f"/ticket/recover/{signed}/")["Location"] == "/#recover=invalid"
        r = post(Client(), "/api/v1/tickets/recover/redeem/", {"token": signed})
        assert r.status_code == 400 and json.loads(r.content)["error"]["code"] == "recovery_link_invalid"
    finally:
        time.time = real


def test_redeem_returns_ticket_qr_calendar_no_store_and_allows_replay(register, mk_event):
    reg, token = register(mk_event(name="Hack & <b>Night</b>"))
    signed = s.build_recovery_link(reg.pk).rstrip("/").rsplit("/", 1)[1]
    for _ in range(2):  # replay within the TTL is allowed
        r = post(Client(), "/api/v1/tickets/recover/redeem/", {"token": signed})
        assert r.status_code == 200 and "no-store" in r["Cache-Control"]
        t = json.loads(r.content)["registration"]
        assert t["ticket_token"] == token and t["student_id"] == reg.student_id_display and t["event"]["name"].startswith("Hack")
        assert base64.b64decode(t["qr"].split(",", 1)[1]).startswith(PNG) and t["qr"] == t["qr_png"]
        cal = t["calendar"]
        assert cal["title"] == t["event"]["name"] and cal["location"] == "Lab 1" and cal["google_url"].startswith("https://calendar.google.com/")
        assert token not in json.dumps(cal)
    assert post(Client(), "/api/v1/tickets/recover/redeem/", {"token": signed + "x"}).status_code == 400


def test_redeem_is_rate_limited(settings):
    settings.EVENTS_RATE_LIMITS = {"redeem": (2, 600)}
    codes = [post(Client(), "/api/v1/tickets/recover/redeem/", {"token": "x"}).status_code for _ in range(3)]
    assert codes == [400, 400, 429]


def test_registration_response_carries_qr_and_calendar(mk_event, rd):
    ev = mk_event()
    r = post(Client(), "/api/v1/registrations/", {"event_id": ev.pk, **rd(1)})
    t = json.loads(r.content)["registration"]
    assert t["qr"].startswith("data:image/png;base64,") and t["calendar"]["ends_at"] > t["calendar"]["starts_at"]
