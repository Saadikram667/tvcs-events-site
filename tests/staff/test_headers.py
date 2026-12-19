import base64
import hashlib
import re
from pathlib import Path

import pytest
from django.conf import settings as dj_settings
from django.test import Client

from staff.middleware import inline_script_hashes

pytestmark = pytest.mark.django_db


def sha(body):
    return "'sha256-" + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() + "'"


def csp(r):
    return {d.split(" ", 1)[0]: d.split(" ", 1)[1] if " " in d else "" for d in r["Content-Security-Policy"].split("; ")}


def test_csp_hash_matches_the_inline_theme_script_actually_served():
    r = Client().get("/")
    html = r.content.decode()
    bodies = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S)
    assert bodies, "base.html has an inline theme script"
    script_src = csp(r)["script-src"]
    for b in bodies:
        assert sha(b) in script_src, "inline script changed without the CSP hash following it"
    # and the hash is derived from the template text, not hard-coded
    base = Path(dj_settings.BASE_DIR, "templates", "base.html").read_text(encoding="utf-8")
    assert sha(re.search(r"<script>(.*?)</script>", base, re.S).group(1)) in inline_script_hashes()


def test_csp_directives():
    d = csp(Client().get("/"))
    assert d["default-src"] == "'self'" and d["object-src"] == "'none'" and d["frame-ancestors"] == "'none'"
    assert d["base-uri"] == "'self'" and d["form-action"] == "'self'" and d["font-src"] == "'self'"
    assert "'unsafe-inline'" not in d["script-src"] and "'unsafe-eval'" not in d["script-src"]
    assert d["style-src"] == "'self' 'unsafe-inline'" and "blob:" in d["worker-src"]
    assert "upgrade-insecure-requests" in Client().get("/")["Content-Security-Policy"]  # DEBUG is off under pytest


def test_csp_names_the_supabase_hosts(settings):
    settings.SUPABASE_URL = "https://abc.supabase.co"
    d = csp(Client().get("/"))
    assert "https://abc.supabase.co" in d["img-src"] and "https://abc.supabase.co" in d["media-src"]
    assert d["connect-src"] == "'self' https://abc.supabase.co https://abc.storage.supabase.co"
    assert "data:" in d["img-src"] and "blob:" in d["img-src"] and "blob:" in d["media-src"]


def test_report_only_switch(settings):
    settings.CSP_REPORT_ONLY = True
    r = Client().get("/")
    assert "Content-Security-Policy" not in r and "default-src 'self'" in r["Content-Security-Policy-Report-Only"]


def test_vite_dev_server_allowed_only_in_debug(settings):
    settings.VITE_DEV_SERVER = "http://localhost:5173"
    assert "localhost:5173" not in Client().get("/")["Content-Security-Policy"]
    settings.DEBUG = True
    d = csp(Client().get("/"))
    assert "http://localhost:5173" in d["script-src"] and "ws://localhost:5173" in d["connect-src"]
    assert "upgrade-insecure-requests" not in Client().get("/")["Content-Security-Policy"]


def test_permissions_policy_camera_only_on_the_scanner():
    assert "camera=()" in Client().get("/")["Permissions-Policy"]
    assert "camera=(self)" in Client().get("/staff/checkin/1/")["Permissions-Policy"]  # header is set even on the 404
    assert "microphone=()" in Client().get("/staff/checkin/1/")["Permissions-Policy"]


def test_other_headers():
    r = Client().get("/")
    assert r["Cross-Origin-Resource-Policy"] == "same-origin" and r["Cross-Origin-Opener-Policy"] == "same-origin"
    assert r["X-Frame-Options"] == "DENY" and r["X-Content-Type-Options"] == "nosniff"


def test_private_and_error_responses_are_no_store():
    c = Client()
    for url, method in (("/api/v1/media/staff/", "get"), ("/api/v1/media/sign/", "get"), ("/api/v1/staff/me/", "get"), ("/staff/login/", "get"), ("/api/v1/nope/", "get")):
        assert "no-store" in getattr(c, method)(url)["Cache-Control"], url
    assert "public" in c.get("/api/v1/media/")["Cache-Control"]  # public list keeps its cache policy


def test_index_only_allows_safe_methods():
    assert Client().options("/").status_code == 405 and Client().head("/").status_code == 200


def test_csp_allows_the_tus_override_and_stays_closed_without_supabase(settings):
    settings.SUPABASE_URL = ""
    settings.SUPABASE_TUS_ENDPOINT = ""
    d = csp(Client().get("/"))
    assert d["connect-src"] == "'self'" and d["media-src"] == "'self' blob:" and "supabase" not in d["img-src"]
    settings.SUPABASE_URL = "https://abc.supabase.co"
    settings.SUPABASE_TUS_ENDPOINT = "https://uploads.example.net/storage/v1/upload/resumable/sign"
    assert "https://uploads.example.net" in csp(Client().get("/"))["connect-src"]


def test_public_media_list_answers_head():
    assert Client().head("/api/v1/media/").status_code == 200
