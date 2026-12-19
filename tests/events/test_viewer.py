"""GET /api/v1/viewer/: public, always 200, says only whether this browser is verified staff (it hides organiser buttons)."""
import json

import pytest
from django.test import Client

pytestmark = pytest.mark.django_db


def test_visitor_gets_200_and_false():
    r = Client().get("/api/v1/viewer/")
    assert r.status_code == 200 and json.loads(r.content) == {"staff": False}
    assert "no-store" in r["Cache-Control"]


def test_signed_in_staff_gets_true(staff_client):
    r = staff_client(role="Admin", superuser=True).get("/api/v1/viewer/")
    assert r.status_code == 200 and json.loads(r.content) == {"staff": True}


def test_post_is_not_allowed():
    assert Client().post("/api/v1/viewer/").status_code == 405
