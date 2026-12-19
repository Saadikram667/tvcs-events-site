"""JSON endpoints under /api/v1/team/ (staff only: society.manage_team). The public Our Team page is not an API:
society.views.index renders it from the same table, so a saved change shows on the next page load."""
from django.db import transaction
from django.db.models import Max
from django.http import JsonResponse
from django.utils.text import slugify
from django.views.decorators.http import require_http_methods

from . import media_rules as rules
from . import storage
from .media_views import _audit, _body, _err
from .models import MediaAsset, TeamGroup, TeamMember
from .permissions import require_team

NAME_MAX, ROLE_MAX, BIO_MAX, POSITION_MAX = 80, 80, 300, 9999
LABEL_MAX, INTRO_MAX, MAX_GROUPS = 60, 200, 30


def photo_url(m: TeamMember) -> str:
    return storage.public_url(m.photo.storage_path) if m.photo_id and m.photo.status == "ready" else ""


def _item(m: TeamMember) -> dict:
    return {"id": m.id, "group": m.group, "name": m.name, "role": m.role, "bio": m.bio, "position": m.position,
            "published": m.published, "photo_id": m.photo_id, "photo_url": photo_url(m), "avatar": m.avatar}


def _clean(data, partial: bool):
    """(fields to save, errors). On create every required field must be present; on PATCH only those sent are read."""
    if not isinstance(data, dict):
        return {}, {"body": "Send a JSON object."}
    out, errors = {}, {}

    def text(field, limit, required=False):
        if field not in data:
            if required and not partial:
                errors[field] = "Required."
            return
        v = data[field]
        if not isinstance(v, str):
            errors[field] = "Must be text."
            return
        v = rules.clean_text(v)
        if required and not v:
            errors[field] = "Required."
        elif len(v) > limit:
            errors[field] = f"At most {limit} characters."
        else:
            out[field] = v

    text("name", NAME_MAX, required=True)
    text("role", ROLE_MAX)
    text("bio", BIO_MAX)
    if "group" in data or not partial:
        if isinstance(data.get("group"), str) and TeamGroup.objects.filter(key=data["group"]).exists():
            out["group"] = data["group"]
        else:
            errors["group"] = "Choose a group."
    if "position" in data:
        p = data["position"]
        if isinstance(p, bool) or not isinstance(p, int) or not 0 <= p <= POSITION_MAX:
            errors["position"] = f"A whole number from 0 to {POSITION_MAX}."
        else:
            out["position"] = p
    if "published" in data:
        if isinstance(data["published"], bool):
            out["published"] = data["published"]
        else:
            errors["published"] = "Must be true or false."
    if "avatar" in data:
        if data["avatar"] in ("", "male", "female"):
            out["avatar"] = data["avatar"]
        else:
            errors["avatar"] = "Choose male, female or leave it empty."
    if "photo_id" in data:
        pid = data["photo_id"]
        if pid is None:
            out["photo"] = None
        else:
            asset = None
            if isinstance(pid, int) and not isinstance(pid, bool) and 0 < pid < 2**62:
                asset = MediaAsset.objects.filter(pk=pid, status="ready", kind="image", category="prof").first()
            if asset is None:
                errors["photo_id"] = "Upload the picture again."
            else:
                out["photo"] = asset
    return out, errors


def _discard(asset: MediaAsset | None) -> None:
    """Remove a profile photo nobody uses any more; the MediaAsset pre_delete receiver deletes the stored file."""
    if asset is not None and asset.category == "prof" and not TeamMember.objects.filter(photo=asset).exists():
        asset.delete()


def _invalid(errors):
    return _err(400, "invalid", "Please fix the highlighted fields.", fields=errors)


@require_http_methods(["GET", "POST"])
@require_team
def collection(request):
    if request.method == "GET":
        groups = list(TeamGroup.objects.all())  # ordered by (position, id)
        order = {g.key: i for i, g in enumerate(groups)}
        rows = sorted(TeamMember.objects.select_related("photo"), key=lambda m: (order.get(m.group, len(order)), m.position, m.id))
        counts = {}
        for m in rows:
            counts[m.group] = counts.get(m.group, 0) + 1
        resp = JsonResponse({"items": [_item(m) for m in rows],
                             "groups": [_group(g, counts.get(g.key, 0)) for g in groups]})
        resp["Cache-Control"] = "private, no-store"
        return resp
    fields, errors = _clean(_body(request), partial=False)
    if errors:
        return _invalid(errors)
    if "position" not in fields:  # new people go to the end of their group
        last = TeamMember.objects.filter(group=fields["group"]).aggregate(m=Max("position"))["m"]
        fields["position"] = 0 if last is None else min(last + 1, POSITION_MAX)
    m = TeamMember.objects.create(**fields)
    _audit(request, "team.create", m.pk, name=m.name)
    return JsonResponse(_item(m), status=201)


