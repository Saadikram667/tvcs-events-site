"""Site-wide media and contact details.

GET  /api/v1/site/         public: the picture or clip behind each home panel, the team-page campus photo, and the
                           contact details that are really filled in (never a [placeholder]).
GET  /api/v1/site/staff/   staff (society.manage_content): the same four spots with asset ids, for the admin screen.
PUT  /api/v1/site/staff/   {"key": "panel_past", "asset_id": 12 | null, "focus_x": 0-100, "focus_y": 0-100} sets or clears one spot.
Errors use the events shape {"error": {"code", "message"}}."""
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods, require_safe

from . import storage
from .content import contacts
from .media_views import _audit, _body, PUBLIC_CACHE
from .models import MediaAsset, SiteMedia
from .permissions import require_content

PANELS = {"panel_past": "past", "panel_team": "team", "panel_memories": "memories"}
KEYS = [k for k, _ in SiteMedia.KEYS]


def _err(status, code, message, **extra):
    return JsonResponse({"error": {"code": code, "message": message, **extra}}, status=status)


def _rows():
    return {r.key: r for r in SiteMedia.objects.select_related("asset")}


def _ready(row):
    return row if row is not None and row.asset_id and row.asset.status == "ready" else None


def _panel(row):
    row = _ready(row)
    if row is None:
        return None
    return {"kind": row.asset.kind, "url": storage.public_url(row.asset.storage_path), "focus_x": row.focus_x, "focus_y": row.focus_y}


@require_safe
def public(request):
    rows = _rows()
    campus = _ready(rows.get("team_campus"))
    resp = JsonResponse({
        "panels": {name: _panel(rows.get(key)) for key, name in PANELS.items()},
        "team_campus": {"url": storage.public_url(campus.asset.storage_path)} if campus else None,
        "contacts": contacts(),
    })
    resp["Cache-Control"] = PUBLIC_CACHE
    return resp


def _listing():
    rows = _rows()
    out = {}
    for key in KEYS:
        row = _ready(rows.get(key))
        out[key] = None if row is None else {"asset_id": row.asset_id, "kind": row.asset.kind, "url": storage.public_url(row.asset.storage_path),
                                              "focus_x": row.focus_x, "focus_y": row.focus_y, "updated_at": row.updated_at.isoformat()}
    return {"items": out}


def _focus(data, field):
    v = data.get(field)
    return (None, True) if v is None else ((v, True) if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 100 else (None, False))


@require_http_methods(["GET", "PUT"])
@require_content
def staff(request):
    if request.method == "GET":
        resp = JsonResponse(_listing())
        resp["Cache-Control"] = "private, no-store"
        return resp
    data = _body(request)
    if not isinstance(data, dict) or data.get("key") not in KEYS or "asset_id" not in data:
        return _err(400, "validation", "Send {\"key\": one of " + ", ".join(KEYS) + ", \"asset_id\": a number or null}.")
    key, aid = data["key"], data["asset_id"]
    fx, ok_x = _focus(data, "focus_x")
    fy, ok_y = _focus(data, "focus_y")
    if not (ok_x and ok_y):
        return _err(400, "validation", "focus_x and focus_y must be whole numbers from 0 to 100.")
    asset = None
    if aid is not None:
        if isinstance(aid, bool) or not isinstance(aid, int) or not 0 < aid < 2**62:
            return _err(400, "validation", "asset_id must be a number or null.")
        asset = MediaAsset.objects.filter(pk=aid, status="ready", category="site").first()
        if asset is None or (key == "team_campus" and asset.kind != "image"):
            return _err(400, "validation", "Upload the file again: it must be a finished upload in the Site media group"
                        + (" and a photo." if key == "team_campus" else "."))
    with transaction.atomic():
        row, _ = SiteMedia.objects.select_for_update().get_or_create(key=key)
        old = row.asset
        row.asset = asset
        if fx is not None:
            row.focus_x = fx
        if fy is not None:
            row.focus_y = fy
        row.save()
        if old is not None and (asset is None or old.pk != asset.pk):
            old = MediaAsset.objects.filter(pk=old.pk, category="site").first()
            if old is not None and not SiteMedia.objects.filter(asset=old).exists():
                old.delete()  # the MediaAsset pre_delete receiver deletes the stored file
    _audit(request, "site_media.set", key, asset_id=aid)
    return JsonResponse(_listing())
