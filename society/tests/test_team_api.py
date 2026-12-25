"""Team members: the staff API, the permission gate, profile-photo lifecycle and the public Our Team page."""
import json
import uuid

import pytest
from django.contrib.auth.models import Group, Permission, User

from society.models import MediaAsset, TeamMember

URL = "/api/v1/team/"
SIGN = "/api/v1/media/sign/"
LIST = "/api/v1/media/"


@pytest.fixture
def team_staff(client, db):
    u = User.objects.create_user("teamer", password="x", is_staff=True)
    u.user_permissions.add(Permission.objects.get(codename="manage_team"))
    client.force_login(u)
    return u


def call(client, method, url, body=None):
    return getattr(client, method)(url, data=json.dumps(body) if body is not None else None, content_type="application/json")


def photo(*, status="ready", kind="image", category="prof"):
    return MediaAsset.objects.create(
        kind=kind, category=category, storage_path=f"media/2026/{uuid.uuid4().hex}.png", original_name="a.png",
        content_type="image/png" if kind == "image" else "video/mp4", size_bytes=10, status=status)


def make(group="elective", name="Ayesha Khan", **kw):
    return TeamMember.objects.create(group=group, name=name, **kw)


# ------------------------------------------------------------------ the gate
def test_anonymous_gets_401_everywhere(client, db):
    m = make()
    assert client.get(URL).status_code == 401
    assert call(client, "post", URL, {"name": "x", "group": "chair"}).status_code == 401
    assert call(client, "patch", f"{URL}{m.pk}/", {"name": "y"}).status_code == 401
    assert client.delete(f"{URL}{m.pk}/").status_code == 401
    assert TeamMember.objects.get(pk=m.pk).name == "Ayesha Khan"


def test_staff_without_team_permission_gets_403(client, staff):  # `staff` holds manage_media only
    m = make()
    assert client.get(URL).status_code == 403
    assert call(client, "post", URL, {"name": "x", "group": "chair"}).status_code == 403
    assert call(client, "patch", f"{URL}{m.pk}/", {"name": "y"}).status_code == 403
    assert client.delete(f"{URL}{m.pk}/").status_code == 403
    assert TeamMember.objects.count() == 1


def test_admin_and_organiser_roles_hold_both_permissions_and_volunteers_neither(db):
    for role in ("Admin", "Organiser"):
        have = set(Group.objects.get(name=role).permissions.filter(content_type__app_label="society").values_list("codename", flat=True))
        assert {"manage_media", "manage_team"} <= have
    assert not Group.objects.get(name="Check-in volunteer").permissions.filter(content_type__app_label="society").exists()


# ------------------------------------------------------------------ create / list / update / delete
def test_create_list_order_and_default_position(client, team_staff):
    r = call(client, "post", URL, {"group": "volunteer", "name": "  Zed  ", "role": "Registration desk", "bio": "Checks IDs."})
    assert r.status_code == 201 and r.json()["name"] == "Zed" and r.json()["position"] == 0
    assert call(client, "post", URL, {"group": "volunteer", "name": "Yara"}).json()["position"] == 1  # end of its group
    call(client, "post", URL, {"group": "chair", "name": "Boss"})
    call(client, "post", URL, {"group": "selected", "name": "Sel"})
    call(client, "post", URL, {"group": "elective", "name": "Ele"})
    body = client.get(URL).json()
    assert [i["name"] for i in body["items"]] == ["Boss", "Ele", "Sel", "Zed", "Yara"]  # page order, then position
    assert [g["id"] for g in body["groups"]] == ["chair", "elective", "selected", "volunteer"]
    assert client.get(URL)["Cache-Control"] == "private, no-store"


@pytest.mark.parametrize("payload, field", [
    ({"group": "chair"}, "name"),
    ({"group": "chair", "name": "   "}, "name"),
    ({"group": "chair", "name": 5}, "name"),
    ({"group": "chair", "name": "x" * 81}, "name"),
    ({"group": "chair", "name": "x", "role": "r" * 81}, "role"),
    ({"group": "chair", "name": "x", "bio": "b" * 301}, "bio"),
    ({"name": "x"}, "group"),
    ({"group": "boss", "name": "x"}, "group"),
    ({"group": ["chair"], "name": "x"}, "group"),
    ({"group": "chair", "name": "x", "position": -1}, "position"),
    ({"group": "chair", "name": "x", "position": True}, "position"),
    ({"group": "chair", "name": "x", "position": "1"}, "position"),
    ({"group": "chair", "name": "x", "published": "yes"}, "published"),
    ({"group": "chair", "name": "x", "photo_id": 987654}, "photo_id"),
    ({"group": "chair", "name": "x", "photo_id": True}, "photo_id"),
])
def test_create_validation(client, team_staff, payload, field):
    r = call(client, "post", URL, payload)
    assert r.status_code == 400 and field in r.json()["fields"]
    assert TeamMember.objects.count() == 0


