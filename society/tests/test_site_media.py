"""Cover and site upload rules, the gallery filter, site media + contacts API, and team avatars."""
import json
import uuid

import pytest
from django.contrib.auth.models import Permission, User

from society.content import contacts
from society.models import MediaAsset, SiteMedia, SiteText, TeamMember

MiB = 1024 * 1024
SIGN, LIST, SITE, STAFF = "/api/v1/media/sign/", "/api/v1/media/", "/api/v1/site/", "/api/v1/site/staff/"
IMG = {"filename": "a.jpg", "content_type": "image/jpeg", "size": 1000}
VID = {"filename": "a.mp4", "content_type": "video/mp4", "size": 1000}


def post(client, url, payload):
    return client.post(url, data=json.dumps(payload), content_type="application/json")


def put(client, payload):
    return client.put(STAFF, data=json.dumps(payload), content_type="application/json")


def asset(category="site", kind="image", status="ready"):
    return MediaAsset.objects.create(kind=kind, category=category, storage_path=f"media/2026/{uuid.uuid4().hex}.x", original_name="a",
                                     content_type="image/png" if kind == "image" else "video/mp4", size_bytes=10, status=status)


@pytest.fixture
def editor(client, db):
    u = User.objects.create_user("siteeditor", password="x", is_staff=True)
    u.user_permissions.add(Permission.objects.get(codename="manage_content"))
    client.force_login(u)
    return u


# ------------------------------------------------------------------ upload rules
@pytest.mark.parametrize("category, payload, ok", [
    ("cover", IMG, True), ("cover", VID, False),
    ("site", IMG, True), ("site", VID, True), ("site", {**VID, "size": 8 * MiB}, True), ("site", {**VID, "size": 8 * MiB + 1}, False),
    ("prof", VID, False), ("team", {**VID, "size": 9 * MiB}, True), ("nope", IMG, False),
])
def test_sign_rules_for_cover_and_site(client, fake_storage, staff, category, payload, ok):
    r = post(client, SIGN, {**payload, "category": category})
    assert (r.status_code == 201) is ok, r.content
    if ok:
        assert MediaAsset.objects.get(pk=r.json()["asset_id"]).category == category


def test_public_gallery_hides_covers_site_media_and_profile_photos(client, db):
    for cat in ("team", "cover", "site", "prof"):
        asset(cat)
    assert [i["category"] for i in client.get(LIST).json()["items"]] == ["team"]


# ------------------------------------------------------------------ site media
def test_public_site_payload_is_empty_by_default(client, db):
    d = client.get(SITE).json()
    assert d["panels"] == {"past": None, "team": None, "memories": None} and d["team_campus"] is None
    assert d["contacts"] == {"email": None, "instagram": None, "linkedin": None, "place": None}
    assert "public" in client.get(SITE)["Cache-Control"]


def test_staff_sets_replaces_and_clears_a_spot(client, editor):
    a, b = asset(kind="video"), asset()
    r = put(client, {"key": "panel_past", "asset_id": a.pk, "focus_x": 10, "focus_y": 90})
    assert r.status_code == 200 and r.json()["items"]["panel_past"]["asset_id"] == a.pk
    panel = client.get(SITE).json()["panels"]["past"]
    assert panel["kind"] == "video" and panel["focus_x"] == 10 and panel["focus_y"] == 90 and a.storage_path in panel["url"]
    put(client, {"key": "panel_past", "asset_id": b.pk})
    assert not MediaAsset.objects.filter(pk=a.pk).exists() and client.get(SITE).json()["panels"]["past"]["kind"] == "image"
    put(client, {"key": "team_campus", "asset_id": b.pk})  # the same file in two spots: kept while one still uses it
    put(client, {"key": "panel_past", "asset_id": None})
    assert MediaAsset.objects.filter(pk=b.pk).exists() and client.get(SITE).json()["team_campus"]["url"]
    put(client, {"key": "team_campus", "asset_id": None})
    assert not MediaAsset.objects.filter(pk=b.pk).exists() and SiteMedia.objects.count() == 2


@pytest.mark.parametrize("payload", [
    {"key": "nope", "asset_id": None}, {"key": "panel_past"}, {"key": "panel_past", "asset_id": "5"}, {"key": "panel_past", "asset_id": 99999},
    {"key": "panel_past", "asset_id": None, "focus_x": 101}, {"key": "panel_past", "asset_id": None, "focus_y": "x"},
])
def test_site_put_validation(client, editor, payload):
    r = put(client, payload)
    assert r.status_code == 400 and r.json()["error"]["code"] == "validation"


def test_site_asset_must_be_a_ready_site_file_and_the_campus_photo_a_photo(client, editor):
    for bad in (asset("cover"), asset(status="pending"), asset("bts")):
        assert put(client, {"key": "panel_past", "asset_id": bad.pk}).status_code == 400
    assert put(client, {"key": "team_campus", "asset_id": asset(kind="video").pk}).status_code == 400


