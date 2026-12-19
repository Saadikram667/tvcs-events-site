import json
import re
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from society import media_rules as rules
from society.models import MediaAsset

MiB = 1024 * 1024
SIGN, COMPLETE, LIST, STAFF_LIST = ("/api/v1/media/sign/", "/api/v1/media/complete/", "/api/v1/media/",
                                    "/api/v1/media/staff/")
OK = {"filename": "Team Photo.JPG", "content_type": "image/jpeg", "size": 1000, "category": "team",
      "caption": "Hello", "alt_text": "People smiling"}


def post(client, url, payload):
    return client.post(url, data=json.dumps(payload), content_type="application/json")


def make_event(pk):
    from events.models import Event
    now = timezone.now()
    return Event.objects.create(pk=pk, name=f"Event {pk}", category="Talks", venue="[VENUE]", starts_at=now + timedelta(days=5),
                                registration_opens_at=now, registration_closes_at=now + timedelta(days=4), capacity=10)


# ---------------------------------------------------------------- validation matrix
@pytest.mark.parametrize("change, field", [
    ({"content_type": "image/svg+xml"}, "content_type"),
    ({"content_type": "application/x-msdownload", "filename": "a.exe"}, "content_type"),
    ({"content_type": None}, "content_type"),
    ({"filename": "photo.png"}, "filename"),            # extension does not match mime
    ({"filename": "photo"}, "filename"),                # no extension
    ({"filename": ""}, "filename"),
    ({"size": 0}, "size"),                               # empty file
    ({"size": -5}, "size"),
    ({"size": "100"}, "size"),
    ({"size": True}, "size"),
    ({"size": 10 * MiB + 1}, "size"),                    # photo over 10 MB
    ({"content_type": "video/mp4", "filename": "a.mp4", "size": 150 * MiB + 1}, "size"),
    ({"category": "secret"}, "category"),
    ({"event_id": "x"}, "event_id"),
    ({"event_id": 0}, "event_id"),
    ({"event_id": 2**70}, "event_id"),
    ({"caption": "c" * 121}, "caption"),
    ({"alt_text": "a" * 151}, "alt_text"),
    ({"caption": 5}, "caption"),
])
def test_rejects_invalid(change, field):
    clean, errors = rules.validate_sign_payload({**OK, **change})
    assert field in errors and not clean


@pytest.mark.parametrize("change", [
    {}, {"size": 10 * MiB}, {"filename": "x.jpeg"},
    {"content_type": "video/mp4", "filename": "clip.MP4", "size": 150 * MiB},
    {"content_type": "video/webm", "filename": "clip.webm"},
    {"content_type": "image/avif", "filename": "a.avif"},
    {"category": "bts"}, {"category": "prep"}, {"caption": "c" * 120, "alt_text": "a" * 150},
])
def test_accepts_valid(change):
    clean, errors = rules.validate_sign_payload({**OK, **change})
    assert not errors and clean["kind"] in ("image", "video")


def test_video_limit_follows_the_setting(settings):
    video = {**OK, "content_type": "video/mp4", "filename": "a.mp4"}
    settings.MEDIA_VIDEO_MAX_MIB = 50  # Supabase Free plan
    assert not rules.validate_sign_payload({**video, "size": 50 * MiB})[1]
    _, errors = rules.validate_sign_payload({**video, "size": 50 * MiB + 1})
    assert errors["size"] == "Too large (photos 10 MB, videos 50 MB)."
    assert rules.max_bytes("image") == 10 * MiB and rules.max_bytes("video") == 50 * MiB


def test_video_drops_alt_text_and_names_are_sanitised():
    clean, _ = rules.validate_sign_payload({**OK, "content_type": "video/mp4", "filename": "../../etc/pa<ss>wd\x00.mp4"})
    assert clean["alt_text"] == ""
    assert "/" not in clean["original_name"] and "<" not in clean["original_name"] and "\x00" not in clean["original_name"]


def test_long_filename_is_bounded_and_keeps_extension():
    clean, _ = rules.validate_sign_payload({**OK, "filename": "a" * 250 + ".jpg"})
    assert len(clean["original_name"]) <= 120 and clean["original_name"].endswith(".jpg")


# ---------------------------------------------------------------- sign
def test_sign_requires_staff(client, fake_storage, db):
    assert post(client, SIGN, OK).status_code == 401


def test_sign_requires_permission(client, fake_storage, staff_no_perm):
    assert post(client, SIGN, OK).status_code == 403
    assert not MediaAsset.objects.exists()


