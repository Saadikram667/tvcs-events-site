"""Editable page wording: the staff API, the permission gate, the public pages and the department list."""
import json
import re
from pathlib import Path

import pytest
from django.contrib.auth.models import Group, Permission, User

from society.content import FIELDS, SECTIONS, Texts
from society.models import SiteText

URL = "/api/v1/content/"
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def editor(client, db):
    u = User.objects.create_user("editor", password="x", is_staff=True)
    u.user_permissions.add(Permission.objects.get(codename="manage_content"))
    client.force_login(u)
    return u


def patch(client, values):
    return client.patch(URL, data=json.dumps({"values": values}), content_type="application/json")


# ------------------------------------------------------------------ registry and templates
def test_every_template_lookup_is_a_registered_field():
    used = set()
    for p in (ROOT / "templates").rglob("*.html"):
        used |= set(re.findall(r"\{\{\s*T\.(\w+)", p.read_text(encoding="utf-8")))
    assert used and used <= set(FIELDS), sorted(used - set(FIELDS))
    # a registered field nobody displays would be an edit box that changes nothing (the department list is read by code)
    # (the departments and the four team lines are read by code: society.views.team_groups builds the team_<group>_intro key)
    assert set(FIELDS) - used == {"departments", "team_chair_intro", "team_elective_intro", "team_selected_intro", "team_volunteer_intro"}


def test_keys_are_unique_and_fit_the_column():
    keys = [f.key for _, _, _, fields in SECTIONS for f in fields]
    assert len(keys) == len(set(keys)) and all(len(k) <= 60 for k in keys)


def test_unknown_key_in_a_template_lookup_is_an_error_not_blank(db):
    with pytest.raises(KeyError):
        Texts()["no_such_field"]


# ------------------------------------------------------------------ the gate
def test_anonymous_gets_401(client, db):
    assert client.get(URL).status_code == 401
    assert patch(client, {"contact_email": "a@b.co"}).status_code == 401
    assert not SiteText.objects.exists()


def test_staff_without_content_permission_gets_403(client, staff):  # `staff` holds manage_media only
    assert client.get(URL).status_code == 403
    assert patch(client, {"contact_email": "a@b.co"}).status_code == 403
    assert not SiteText.objects.exists()


def test_admin_and_organiser_hold_the_permission_and_volunteers_do_not(db):
    for role in ("Admin", "Organiser"):
        assert Group.objects.get(name=role).permissions.filter(codename="manage_content").exists()
    assert not Group.objects.get(name="Check-in volunteer").permissions.filter(codename="manage_content").exists()


# ------------------------------------------------------------------ the API
def test_listing_has_every_field_with_its_default_and_is_not_cached(client, editor):
    r = client.get(URL)
    assert r.status_code == 200 and r["Cache-Control"] == "private, no-store"
    got = {f["key"]: f for s in r.json()["sections"] for f in s["fields"]}
    assert set(got) == set(FIELDS)
    assert got["contact_email"]["default"] == "[EMAIL]" and got["contact_email"]["value"] == ""


def test_save_then_empty_value_restores_the_placeholder(client, editor):
    r = patch(client, {"contact_email": "  society@example.com ", "head_name": "Ayesha  Khan"})
    assert r.status_code == 200
    assert dict(SiteText.objects.values_list("key", "value")) == {"contact_email": "society@example.com", "head_name": "Ayesha Khan"}
    assert patch(client, {"contact_email": "   "}).status_code == 200  # blank = remove the override
    assert list(SiteText.objects.values_list("key", flat=True)) == ["head_name"]


def test_validation_rejects_unknown_wrong_type_and_too_long_and_saves_nothing(client, editor):
    r = patch(client, {"contact_email": "ok@example.com", "nope": "x", "head_name": 5, "head_role": "x" * 81})
    assert r.status_code == 400
    assert set(r.json()["fields"]) == {"nope", "head_name", "head_role"}
    assert not SiteText.objects.exists()  # all or nothing
    assert patch(client, {}).status_code == 400 and patch(client, []).status_code == 400


def test_one_paragraph_only_line_breaks_collapse(client, editor):
    patch(client, {"society_lead": "First line\nsecond\tline"})
    assert SiteText.objects.get(key="society_lead").value == "First line second line"


# ------------------------------------------------------------------ the public pages
def test_pages_show_placeholders_until_filled_then_the_saved_wording_everywhere(client, editor):
    html = client.get("/").content.decode()
    assert "[EMAIL]" in html and "[DATE]" in html and "[ROOM OR OFFICE]" in html
    patch(client, {"contact_email": "hello@example.com", "contact_place": "Room 12, 9 to 5"})
    html = client.get("/").content.decode()
    assert html.count("hello@example.com") >= 3  # society contact, privacy notice and the footer
    assert "Room 12, 9 to 5" in html and "[EMAIL]" not in html


def test_saved_wording_is_escaped(client, editor):
    patch(client, {"head_name": "<script>alert(1)</script> O'Neil"})
    html = client.get("/").content.decode()
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html


def test_the_page_still_renders_when_the_table_cannot_be_read(client, db, monkeypatch):
    from django.db import DatabaseError
    from society import content

    def boom(*a, **k):
        raise DatabaseError("down")

    monkeypatch.setattr(content.SiteText.objects, "values_list", boom)
    assert "[EMAIL]" in client.get("/").content.decode()


# ------------------------------------------------------------------ departments
def test_departments_come_from_the_saved_list_then_the_setting(client, editor, settings):
    from events import services as svc
    settings.DEPARTMENTS = ["[DEPARTMENT 1]"]
    assert svc.departments() == ["[DEPARTMENT 1]"]
    patch(client, {"departments": "Computer Science\n  Software   Engineering \ncomputer science\n\nPhysics"})
    assert svc.departments() == ["Computer Science", "Software Engineering", "Physics"]  # tidied, no repeats
    patch(client, {"departments": ""})
    assert svc.departments() == ["[DEPARTMENT 1]"]


def test_department_list_limits(client, editor):
    assert patch(client, {"departments": "\n".join(f"D{i}" for i in range(41))}).status_code == 400
    assert patch(client, {"departments": "x" * 101}).status_code == 400
