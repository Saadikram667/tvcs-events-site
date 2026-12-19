"""Vite entry URLs must be the plain Vite names, never Django-manifest re-hashed ones.

Vite's lazy chunks import the entry as "./main-<hash>.js". If the page loaded the entry under a different URL (Django's
ManifestStaticFilesStorage adds a second hash), the browser ran the whole app twice and every toggle fired twice:
the light theme and the menu looked broken on the live site."""
import re

import pytest
from django.test import override_settings

from society.templatetags import vite

FAKE = {"ts/main.ts": {"file": "assets/main-AbC123.js", "css": ["assets/main-XyZ789.css"]}}


@pytest.fixture(autouse=True)
def fake_manifest(monkeypatch):
    monkeypatch.setattr(vite, "_manifest", lambda: FAKE)


@override_settings(VITE_DEV_SERVER="",
                   STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                             "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}})
def test_entry_urls_are_the_plain_vite_names_even_with_manifest_storage():
    html = vite.vite_assets("ts/main.ts")
    assert 'src="/static/assets/main-AbC123.js"' in html
    assert 'href="/static/assets/main-XyZ789.css"' in html
    assert not re.search(r"main-AbC123\.[0-9a-f]{12}\.js", html)  # no second, Django-made hash