def test_sign_creates_pending_row_with_server_chosen_path(client, fake_storage, staff):
    body = {**OK, "storage_path": "evil/../x.jpg", "path": "../../hack.jpg"}  # client-supplied paths are ignored
    r = post(client, SIGN, body)
    assert r.status_code == 201, r.content
    data = r.json()
    assert re.fullmatch(r"media/\d{4}/[0-9a-f]{32}\.jpg", data["path"])
    assert data["bucket"] == "society-media" and data["token"] == "tok-" + data["path"]
    assert data["chunk_size"] == 6291456
    assert data["endpoint"] == "https://abc.storage.supabase.co/storage/v1/upload/resumable/sign"
    a = MediaAsset.objects.get(pk=data["asset_id"])
    assert a.status == "pending" and a.uploaded_by == staff and a.storage_path == data["path"]
    assert "service-key" not in r.content.decode()
    assert fake_storage.signed == [("society-media", data["path"])]


def test_each_sign_gets_a_new_path(client, fake_storage, staff):
    paths = {post(client, SIGN, OK).json()["path"] for _ in range(3)}
    assert len(paths) == 3


def test_sign_rejects_unknown_event(client, fake_storage, staff, monkeypatch):
    from society import media_views
    monkeypatch.setattr(media_views, "_event_exists", lambda i: False)
    r = post(client, SIGN, {**OK, "event_id": 999})
    assert r.status_code == 400 and "event_id" in r.json()["fields"]


def test_sign_with_event_uses_event_folder(client, fake_storage, staff, monkeypatch):
    make_event(7)
    data = post(client, SIGN, {**OK, "event_id": 7}).json()
    assert re.fullmatch(r"events/7/[0-9a-f]{32}\.jpg", data["path"])
    assert MediaAsset.objects.get(pk=data["asset_id"]).event_id == 7


def test_sign_bad_json_and_oversized_body(client, fake_storage, staff):
    assert client.post(SIGN, data="{nope", content_type="application/json").status_code == 400
    assert post(client, SIGN, {**OK, "caption": "x" * 20000}).status_code == 400


def test_sign_storage_down_leaves_no_row(client, fake_storage, staff):
    fake_storage.fail_signing = True
    assert post(client, SIGN, OK).status_code == 502
    assert not MediaAsset.objects.exists()


def test_sign_only_post(client, fake_storage, staff):
    assert client.get(SIGN).status_code == 405


# ---------------------------------------------------------------- complete
def _signed(client, **kw):
    return post(client, SIGN, {**OK, **kw}).json()


def test_complete_marks_ready_after_verification(client, fake_storage, staff):
    s = _signed(client)
    fake_storage.objects[(s["bucket"], s["path"])] = {"size": 1000, "content_type": "image/jpeg"}
    r = post(client, COMPLETE, {"asset_id": s["asset_id"]})
    assert r.status_code == 200
    assert MediaAsset.objects.get(pk=s["asset_id"]).status == "ready"
    assert post(client, COMPLETE, {"asset_id": s["asset_id"]}).status_code == 200  # idempotent


def test_complete_refuses_when_object_missing(client, fake_storage, staff):
    s = _signed(client)
    r = post(client, COMPLETE, {"asset_id": s["asset_id"]})
    assert r.status_code == 409
    assert MediaAsset.objects.get(pk=s["asset_id"]).status == "pending"


@pytest.mark.parametrize("obj", [{"size": 999, "content_type": "image/jpeg"},
                                 {"size": 1000, "content_type": "image/png"}])
def test_complete_refuses_mismatch_and_removes_object(client, fake_storage, staff, obj):
    s = _signed(client)
    fake_storage.objects[(s["bucket"], s["path"])] = obj
    r = post(client, COMPLETE, {"asset_id": s["asset_id"]})
    assert r.status_code == 422
    assert not MediaAsset.objects.filter(pk=s["asset_id"]).exists()
    assert (s["bucket"], s["path"]) in fake_storage.deleted


def test_complete_validation_and_auth(client, fake_storage, staff):
    assert post(client, COMPLETE, {}).status_code == 400
    assert post(client, COMPLETE, {"asset_id": 2**70}).status_code == 400
    assert post(client, COMPLETE, {"asset_id": 12345}).status_code == 404
    client.logout()
    assert post(client, COMPLETE, {"asset_id": 1}).status_code == 401


