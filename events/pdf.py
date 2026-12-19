"""Certificate PDF (ReportLab, pure Python) and the signed download links.

The layout is the approved prototype canvas (docs/reference/prototype/index.html, drawCert): a 1400 x 990
canvas scaled onto A4 landscape. Every number below is the prototype's. The PDF is built in the request that
serves it (never inside a seat transaction) and is not cached.

Text safety (ReportLab does no shaping): see static/fonts/README.md. Names are NFC-normalised, control and
bidi characters removed, characters the font lacks are dropped, length is capped, the size shrinks to fit
(prototype fitText) and the text is finally truncated with "..." so nothing can overflow the page.
"""
import io
import os
import unicodedata
from urllib.parse import quote

import qrcode
from django.conf import settings
from django.core import signing
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4, landscape

W, H = 1400, 990
GEIST, GEIST_SEMI, PLAYFAIR = "TVCS-Geist", "TVCS-Geist-SemiBold", "TVCS-Playfair-MediumItalic"
_FONT_FILES = {GEIST: "Geist-Regular.ttf", GEIST_SEMI: "Geist-SemiBold.ttf", PLAYFAIR: "PlayfairDisplay-MediumItalic.ttf"}
PDF_SALT = "events.certificate-pdf"
MAX_TEXT = 120  # hard cap before fitting: DB limits are 80/100, but this function must survive anything


def _register_fonts():
    if GEIST in pdfmetrics.getRegisteredFontNames():
        return
    for name, fname in _FONT_FILES.items():
        pdfmetrics.registerFont(TTFont(name, os.path.join(settings.CERT_FONT_DIR, fname)))


