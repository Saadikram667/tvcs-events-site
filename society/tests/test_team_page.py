"""Our Team page rendering: the shared campus photo behind the cards and the illustrated avatars."""
import pytest

from society.models import SiteMedia

from .test_site_media import asset
from .test_team_api import make, photo, section


@pytest.fixture(autouse=True)
def _supabase(settings):
    settings.SUPABASE_URL = "https://abc.supabase.co"


def page(client):
    return client.get("/").content.decode()


def test_no_campus_photo_means_no_variable_and_no_empty_url(client, db):
    html = page(client)
    assert "--campus" not in html and "data-campus" not in html and "url('')" not in html


def test_ready_campus_photo_is_set_on_the_team_block(client, db):
    row = SiteMedia.objects.create(key="team_campus", asset=asset())
    html = page(client)
    assert 'data-campus style="--campus:url(\'https://abc.supabase.co/storage/v1/object/public/' in html
    assert row.asset.storage_path in html
    assert html.index("data-campus") > html.index('id="soc-team"') and html.index("data-campus") < html.index('id="soc-chair"')


def test_pending_campus_photo_is_ignored(client, db):
    SiteMedia.objects.create(key="team_campus", asset=asset(status="pending"))
    assert "--campus" not in page(client)


def test_page_still_loads_if_the_campus_row_cannot_be_read(client, db, monkeypatch):
    from django.db import DatabaseError

    from society import views

    def boom(*a, **k):
        raise DatabaseError("down")

    monkeypatch.setattr(views.SiteMedia.objects, "select_related", boom)
    r = client.get("/")
    assert r.status_code == 200 and "--campus" not in r.content.decode()


def test_cards_keep_their_plain_class_so_the_campus_layer_lives_on_the_parent(client, db):
    SiteMedia.objects.create(key="team_campus", asset=asset())
    make("elective", "Ayesha Khan")
    make("elective", "Bilal Ahmed")
    assert section(page(client), "soc-elective").count('class="tc"') == 2


def test_avatar_fills_the_portrait_when_there_is_no_photo(client, db):
    make("chair", "Sara Noor", avatar="female")
    make("elective", "Omar Ali", avatar="male")
    html = page(client)
    assert "/static/img/avatar-female.svg" in section(html, "soc-chair") and "avatar-male" not in section(html, "soc-chair")
    assert "/static/img/avatar-male.svg" in section(html, "soc-elective")
    assert "SN" not in section(html, "soc-chair")  # no initials while an avatar is chosen


def test_uploaded_photo_beats_the_avatar_and_initials_stay_the_last_fallback(client, db):
    pic = photo()
    make("chair", "Sara Noor", avatar="female", photo=pic)
    make("elective", "Omar Ali")
    html = page(client)
    assert pic.storage_path in section(html, "soc-chair") and "avatar-female" not in section(html, "soc-chair")
    assert "OA" in section(html, "soc-elective") and "avatar-" not in section(html, "soc-elective")


def test_public_json_keeps_photo_url_empty_for_avatar_only_members(client, db):
    make("chair", "Sara Noor", avatar="female")
    page(client)
    m = client.get("/api/v1/team/public/").json()["groups"][0]["members"][0]
    assert m["photo_url"] == "" and m["avatar"] == "female"


def test_avatar_files_exist_and_are_small():
    from pathlib import Path

    for g in ("male", "female"):
        f = Path(__file__).resolve().parents[2] / "static" / "img" / f"avatar-{g}.svg"
        text = f.read_text(encoding="utf-8")
        assert text.startswith("<svg") and 'viewBox="0 0 128 128"' in text and "http" not in text.replace("http://www.w3.org/2000/svg", "")
        assert f.stat().st_size < 3000
