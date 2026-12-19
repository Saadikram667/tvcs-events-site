import logging

from django.db import DatabaseError
from django.http import JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.views.decorators.http import require_safe

from . import site_views, storage
from .content import Texts
from .models import SiteMedia, TeamGroup, TeamMember
from .team_views import photo_url

log = logging.getLogger(__name__)
DEFAULT_GROUPS = [("chair", "Chairperson"), ("elective", "Elective members"), ("selected", "Selected members"), ("volunteer", "Volunteers")]


def team_groups() -> list[dict]:
    """The Our Team groups in page order, each with its published members, for templates/partials/society.html.
    A built-in group with nobody in it keeps its [placeholder] cards; an empty group you added is left out of the page.
    If a table cannot be read the page still loads, with the four original groups empty."""
    fallback = [(k, label) for k, label in DEFAULT_GROUPS]
    texts = Texts()
    try:
        rows = [(g.key, g.label, g.intro) for g in TeamGroup.objects.all()] or [(k, lbl, "") for k, lbl in fallback]
        members: dict[str, list[dict]] = {k: [] for k, _, _ in rows}
        for m in TeamMember.objects.filter(published=True).select_related("photo"):
            cards = members.get(m.group)
            if cards is None:
                continue
            cards.append({
                "name": m.name, "role": m.role, "bio": m.bio, "photo_url": photo_url(m), "avatar": m.avatar,
                "initials": "".join(w[0] for w in m.name.split()[:2]).upper(),
                "delay": len(cards) % 4 * 100,  # the reveal stagger the prototype uses: 0, 100, 200, 300
            })
    except DatabaseError:
        log.exception("Could not load the team members; showing the placeholders")
        rows = [(k, lbl, "") for k, lbl in fallback]
        members = {k: [] for k, _ in fallback}
    out = []
    for key, label, intro in rows:
        builtin = key in TeamGroup.BUILTIN
        out.append({
            "key": key, "label": label, "builtin": builtin, "members": members[key],
            "anchor": ("soc-volunteers" if key == "volunteer" else f"soc-{key}") if builtin else f"soc-g-{key}",
            "intro": texts[f"team_{key}_intro"] if builtin else intro,
            "noun": "volunteer" if key == "volunteer" else "member",
        })
    return out


@require_safe
def team_public(request):
    """Public Our Team data for the page: published members per group, in display order."""
    resp = JsonResponse({"groups": [{"id": g["key"], "label": g["label"], "members": [
        {k: v for k, v in c.items() if k != "delay"} for c in g["members"]]} for g in team_groups()]})
    resp["Cache-Control"] = "public, max-age=60, s-maxage=60"
    return resp


def team_campus_url() -> str:
    """The shared campus photo behind every team card (admin: Site media > team_campus), or '' when none is set."""
    try:
        row = site_views._ready(SiteMedia.objects.select_related("asset").filter(key="team_campus").first())
    except DatabaseError:
        log.exception("Could not load the team campus photo; the cards use the gradient")
        return ""
    return storage.public_url(row.asset.storage_path) if row else ""


@require_safe
def index(request):
    """The one page shell. Views are switched in the browser by the hash route (#home, #event-3 ...)."""
    team = team_groups()
    for g in team:
        for c in g["members"]:  # the chosen illustrated avatar goes through the photo slot; an uploaded photo still wins
            if c["avatar"] in ("male", "female") and not c["photo_url"]:
                c["photo_url"] = static(f"img/avatar-{c['avatar']}.svg")
    return render(request, "index.html", {"team": team, "team_campus": team_campus_url()})
