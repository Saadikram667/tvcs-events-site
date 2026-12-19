"""JSON endpoints under /api/v1/media/. Staff authorisation: society.permissions.require_staff."""
import json
import logging

from django.apps import apps
from django.conf import settings
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from staff.inputs import clamp_int, parse_int

from . import media_rules as rules
from . import storage
from .models import MediaAsset
from .permissions import require_staff

log = logging.getLogger(__name__)
MAX_BODY = 16 * 1024
PUBLIC_CACHE = "public, max-age=60, s-maxage=60, stale-while-revalidate=300"


def _err(status, code, message, **extra):
    return JsonResponse({"error": code, "message": message, **extra}, status=status)


def _body(request):
    if len(request.body) > MAX_BODY:
        return None
    try:
        return json.loads(request.body or b"{}")
    except (ValueError, RecursionError):  # deeply nested arrays raise RecursionError
        return None


MAX_PENDING_PER_USER = 20  # signed-but-unfinished uploads (SEC-15): each could be a 150 MiB object


def _audit(request, action, obj, **detail):
    """Staff media actions go to the events audit log when that app is installed, and always to the log."""
    log.info("%s user=%s object=%s %s", action, request.user.pk, obj, detail or "")
    try:
        from events import services as svc
        from staff.ratelimit import client_ip

        svc.audit(request.user, action, obj, detail, client_ip(request))
    except Exception:  # noqa: BLE001 - auditing must not break an upload
        log.exception("media audit write failed")


def _event_exists(event_id: int) -> bool:
    try:
        return apps.get_model("events", "Event").objects.filter(pk=event_id).exists()
    except LookupError:  # events.Event not built yet: refuse rather than guess
        return False


def _public_item(a: MediaAsset) -> dict:
    return {"id": a.id, "kind": a.kind, "category": a.category, "caption": a.caption, "alt_text": a.alt_text, "link_url": a.link_url,
            "content_type": a.content_type, "event_id": a.event_id, "created_at": a.created_at.isoformat(),
            "url": storage.public_url(a.storage_path)}


def _filtered(request, qs):
    p = request.GET
    if p.get("category") in rules.CATEGORIES:
        qs = qs.filter(category=p["category"])
    if p.get("kind") in ("image", "video"):
        qs = qs.filter(kind=p["kind"])
    ev = p.get("event")
    if ev == "none":
        qs = qs.filter(event_id__isnull=True)
    elif parse_int(ev, None, 0, 10**12) is not None:
        qs = qs.filter(event_id=int(ev))
    limit, offset = clamp_int(p.get("limit", 100), 100, 1, 200), clamp_int(p.get("offset", 0), 0, 0, 100_000)
    return qs[offset:offset + limit]


@require_safe
def public_list(request):
    # Unpublished events stay private; profile photos, event covers and site media show only where they are used, never in the gallery.
    visible = (MediaAsset.objects.filter(status="ready").exclude(category__in=["prof", "cover", "site"])
               .filter(Q(event__isnull=True) | Q(event__published=True)))
    items = [_public_item(a) for a in _filtered(request, visible)]
    resp = JsonResponse({"items": items})
    resp["Cache-Control"] = PUBLIC_CACHE
    return resp


@require_safe
@require_staff
def staff_list(request):
    items = [{**_public_item(a), "status": a.status, "original_name": a.original_name,
              "size_bytes": a.size_bytes, "uploaded_by": a.uploaded_by_id}
             for a in _filtered(request, MediaAsset.objects.all())]
    resp = JsonResponse({"items": items})
    resp["Cache-Control"] = "private, no-store"
    return resp


@require_POST
@require_staff
def sign(request):
    data = _body(request)
    clean, errors = rules.validate_sign_payload(data)
    if not errors and clean["event_id"] and not _event_exists(clean["event_id"]):
        errors["event_id"] = "That event does not exist."
    if errors:
        return _err(400, "invalid", next(iter(errors.values())), fields=errors)
    if MediaAsset.objects.filter(uploaded_by=request.user, status="pending").count() >= MAX_PENDING_PER_USER:
        return _err(429, "too_many_pending", "Finish or wait for your earlier uploads before starting more.")
    path = rules.build_path(clean["content_type"], clean["event_id"])
    asset = MediaAsset.objects.create(storage_path=path, uploaded_by=request.user, **clean)
    try:
        signed = storage.get_client().create_signed_upload_url(settings.SUPABASE_MEDIA_BUCKET, path)
    except storage.StorageError:
        log.exception("Signing upload failed")
        asset._storage_deleted = True  # nothing was uploaded yet
        asset.delete()
        return _err(502, "storage_unavailable", "Storage is unavailable. Try again shortly.")
    _audit(request, "media.sign", asset.id, size=asset.size_bytes, content_type=asset.content_type)
    return JsonResponse({
        "asset_id": asset.id, "bucket": settings.SUPABASE_MEDIA_BUCKET, "path": path, "token": signed["token"],
        "endpoint": storage.tus_endpoint(), "chunk_size": storage.CHUNK_SIZE,
        "apikey": settings.SUPABASE_ANON_KEY or None,
    }, status=201)