def printable(text, font):
    """NFC, no control/format/bidi characters, only glyphs the font has. Spaces collapsed, capped."""
    _register_fonts()
    glyphs = pdfmetrics.getFont(font).face.charToGlyph
    s = unicodedata.normalize("NFC", "" if text is None else str(text))
    s = "".join(" " if c.isspace() else c for c in s if unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co", "Cn"))
    s = "".join(c for c in s if c == " " or ord(c) in glyphs)
    return " ".join(s.split())[:MAX_TEXT]


def fit(text, font, max_w, start, floor=28):
    """Prototype fitText (size steps of 4 down to `floor`), then truncate with '...' if it still does not fit."""
    size = start
    while True:
        size_used, size = size, size - 4
        if stringWidth(text, font, size_used) <= max_w or size <= floor:
            break
    if stringWidth(text, font, size_used) > max_w:
        while len(text) > 1 and stringWidth(text + "...", font, size_used) > max_w:
            text = text[:-1].rstrip()
        text += "..."
    return text, size_used


def _qr_modules(data):
    qr = qrcode.QRCode(border=0, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(data)
    qr.make(fit=True)
    return qr.get_matrix()


def render_certificate(*, name, event_name, event_date, venue, public_id, verify_url, society_name=None,
                       organiser_name=None, organiser_role=None, fallback_name=""):
    """Returns PDF bytes. `event_date` is already formatted (for example "Dec 31, 2026")."""
    _register_fonts()
    society = printable(society_name or settings.SOCIETY_NAME, GEIST_SEMI).upper()
    holder = printable(name, PLAYFAIR)
    if sum(c.isalpha() for c in holder) < 2:  # nothing renderable (other script, emoji): never print a blank
        holder = printable(fallback_name, PLAYFAIR) or "-"
    event_line = printable(event_name, GEIST_SEMI)
    when = printable(f"{event_date} · {venue}" if venue else event_date, GEIST)
    org_name = printable(organiser_name or settings.CERT_ORGANISER_NAME, GEIST)
    org_role = printable(organiser_role or settings.CERT_ORGANISER_ROLE, GEIST)
    cert_id = printable(public_id, GEIST_SEMI)

    scale = landscape(A4)[0] / W
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(W * scale, H * scale), pageCompression=1)
    c.setTitle("Certificate of Participation")
    c.setAuthor(society.title() if society else "")
    c.setSubject(f"Certificate {cert_id}")
    c.scale(scale, scale)

    def y(v):  # canvas (top-left origin) to PDF (bottom-left origin)
        return H - v

    def hexfill(h):
        c.setFillColor(h)

    # background gradient #121214 -> #0A0A0B from top-left to bottom-right, clipped to the page
    c.saveState()
    clip = c.beginPath()
    clip.rect(0, 0, W, H)
    c.clipPath(clip, stroke=0, fill=0)
    c.linearGradient(0, y(0), W, y(H), ("#121214", "#0A0A0B"), (0, 1), extend=True)
    c.restoreState()

    c.setStrokeColor("#ECE8DF")
    c.setStrokeAlpha(0.35)
    c.setLineWidth(3)
    c.rect(40, y(40 + 910), 1320, 910, stroke=1, fill=0)
    c.setStrokeAlpha(1)
    c.setStrokeColor("#D8AE48")
    c.setLineWidth(2)
    c.rect(62, y(62 + 866), 1276, 866, stroke=1, fill=0)
    hexfill("#B9B2A3")
    c.rect(560, y(112 + 6), 280, 6, stroke=0, fill=1)

    def centred(text, font, size, colour, baseline):
        hexfill(colour)
        c.setFont(font, size)
        c.drawCentredString(700, y(baseline), text)

    text, size = fit(society, GEIST_SEMI, 1150, 34)
    centred(text, GEIST_SEMI, size, "#ECE8DF", 190)
    centred("CERTIFICATE OF PARTICIPATION", GEIST_SEMI, 26, "#A39D90", 270)
    centred("This certifies that", GEIST, 30, "#A39D90", 365)
    text, size = fit(holder, PLAYFAIR, 1100, 96)
    centred(text, PLAYFAIR, size, "#ECE8DF", 480)
    centred("took part in", GEIST, 30, "#A39D90", 560)
    text, size = fit(event_line, GEIST_SEMI, 1100, 50)
    centred(text, GEIST_SEMI, size, "#ECE8DF", 640)
    text, size = fit(when, GEIST, 1100, 26, floor=18)
    centred(text, GEIST, size, "#A39D90", 700)

    hexfill("#A39D90")
    c.rect(120, y(840 + 2), 240, 2, stroke=0, fill=1)
    c.setFont(GEIST, 22)
    c.drawString(120, y(875), fit(org_name, GEIST, 560, 22, floor=14)[0])
    c.drawString(120, y(905), fit(org_role, GEIST, 560, 22, floor=14)[0])
    c.drawRightString(1110, y(835), "Certificate ID")
    hexfill("#ECE8DF")
    c.setFont(GEIST_SEMI, 22)
    c.drawRightString(1110, y(870), cert_id)

    # QR: vector, light quiet zone so it scans on the dark page. Encodes the absolute verify URL.
    qx, qy, box, pad = 1150, 735, 150, 9
    hexfill("#ECE8DF")
    c.roundRect(qx, y(qy + box), box, box, 8, stroke=0, fill=1)
    matrix = _qr_modules(verify_url)
    cell = (box - 2 * pad) / len(matrix)
    hexfill("#0A0A0B")
    for r, row in enumerate(matrix):
        for k, on in enumerate(row):
            if on:
                c.rect(qx + pad + k * cell, y(qy + pad + (r + 1) * cell), cell + 0.2, cell + 0.2, stroke=0, fill=1)  # 0.2 overlap hides seams

    c.showPage()
    c.save()
    return buf.getvalue()


def certificate_pdf(cert):
    """PDF bytes for a Certificate row (select_related registration__event). The caller checks revoked_at."""
    from . import services as svc  # local: services imports models, pdf must stay importable on its own

    reg, ev = cert.registration, cert.registration.event
    d = ev.starts_at.astimezone(svc.society_tz())
    return render_certificate(
        name=reg.full_name, fallback_name=reg.student_id_display, event_name=ev.name, event_date=f"{d:%b} {d.day}, {d.year}",
        venue=ev.venue, public_id=cert.public_id, verify_url=verify_url(cert.public_id))


def verify_url(public_id):
    return f"{settings.PUBLIC_SITE_URL}/verify/{public_id}/"


# --------------------------------------------------------------------------- signed download links


def pdf_ttl():
    return int(getattr(settings, "CERT_PDF_URL_TTL_SECONDS", 600))


def sign_pdf(public_id):
    return signing.dumps({"c": public_id}, salt=PDF_SALT)


def signature_ok(token, public_id):
    """True only for an untampered, unexpired token that was signed for exactly this certificate id."""
    try:
        return signing.loads(str(token), salt=PDF_SALT, max_age=pdf_ttl()).get("c") == public_id
    except (signing.BadSignature, AttributeError):
        return False


def pdf_url(public_id):
    return f"{settings.PUBLIC_SITE_URL}/certificates/{public_id}.pdf?s={quote(sign_pdf(public_id), safe='')}"