def test_create_rejects_non_object_body_and_strips_control_characters(client, team_staff):
    assert call(client, "post", URL, [1, 2]).status_code == 400
    r = call(client, "post", URL, {"group": "chair", "name": "A‮B\x00C"})
    assert r.status_code == 201 and r.json()["name"] == "ABC"


def test_patch_changes_only_what_was_sent(client, team_staff):
    m = make(role="Design", bio="Old", position=3)
    r = call(client, "patch", f"{URL}{m.pk}/", {"bio": "New", "published": False})
    assert r.status_code == 200
    m.refresh_from_db()
    assert (m.name, m.role, m.bio, m.position, m.published) == ("Ayesha Khan", "Design", "New", 3, False)
    assert call(client, "patch", f"{URL}{m.pk}/", {"name": ""}).status_code == 400
    assert call(client, "patch", f"{URL}999999/", {"name": "x"}).status_code == 404
    assert call(client, "patch", f"{URL}{2**70}/", {"name": "x"}).status_code == 404


def test_delete(client, team_staff):
    m = make()
    assert client.delete(f"{URL}{m.pk}/").json() == {"deleted": m.pk}
    assert client.delete(f"{URL}{m.pk}/").status_code == 404
    assert TeamMember.objects.count() == 0


# ------------------------------------------------------------------ profile photos
def test_photo_must_be_a_ready_profile_image(client, team_staff):
    m = make()
    for bad in (photo(status="pending"), photo(kind="video"), photo(category="team")):
        r = call(client, "patch", f"{URL}{m.pk}/", {"photo_id": bad.pk})
        assert r.status_code == 400 and "photo_id" in r.json()["fields"]
    good = photo()
    r = call(client, "patch", f"{URL}{m.pk}/", {"photo_id": good.pk})
    assert r.status_code == 200 and r.json()["photo_id"] == good.pk and r.json()["photo_url"].endswith(good.storage_path)


def test_replacing_or_removing_a_photo_deletes_the_old_file(client, team_staff, fake_storage, django_capture_on_commit_callbacks):
    a, b = photo(), photo()
    m = make(photo=a)
    with django_capture_on_commit_callbacks(execute=True):
        assert call(client, "patch", f"{URL}{m.pk}/", {"photo_id": b.pk}).status_code == 200
    assert not MediaAsset.objects.filter(pk=a.pk).exists() and MediaAsset.objects.filter(pk=b.pk).exists()
    assert [p for _, p in fake_storage.deleted] == [a.storage_path]
    with django_capture_on_commit_callbacks(execute=True):
        assert call(client, "patch", f"{URL}{m.pk}/", {"photo_id": None}).json()["photo_url"] == ""
    assert not MediaAsset.objects.filter(pk=b.pk).exists()


def test_saving_the_same_photo_keeps_it(client, team_staff):
    a = photo()
    m = make(photo=a)
    call(client, "patch", f"{URL}{m.pk}/", {"photo_id": a.pk, "role": "Lead"})
    assert MediaAsset.objects.filter(pk=a.pk).exists()


def test_deleting_a_member_deletes_their_photo_but_not_a_shared_one(client, team_staff, fake_storage, django_capture_on_commit_callbacks):
    own, shared = photo(), photo()
    m1, m2, m3 = make(photo=own), make(name="B", photo=shared), make(name="C", photo=shared)
    with django_capture_on_commit_callbacks(execute=True):
        client.delete(f"{URL}{m1.pk}/")
        client.delete(f"{URL}{m2.pk}/")
    assert not MediaAsset.objects.filter(pk=own.pk).exists()
    assert MediaAsset.objects.filter(pk=shared.pk).exists()  # m3 still uses it
    assert [p for _, p in fake_storage.deleted] == [own.storage_path]
    assert TeamMember.objects.get(pk=m3.pk).photo_id == shared.pk