@require_POST
@require_staff
def complete(request):
    data = _body(request)
    aid = data.get("asset_id") if isinstance(data, dict) else None
    if isinstance(aid, bool) or not isinstance(aid, int) or not 0 < aid < 2**62:
        return _err(400, "invalid", "asset_id is required.")
    asset = MediaAsset.objects.filter(pk=aid).first()
    if asset is None:
        return _err(404, "not_found", "Unknown upload.")
    if asset.status == "ready":
        return JsonResponse(_public_item(asset))
    try:
        info = storage.get_client().object_info(settings.SUPABASE_MEDIA_BUCKET, asset.storage_path)
    except storage.StorageError:
        log.exception("Verifying upload failed")
        return _err(502, "storage_unavailable", "Could not verify the upload. Try again.")
    if info is None:
        return _err(409, "not_uploaded", "The file has not finished uploading.")
    if info["size"] != asset.size_bytes or info["content_type"] != asset.content_type:
        try:  # what arrived is not what was authorised: remove it and the row
            storage.get_client().delete_object(settings.SUPABASE_MEDIA_BUCKET, asset.storage_path)
        except storage.StorageError:
            log.exception("Could not remove mismatching upload %s", asset.storage_path)
        asset._storage_deleted = True
        asset.delete()
        return _err(422, "mismatch", "The uploaded file did not match what was declared and was removed.")
    asset.status = "ready"
    asset.save(update_fields=["status"])
    _audit(request, "media.complete", asset.id)
    return JsonResponse(_public_item(asset))


GALLERY = ("team", "bts", "prep")  # the groups an organiser edits by hand; prof/cover/site media are managed where they are used


@require_http_methods(["PATCH", "DELETE"])
@require_staff
def item(request, pk):
    asset = MediaAsset.objects.filter(pk=pk).first() if pk < 2**62 else None
    if asset is None:
        return _err(404, "not_found", "Unknown file.")
    return _patch(request, asset) if request.method == "PATCH" else _delete(request, asset, pk)


def _patch(request, asset):
    """Edit the title, description and group of an uploaded gallery file. Only the fields sent change."""
    data = _body(request)
    if not isinstance(data, dict):
        return _err(400, "invalid", "Send a JSON object.")
    if asset.category not in GALLERY:
        return _err(400, "not_editable", "Edit this file where it is used (Our Team, an event cover or Site Settings).")
    errors, fields = {}, []
    for name, limit in (("caption", rules.CAPTION_MAX), ("alt_text", rules.ALT_MAX)):
        if name not in data:
            continue
        v = data[name]
        if v is None:
            v = ""
        if not isinstance(v, str):
            errors[name] = "Must be text."
            continue
        v = rules.clean_text(v)
        if len(v) > limit:
            errors[name] = f"At most {limit} characters."
        elif name == "alt_text" and asset.kind != "image":
            errors[name] = "Only photos have a description."
        else:
            setattr(asset, name, v)
            fields.append(name)
    if "link_url" in data:
        link, err = rules.clean_link(data["link_url"])
        if err:
            errors["link_url"] = err
        elif link and asset.kind != "image":
            errors["link_url"] = "Only a photo can carry a video link."
        else:
            asset.link_url = link
            fields.append("link_url")
    if "category" in data:
        if data["category"] not in GALLERY:
            errors["category"] = "Unknown group."
        else:
            asset.category = data["category"]
            fields.append("category")
    if errors:
        return _err(400, "invalid", next(iter(errors.values())), fields=errors)
    if fields:
        asset.save(update_fields=fields)
        _audit(request, "media.update", asset.id, fields=fields)
    return JsonResponse(_public_item(asset))


def _delete(request, asset, pk):
    try:
        storage.get_client().delete_object(settings.SUPABASE_MEDIA_BUCKET, asset.storage_path)
    except storage.StorageError:
        log.exception("Deleting storage object failed")
        return _err(502, "storage_unavailable", "Could not delete the file. Try again.")
    asset._storage_deleted = True
    asset.delete()
    _audit(request, "media.delete", pk, name=asset.original_name)
    return JsonResponse({"deleted": pk})
