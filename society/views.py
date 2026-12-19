import logging

from django.db import DatabaseError
from django.http import JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.views.decorators.http import require_safe

from . import site_views, storage
from .models import SiteMedia, TeamMember
from .team_views import photo_url

log = logging.getLogger(__name__)


def team_groups() -> dict[str, list[dict]]:
    """Published members per group, ready for templates/partials/society.html. A group with nobody in it stays
    empty and the template shows its [placeholder] cards. If the table cannot be read the page still loads."""
    groups: dict[str, list[dict]] = {k: [] for k, _ in TeamMember.GROUPS}
    try:
        for m in TeamMember.objects.filter(published=True).select_related("photo"):
            cards = groups[m.group]
            cards.append({
                "name": m.name, "role": m.role, "bio": m.bio, "photo_url": photo_url(m), "avatar": m.avatar,
                "initials": "".join(w[0] for w in m.name.split()[:2]).upper(),
                "delay": len(cards) % 4 * 100,  # the reveal stagger the prototype uses: 0, 100, 200, 300
            })
    except DatabaseError:
        log.exception("Could not load the team members; showing the placeholders")
        return {k: [] for k in groups}
    return groups


@require_safe
def team_public(request):
    """Public Our Team data for the page: published members per group, in display order."""
    groups = team_groups()
    resp = JsonResponse({"groups": [{"id": k, "label": label, "members": [
        {k2: v for k2, v in c.items() if k2 != "delay"} for c in groups[k]]} for k, label in TeamMember.GROUPS]})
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
    for cards in team.values():
        for c in cards:  # the chosen illustrated avatar goes through the photo slot; an uploaded photo still wins
            if c["avatar"] in ("male", "female") and not c["photo_url"]:
                c["photo_url"] = static(f"img/avatar-{c['avatar']}.svg")
    return render(request, "index.html", {"team": team, "team_campus": team_campus_url()})