def test_removing_the_photo_row_from_memories_leaves_the_member_without_a_photo(client, db):
    a = photo()
    m = make(photo=a)
    a._storage_deleted = True  # no storage in this test
    a.delete()
    m.refresh_from_db()
    assert m.photo_id is None


def test_profile_photos_can_be_signed_but_not_as_video_and_stay_out_of_the_public_gallery(client, staff, fake_storage):
    ok = call(client, "post", SIGN, {"filename": "me.png", "content_type": "image/png", "size": 100, "category": "prof"})
    assert ok.status_code == 201
    bad = call(client, "post", SIGN, {"filename": "me.mp4", "content_type": "video/mp4", "size": 100, "category": "prof"})
    assert bad.status_code == 400 and "content_type" in bad.json()["fields"]
    photo()  # a ready profile photo and a ready ordinary photo
    gallery = MediaAsset.objects.create(kind="image", category="team", storage_path="media/2026/g.png", original_name="g.png",
                                        content_type="image/png", size_bytes=1, status="ready")
    client.logout()
    ids = [i["id"] for i in client.get(LIST).json()["items"]]
    assert ids == [gallery.pk]
    assert client.get(LIST + "?category=prof").json()["items"] == []


# ------------------------------------------------------------------ the public page
def section(html, gid):
    start = html.index(f'id="{gid}"')
    ends = [html.index(f'id="{g}"', start + 1) for g in ("soc-elective", "soc-selected", "soc-volunteers", "soc-contact")
            if f'id="{g}"' in html[start + 1:]]
    return html[start:min(ends)]


def test_team_page_shows_placeholders_in_the_requested_order(client, db):
    html = client.get("/").content.decode()
    ids = ["soc-chair", "soc-elective", "soc-selected", "soc-volunteers"]
    assert [html.index(f'id="{i}"') for i in ids] == sorted(html.index(f'id="{i}"') for i in ids)
    for gid, n in zip(ids, (1, 3, 5, 4)):
        assert section(html, gid).count('class="tc"') == n  # the [placeholder] cards, one per planned seat
    assert "Main selected members" not in html and "[NUMBER] members" in html and "[FULL NAME]" in html


def test_team_page_renders_members_escaped_and_hides_unpublished(client, db, settings):
    settings.SUPABASE_URL = "https://abc.supabase.co"
    pic = photo()
    make("chair", "Dr <b>Boss</b>", role="Chair & Lead", bio="Leads <i>everything</i>.", photo=pic)
    make("elective", "Ayesha Khan")
    make("elective", "Bilal Ahmed")
    make("elective", "Hidden Person", published=False)
    make("volunteer", "Zed")
    html = client.get("/").content.decode()
    chair = section(html, "soc-chair")
    assert chair.count('class="tc"') == 1 and "[FULL NAME]" not in chair
    assert "Dr &lt;b&gt;Boss&lt;/b&gt;" in chair and "<b>Boss</b>" not in chair and "Chair &amp; Lead" in chair
    assert "Leads &lt;i&gt;everything&lt;/i&gt;." in chair
    assert 'src="https://abc.supabase.co/storage/v1/object/public/' in chair and pic.storage_path in chair
    elective = section(html, "soc-elective")
    assert elective.count('class="tc"') == 2 and "2 members" in elective and "Hidden Person" not in html
    assert "AK" in elective and "BA" in elective  # initials when there is no photo
    assert "[NUMBER] members" in section(html, "soc-selected")  # nobody added: still the placeholders
    assert "1 volunteer<" in section(html, "soc-volunteers")


def test_team_page_still_loads_if_the_team_table_cannot_be_read(client, db, monkeypatch):
    from django.db import DatabaseError

    from society import views

    def boom(*a, **k):
        raise DatabaseError("down")

    monkeypatch.setattr(views.TeamMember.objects, "filter", boom)
    r = client.get("/")
    assert r.status_code == 200 and "[FULL NAME]" in r.content.decode()


# ------------------------------------------------------------------ groups: add, rename, order, delete
G = URL + "groups/"


def test_the_four_original_groups_exist_in_order(team_staff, client):
    gs = client.get(URL).json()["groups"]
    assert [g["id"] for g in gs] == ["chair", "elective", "selected", "volunteer"]
    assert all(g["builtin"] for g in gs) and [g["position"] for g in gs] == [0, 1, 2, 3]


