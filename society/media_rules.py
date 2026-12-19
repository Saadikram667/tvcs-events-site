"""Upload rules and server-side path generation. Mirrored in frontend/ts/media/upload.ts
(client pre-check only; this module is the authority)."""
from __future__ import annotations

import re
import unicodedata
import uuid
from urllib.parse import urlsplit

from django.conf import settings
from django.utils import timezone

MiB = 1024 * 1024
def max_bytes(kind: str) -> int:
    """Photos 10 MiB; videos settings.MEDIA_VIDEO_MAX_MIB (default 150, the Supabase Free plan allows 50)."""
    return 10 * MiB if kind == "image" else settings.MEDIA_VIDEO_MAX_MIB * MiB
CATEGORIES = ("team", "bts", "prep", "prof", "cover", "site")
SITE_VIDEO_MAX = 8 * MiB  # a "site" video is a short background clip: 8 MB stands in for the 5 second rule, which the server cannot measure
CAPTION_MAX, ALT_MAX, NAME_MAX = 120, 150, 120

# content type -> (kind, accepted filename extensions, canonical extension used in the stored path)
TYPES = {
    "image/jpeg": ("image", ("jpg", "jpeg"), "jpg"),
    "image/png": ("image", ("png",), "png"),
    "image/webp": ("image", ("webp",), "webp"),
    "image/gif": ("image", ("gif",), "gif"),
    "image/avif": ("image", ("avif",), "avif"),
    "video/mp4": ("video", ("mp4",), "mp4"),
    "video/webm": ("video", ("webm",), "webm"),
}
ALLOWED_MIME_TYPES = list(TYPES)

_CTRL = re.compile("[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]")  # control and bidi override characters


def clean_text(value: str) -> str:
    return _CTRL.sub("", unicodedata.normalize("NFC", value)).strip()


LINK_MAX = 500


def clean_link(value) -> tuple[str, str]:
    """(link, error) for a video link: empty is fine; otherwise a single http(s) address with a host, no spaces or control characters."""
    if value is None:
        return "", ""
    if not isinstance(value, str):
        return "", "Must be a web address."
    v = clean_text(value)
    if not v:
        return "", ""
    if len(v) > LINK_MAX:
        return "", f"At most {LINK_MAX} characters."
    parts = urlsplit(v)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname or re.search(r"\s", v):
        return "", "Enter a full web address starting with https://"
    return v, ""


def sanitize_filename(name: str) -> str:
    """Display-only name: no directories, no control or odd characters, bounded length."""
    base = re.split(r"[\\/]", clean_text(name))[-1]
    base = re.sub(r"[^\w.\- ()]", "_", base).strip(" .") or "file"
    if len(base) > NAME_MAX:
        stem, dot, ext = base.rpartition(".")
        base = (stem[: NAME_MAX - len(ext) - 1] + "." + ext) if dot else base[:NAME_MAX]
    return base


def build_path(content_type: str, event_id: int | None = None) -> str:
    """The server alone chooses the storage path; the client never supplies one."""
    ext = TYPES[content_type][2]
    name = f"{uuid.uuid4().hex}.{ext}"
    return f"events/{event_id}/{name}" if event_id else f"media/{timezone.now():%Y}/{name}"


def validate_sign_payload(data) -> tuple[dict, dict]:
    """Return (clean, errors). errors maps field -> message; empty means valid."""
    errors: dict[str, str] = {}
    if not isinstance(data, dict):
        return {}, {"body": "Send a JSON object."}

    def text(field, limit, required=False):
        v = data.get(field, "")
        if v is None:
            v = ""
        if not isinstance(v, str):
            errors[field] = "Must be text."
            return ""
        v = clean_text(v)
        if required and not v:
            errors[field] = "Required."
        elif len(v) > limit:
            errors[field] = f"At most {limit} characters."
        return v

    filename = text("filename", 255, required=True)
    caption, alt = text("caption", CAPTION_MAX), text("alt_text", ALT_MAX)
    content_type = data.get("content_type")
    kind = None
    if not isinstance(content_type, str) or content_type.lower() not in TYPES:
        errors["content_type"] = "Only JPG, PNG, WebP, GIF, AVIF, MP4 and WebM are allowed."
    else:
        content_type = content_type.lower()
        kind, exts, _ = TYPES[content_type]
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if "filename" not in errors and ext not in exts:
            errors["filename"] = "The file extension does not match its type."
    size = data.get("size")
    if isinstance(size, bool) or not isinstance(size, int):
        errors["size"] = "Must be a whole number of bytes."
    elif size <= 0:
        errors["size"] = "The file is empty."
    elif kind and size > max_bytes(kind):
        errors["size"] = f"Too large (photos 10 MB, videos {settings.MEDIA_VIDEO_MAX_MIB} MB)."
    category = data.get("category", "team") or "team"
    if category not in CATEGORIES:
        errors["category"] = "Unknown group."
    elif category in ("prof", "cover") and kind == "video":
        errors["content_type"] = "A profile picture must be a photo." if category == "prof" else "An event cover must be a photo."
    elif category == "site" and kind == "video" and isinstance(size, int) and not isinstance(size, bool) and size > SITE_VIDEO_MAX:
        errors["size"] = "A background clip must be 8 MB or smaller (about 5 seconds)."
    event_id = data.get("event_id")
    if event_id in ("", None):
        event_id = None
    elif isinstance(event_id, bool) or not isinstance(event_id, int) or not 0 < event_id < 2**62:
        errors["event_id"] = "Must be an event id."
    link, link_err = clean_link(data.get("link_url"))
    if link_err:
        errors["link_url"] = link_err
    elif link and kind != "image":
        errors["link_url"] = "Only a photo can carry a video link."
    if errors:
        return {}, errors
    return {
        "kind": kind, "content_type": content_type, "size_bytes": size, "category": category,
        "event_id": event_id, "caption": caption, "alt_text": alt if kind == "image" else "", "link_url": link,
        "original_name": sanitize_filename(filename),
    }, {}