def test_site_staff_endpoint_is_gated_and_unready_spots_are_hidden(client, db, staff):  # `staff` has manage_media only
    assert client.get(STAFF).status_code == 403 and put(client, {"key": "panel_past", "asset_id": None}).status_code == 403
    SiteMedia.objects.create(key="panel_team", asset=asset(status="pending"))
    assert client.get(SITE).json()["panels"]["team"] is None


def test_site_staff_listing(client, editor):
    put(client, {"key": "panel_memories", "asset_id": asset().pk})
    items = client.get(STAFF).json()["items"]
    assert set(items) == {"panel_past", "panel_team", "panel_memories", "team_campus"} and items["panel_memories"]["url"] and items["panel_past"] is None
    assert client.get(STAFF)["Cache-Control"] == "private, no-store"


# ------------------------------------------------------------------ contacts
def save(**kw):
    for k, v in kw.items():
        SiteText.objects.update_or_create(key=k, defaults={"value": v})


def test_placeholders_are_never_reported_as_contacts(db):
    save(contact_email="[EMAIL]", contact_instagram="[@INSTAGRAM]", contact_linkedin="[@LINKEDIN]", contact_place="[ROOM OR OFFICE]")
    assert contacts() == {"email": None, "instagram": None, "linkedin": None, "place": None}
    save(contact_email="[Our email, see below]")
    assert contacts()["email"] is None


def test_valid_contacts_become_safe_links(db):
    save(contact_email="Hello@Example.test", contact_instagram="@tv_society", contact_linkedin="https://www.linkedin.com/company/tv-society/?x=1",
         contact_place="Room 4, Block B")
    c = contacts()
    assert c["email"] == {"label": "hello@example.test", "href": "mailto:hello@example.test"}
    assert c["instagram"] == {"label": "@tv_society", "href": "https://www.instagram.com/tv_society/"}
    assert c["linkedin"] == {"label": "LinkedIn", "href": "https://www.linkedin.com/company/tv-society/"} and c["place"] == {"label": "Room 4, Block B"}
    save(contact_instagram="https://instagram.com/tv.society/")
    assert contacts()["instagram"]["href"] == "https://www.instagram.com/tv.society/"


@pytest.mark.parametrize("key, value", [
    ("contact_email", "not-an-email"), ("contact_email", "=cmd@x.yz"),
    ("contact_instagram", "javascript:alert(1)"), ("contact_instagram", "http://instagram.com/x"), ("contact_instagram", "https://evil.test/instagram.com/x"),
    ("contact_instagram", "two words"), ("contact_linkedin", "@handle"), ("contact_linkedin", "http://www.linkedin.com/in/x"),
    ("contact_linkedin", "https://linkedin.com.evil.test/in/x"), ("contact_linkedin", "javascript:alert(1)"),
])
def test_invalid_contact_values_are_dropped(db, key, value):
    save(**{key: value})
    assert contacts()[key.removeprefix("contact_")] is None


# ------------------------------------------------------------------ team avatars
@pytest.fixture
def team_staff(client, db):
    u = User.objects.create_user("avatarer", password="x", is_staff=True)
    u.user_permissions.add(Permission.objects.get(codename="manage_team"))
    client.force_login(u)


def test_avatar_is_saved_listed_and_validated(client, team_staff):
    r = post(client, "/api/v1/team/", {"name": "Sam", "group": "elective", "avatar": "female"})
    assert r.status_code == 201 and r.json()["avatar"] == "female" and r.json()["photo_url"] == ""
    pk = r.json()["id"]
    assert client.patch(f"/api/v1/team/{pk}/", data=json.dumps({"avatar": "male"}), content_type="application/json").json()["avatar"] == "male"
    assert client.patch(f"/api/v1/team/{pk}/", data=json.dumps({"avatar": "robot"}), content_type="application/json").status_code == 400
    assert post(client, "/api/v1/team/", {"name": "Kim", "group": "chair"}).json()["avatar"] == ""  # unset stays unset


def test_public_team_json_has_avatar_and_photo_url(client, db):
    p = asset("prof")
    TeamMember.objects.create(group="chair", name="With Photo", avatar="male", photo=p)
    TeamMember.objects.create(group="chair", name="Hidden", published=False)
    TeamMember.objects.create(group="volunteer", name="No Photo", avatar="female")
    d = client.get("/api/v1/team/public/").json()
    chair = next(g for g in d["groups"] if g["id"] == "chair")["members"]
    assert [m["name"] for m in chair] == ["With Photo"] and chair[0]["avatar"] == "male" and p.storage_path in chair[0]["photo_url"] and "delay" not in chair[0]
    vol = next(g for g in d["groups"] if g["id"] == "volunteer")["members"]
    assert vol[0]["avatar"] == "female" and vol[0]["photo_url"] == ""