def test_add_a_group_it_goes_last_and_members_can_join_it(team_staff, client):
    r = call(client, "post", G, {"label": "Alumni Advisors", "intro": "Past leaders who still help."})
    assert r.status_code == 201
    g = r.json()
    assert g["id"] == "alumni-advisors" and g["builtin"] is False and g["position"] == 4
    assert call(client, "post", URL, {"group": g["id"], "name": "Sara Noor"}).status_code == 201
    assert client.get(URL).json()["groups"][-1]["count"] == 1
    assert call(client, "post", G, {"label": "Alumni Advisors"}).json()["id"] == "alumni-advisors-2"  # keys stay unique


def test_group_validation_and_unknown_group_rejected(team_staff, client):
    assert call(client, "post", G, {"label": "  "}).status_code == 400
    assert call(client, "post", G, {"label": "x" * 61}).status_code == 400
    assert call(client, "post", G, {"label": 5}).status_code == 400
    assert call(client, "post", URL, {"group": "nope", "name": "A"}).status_code == 400


def test_reorder_groups_changes_the_public_page_order(team_staff, client):
    new = call(client, "post", G, {"label": "Mentors"}).json()
    make("chair", "Boss")
    make(new["id"], "Mentor One")
    ids = [g["pk"] for g in client.get(URL).json()["groups"]]
    ids.insert(1, ids.pop())  # move Mentors up to second place
    assert call(client, "post", G + "order/", {"ids": ids}).status_code == 200
    assert [g["id"] for g in client.get(URL).json()["groups"]][:3] == ["chair", "mentors", "elective"]
    html = client.get("/").content.decode()
    assert html.index('id="soc-chair"') < html.index('id="soc-g-mentors"') < html.index('id="soc-elective"')
    bad = [{"ids": ids[:-1]}, {"ids": ids + [ids[0]]}, {"ids": ["a"] * len(ids)}, {"ids": [True] * len(ids)}, {"ids": "x"}]
    assert all(call(client, "post", G + "order/", b).status_code == 400 for b in bad)


def test_rename_a_group_and_delete_rules(team_staff, client):
    g = call(client, "post", G, {"label": "Mentors"}).json()
    assert call(client, "patch", f"{G}{g['pk']}/", {"label": "Advisors", "intro": "Hi"}).json()["label"] == "Advisors"
    make(g["id"], "Mentor One")
    assert call(client, "delete", f"{G}{g['pk']}/").status_code == 409  # not empty
    TeamMember.objects.all().delete()
    assert call(client, "delete", f"{G}{g['pk']}/").status_code == 200
    chair = client.get(URL).json()["groups"][0]
    assert call(client, "delete", f"{G}{chair['pk']}/").status_code == 400  # an original group stays
    assert call(client, "patch", f"{G}{chair['pk']}/", {"label": "Head"}).status_code == 200
    assert call(client, "patch", f"{G}999999/", {"label": "x"}).status_code == 404


def test_group_endpoints_need_the_team_permission(client, db):
    u = User.objects.create_user("plain", password="x", is_staff=True)
    client.force_login(u)
    assert call(client, "post", G, {"label": "Mentors"}).status_code == 403
    client.logout()
    assert call(client, "post", G, {"label": "Mentors"}).status_code in (302, 401, 403)


def test_public_page_shows_a_new_group_at_once_and_its_people_when_added(client, db):
    from society.models import TeamGroup

    g = TeamGroup.objects.create(key="mentors", label="Mentors <b>", intro="Guides & friends", position=9)
    html = client.get("/").content.decode()
    sec = html[html.index('id="soc-g-mentors"'):]
    assert "Mentors &lt;b&gt;" in sec and "[NUMBER] members" in sec
    assert html[html.index('id="soc-g-mentors"'):html.index('id="soc-contact"')].count('class="tc"') == 1  # one placeholder card
    make("mentors", "Zed One")
    html = client.get("/").content.decode()
    sec = html[html.index('id="soc-g-mentors"'):html.index('id="soc-contact"')]
    assert "1 member<" in sec and "Guides &amp; friends" in sec and "Zed One" in sec and "[FULL NAME]" not in sec
    pub = client.get("/api/v1/team/public/").json()["groups"]
    assert pub[-1]["id"] == "mentors" and pub[-1]["members"][0]["name"] == "Zed One"
    TeamMember.objects.all().delete()
    g.delete()
    assert 'id="soc-g-mentors"' not in client.get("/").content.decode()