@require_http_methods(["PATCH", "DELETE"])
@require_team
def member(request, pk):
    m = TeamMember.objects.select_related("photo").filter(pk=pk).first() if pk < 2**62 else None
    if m is None:
        return _err(404, "not_found", "Unknown team member.")
    old = m.photo
    if request.method == "DELETE":
        m.delete()
        _discard(old)
        _audit(request, "team.delete", pk, name=m.name)
        return JsonResponse({"deleted": pk})
    fields, errors = _clean(_body(request), partial=True)
    if errors:
        return _invalid(errors)
    for k, v in fields.items():
        setattr(m, k, v)
    m.save()
    if old is not None and m.photo_id != old.id:
        _discard(old)
    _audit(request, "team.update", pk, fields=sorted(fields))
    return JsonResponse(_item(m))


# ------------------------------------------------------------------ groups (the headings on the page, and their order)
def _group(g: TeamGroup, count: int) -> dict:
    return {"id": g.key, "pk": g.pk, "label": g.label, "intro": g.intro, "position": g.position,
            "builtin": g.key in TeamGroup.BUILTIN, "count": count}


def _group_fields(data, partial: bool):
    if not isinstance(data, dict):
        return {}, {"body": "Send a JSON object."}
    out, errors = {}, {}
    for field, limit, required in (("label", LABEL_MAX, True), ("intro", INTRO_MAX, False)):
        if field not in data:
            if required and not partial:
                errors[field] = "Required."
            continue
        v = rules.clean_text(data[field]) if isinstance(data[field], str) else None
        if v is None:
            errors[field] = "Must be text."
        elif required and not v:
            errors[field] = "Required."
        elif len(v) > limit:
            errors[field] = f"At most {limit} characters."
        else:
            out[field] = v
    return out, errors


def _new_key(label: str) -> str:
    base = (slugify(label)[:20] or "group")
    key, n = base, 1
    while TeamGroup.objects.filter(key=key).exists():
        n += 1
        key = f"{base}-{n}"
    return key


@require_http_methods(["POST"])
@require_team
def groups(request):
    """Add a group: it goes to the end of the page."""
    fields, errors = _group_fields(_body(request), partial=False)
    if errors:
        return _invalid(errors)
    if TeamGroup.objects.count() >= MAX_GROUPS:
        return _err(400, "limit", f"At most {MAX_GROUPS} groups.")
    last = TeamGroup.objects.aggregate(m=Max("position"))["m"]
    g = TeamGroup.objects.create(key=_new_key(fields["label"]), position=0 if last is None else last + 1, **fields)
    _audit(request, "team.group.create", g.pk, label=g.label)
    return JsonResponse(_group(g, 0), status=201)


@require_http_methods(["PATCH", "DELETE"])
@require_team
def group(request, pk):
    g = TeamGroup.objects.filter(pk=pk).first() if pk < 2**62 else None
    if g is None:
        return _err(404, "not_found", "Unknown group.")
    if request.method == "DELETE":
        if g.key in TeamGroup.BUILTIN:
            return _err(400, "builtin", "The four original groups cannot be deleted. Hide their members instead.")
        if TeamMember.objects.filter(group=g.key).exists():
            return _err(409, "not_empty", "Move or remove the people in this group first.")
        g.delete()
        _audit(request, "team.group.delete", pk, label=g.label)
        return JsonResponse({"deleted": pk})
    fields, errors = _group_fields(_body(request), partial=True)
    if errors:
        return _invalid(errors)
    for k, v in fields.items():
        setattr(g, k, v)
    g.save()
    _audit(request, "team.group.update", pk, fields=sorted(fields))
    return JsonResponse(_group(g, TeamMember.objects.filter(group=g.key).count()))


@require_http_methods(["POST"])
@require_team
def group_order(request):
    """Set the order of every group at once: {"ids": [pk, pk, ...]} lists all groups, first on the page first."""
    data = _body(request)
    ids = data.get("ids") if isinstance(data, dict) else None
    existing = set(TeamGroup.objects.values_list("pk", flat=True))
    if not isinstance(ids, list) or any(isinstance(i, bool) or not isinstance(i, int) for i in ids) or sorted(ids) != sorted(existing):
        return _err(400, "invalid", "Send every group once.")
    with transaction.atomic():
        for pos, pk in enumerate(ids):
            TeamGroup.objects.filter(pk=pk).update(position=pos)
    _audit(request, "team.group.order", 0, count=len(ids))
    return JsonResponse({"ok": True})
