"""Unknown /api/ paths answer in the API's JSON error shape; ordinary pages keep Django's HTML 404."""
from django.test import Client


def test_unknown_api_path_is_json_404():
    for path in ("/api/v1/nonexistent/", "/api/v1/events/abc/", "/api/v1/events/-1/"):
        r = Client().get(path)
        assert r.status_code == 404 and r["Content-Type"].startswith("application/json"), path
        assert r.json()["error"]["code"] == "not_found"


def test_unknown_page_keeps_the_default_html_404():
    r = Client().get("/no-such-page/")
    assert r.status_code == 404 and "application/json" not in r["Content-Type"]