# ---------------------------------------------------------------- delete
def test_delete_removes_storage_object_and_row(client, fake_storage, staff):
    s = _signed(client)
    fake_storage.objects[(s["bucket"], s["path"])] = {"size": 1000, "content_type": "image/jpeg"}
    post(client, COMPLETE, {"asset_id": s["asset_id"]})
    r = client.delete(f"/api/v1/media/{s['asset_id']}/")
    assert r.status_code == 200
    assert not MediaAsset.objects.exists()
    assert (s["bucket"], s["path"]) in fake_storage.deleted and not fake_storage.objects


def test_delete_requires_staff_and_handles_unknown(client, fake_storage, staff):
    assert client.delete("/api/v1/media/99999/").status_code == 404
    assert client.delete(f"/api/v1/media/{2**70}/").status_code == 404
    client.logout()
    assert client.delete("/api/v1/media/1/").status_code == 401


def test_delete_keeps_row_when_storage_fails(client, fake_storage, staff, monkeypatch):
    s = _signed(client)
    from society import storage

    def boom(bucket, path):
        raise storage.StorageError("down", 503)

    monkeypatch.setattr(fake_storage, "delete_object", boom)
    assert client.delete(f"/api/v1/media/{s['asset_id']}/").status_code == 502
    assert MediaAsset.objects.filter(pk=s["asset_id"]).exists()


# ---------------------------------------------------------------- edit title, description, group
def _patch(client, pk, body):
    return client.patch(f"/api/v1/media/{pk}/", json.dumps(body), content_type="application/json")


def test_patch_edits_caption_description_and_group(client, fake_storage, staff):
    a = _mk("media/2026/e.jpg", caption="old", category="team")
    r = _patch(client, a.pk, {"caption": "  New title ", "alt_text": "Two people shake hands", "category": "prep"})
    assert r.status_code == 200 and r.json()["caption"] == "New title"
    a.refresh_from_db()
    assert (a.caption, a.alt_text, a.category) == ("New title", "Two people shake hands", "prep")
    _patch(client, a.pk, {"caption": ""})  # only the fields sent change; an empty title clears it
    a.refresh_from_db()
    assert a.caption == "" and a.alt_text == "Two people shake hands"


def test_photo_can_carry_a_video_link_and_it_is_public(client, fake_storage, staff):
    s = _signed(client, link_url="  https://youtu.be/abc123  ")
    a = MediaAsset.objects.get(pk=s["asset_id"])
    assert a.link_url == "https://youtu.be/abc123"
    a.status = "ready"
    a.save()
    items = client.get("/api/v1/media/").json()["items"]
    assert items and items[0]["link_url"] == "https://youtu.be/abc123"
    assert _patch(client, a.pk, {"link_url": "https://drive.google.com/file/d/x/view"}).status_code == 200
    assert _patch(client, a.pk, {"link_url": ""}).status_code == 200 and MediaAsset.objects.get(pk=a.pk).link_url == ""


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "ftp://example.com/v", "youtube.com/watch", "https://", "https://a b.com", "data:text/html,x", 5])
def test_video_link_must_be_a_plain_web_address(client, fake_storage, staff, bad):
    assert post(client, SIGN, {**OK, "link_url": bad}).status_code == 400
    a = _mk("media/2026/l.jpg")
    assert _patch(client, a.pk, {"link_url": bad}).status_code == 400
    assert MediaAsset.objects.get(pk=a.pk).link_url == ""


def test_only_photos_carry_a_video_link(client, fake_storage, staff):
    v = {**OK, "filename": "c.mp4", "content_type": "video/mp4", "link_url": "https://youtu.be/x"}
    assert post(client, SIGN, v).status_code == 400
    clip = _mk("media/2026/h.mp4", kind="video", content_type="video/mp4")
    assert _patch(client, clip.pk, {"link_url": "https://youtu.be/x"}).status_code == 400


def test_patch_validates_and_protects_managed_media(client, fake_storage, staff):
    a = _mk("media/2026/f.jpg")
    assert _patch(client, a.pk, {"caption": "x" * 121}).status_code == 400
    assert _patch(client, a.pk, {"category": "cover"}).status_code == 400  # cannot turn a gallery file into a cover/profile
    assert _patch(client, a.pk, {"alt_text": 5}).status_code == 400
    v = _mk("media/2026/g.mp4", kind="video", content_type="video/mp4")
    assert _patch(client, v.pk, {"alt_text": "a clip"}).status_code == 400  # only photos have a description
    cover = _mk("events/1/c.jpg", category="cover")
    assert _patch(client, cover.pk, {"caption": "x"}).status_code == 400
    assert _patch(client, 99999, {"caption": "x"}).status_code == 404
    client.logout()
    assert _patch(client, a.pk, {"caption": "x"}).status_code == 401


