"""JSON endpoint /api/v1/content/ (staff only: society.manage_content). GET lists every editable piece of wording with
its saved value; PATCH saves some of them. The public pages are not an API: society.views.index renders them, reading
the same table through society.content.Texts, so a saved change shows on the next page load."""
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .content import FIELDS, SECTIONS, clean
from .media_views import _audit, _body, _err
from .models import SiteText
from .permissions import require_content


def _listing() -> dict:
    saved = dict(SiteText.objects.values_list("key", "value"))
    return {"sections": [
        {"id": sid, "title": title, "where": where,
         "fields": [{"key": f.key, "label": f.label, "kind": f.kind, "limit": f.limit, "default": f.default,
                     "value": saved.get(f.key, "")} for f in fields]}
        for sid, title, where, fields in SECTIONS]}


@require_http_methods(["GET", "PATCH"])
@require_content
def content(request):
    if request.method == "GET":
        resp = JsonResponse(_listing())
        resp["Cache-Control"] = "private, no-store"
        return resp
    data = _body(request)
    values = data.get("values") if isinstance(data, dict) else None
    if not isinstance(values, dict) or not values:
        return _err(400, "invalid", "Send the changed values as {\"values\": {...}}.")
    clean_values, errors = {}, {}
    for key, raw in values.items():
        field = FIELDS.get(key)
        if field is None:
            errors[str(key)[:60]] = "Unknown field."
        elif not isinstance(raw, str):
            errors[key] = "Must be text."
        else:
            value, problem = clean(field, raw)
            if problem:
                errors[key] = problem
            else:
                clean_values[key] = value
    if errors:
        return _err(400, "invalid", "Please fix the highlighted fields.", fields=errors)
    with transaction.atomic():
        for key, value in clean_values.items():
            if value:
                SiteText.objects.update_or_create(key=key, defaults={"value": value})
            else:  # an empty value puts the placeholder back
                SiteText.objects.filter(key=key).delete()
    _audit(request, "content.update", 0, fields=sorted(clean_values))
    return JsonResponse(_listing())