def test_cascade_delete_cleans_storage_after_commit(fake_storage, db, django_capture_on_commit_callbacks):
    a = MediaAsset.objects.create(kind="image", storage_path="events/3/x.jpg", original_name="x.jpg",
                                  content_type="image/jpeg", size_bytes=5, status="ready")
    with django_capture_on_commit_callbacks(execute=True):
        MediaAsset.objects.filter(pk=a.pk).delete()
    assert ("society-media", "events/3/x.jpg") in fake_storage.deleted


# ---------------------------------------------------------------- lists
def _mk(path, status="ready", **kw):
    d = dict(kind="image", storage_path=path, original_name="o.jpg", content_type="image/jpeg",
             size_bytes=5, status=status)
    return MediaAsset.objects.create(**{**d, **kw})


def test_public_list_hides_pending_and_staff_fields(client, fake_storage, db):
    _mk("media/2026/a.jpg", caption="shown")
    _mk("media/2026/b.jpg", status="pending")
    r = client.get(LIST)
    assert r.status_code == 200
    items = r.json()["items"]
    assert [i["caption"] for i in items] == ["shown"]
    assert items[0]["url"] == "https://abc.supabase.co/storage/v1/object/public/society-media/media/2026/a.jpg"
    for hidden in ("storage_path", "original_name", "uploaded_by", "status", "size_bytes"):
        assert hidden not in items[0]
    assert "max-age" in r["Cache-Control"] and "public" in r["Cache-Control"]


def test_public_list_filters_and_order(client, fake_storage, db):
    now = timezone.now()
    old = _mk("media/2026/old.jpg", category="bts")
    MediaAsset.objects.filter(pk=old.pk).update(created_at=now - timedelta(days=1))
    _mk("media/2026/new.mp4", kind="video", content_type="video/mp4", category="team")
    make_event(5)
    _mk("events/5/e.jpg", event_id=5, category="prep")
    ids = lambda q: [i["url"].rsplit("/", 1)[-1] for i in client.get(LIST + q).json()["items"]]  # noqa: E731
    assert ids("") == ["e.jpg", "new.mp4", "old.jpg"]
    assert ids("?category=bts") == ["old.jpg"]
    assert ids("?kind=video") == ["new.mp4"]
    assert ids("?event=5") == ["e.jpg"]
    assert ids("?event=none") == ["new.mp4", "old.jpg"]
    assert ids("?limit=1&offset=1") == ["new.mp4"]
    assert ids("?limit=abc") == ["e.jpg", "new.mp4", "old.jpg"]


def test_staff_list_includes_pending_and_requires_staff(client, fake_storage, db):
    _mk("media/2026/p.jpg", status="pending")
    assert client.get(STAFF_LIST).status_code == 401
    from django.contrib.auth.models import User
    client.force_login(User.objects.create_user("plain", password="x"))
    assert client.get(STAFF_LIST).status_code == 403
    client.logout()
    from django.contrib.auth.models import Permission
    u = User.objects.create_user("st", password="x", is_staff=True)
    u.user_permissions.add(Permission.objects.get(codename="manage_media"))
    client.force_login(u)
    items = client.get(STAFF_LIST).json()["items"]
    assert items[0]["status"] == "pending" and "no-store" in client.get(STAFF_LIST)["Cache-Control"]


# ---------------------------------------------------------------- purge command
def test_purge_pending_media(fake_storage, db, django_capture_on_commit_callbacks):
    stale = _mk("media/2026/s.jpg", status="pending")
    MediaAsset.objects.filter(pk=stale.pk).update(created_at=timezone.now() - timedelta(hours=30))
    _mk("media/2026/fresh.jpg", status="pending")
    ready_old = _mk("media/2026/r.jpg")
    MediaAsset.objects.filter(pk=ready_old.pk).update(created_at=timezone.now() - timedelta(days=9))
    call_command("purge_pending_media", "--dry-run")
    assert MediaAsset.objects.count() == 3
    with django_capture_on_commit_callbacks(execute=True):
        call_command("purge_pending_media")
    assert sorted(MediaAsset.objects.values_list("storage_path", flat=True)) == ["media/2026/fresh.jpg", "media/2026/r.jpg"]
    assert ("society-media", "media/2026/s.jpg") in fake_storage.deleted
