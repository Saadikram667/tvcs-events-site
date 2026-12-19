import pytest
import requests
from django.core.management import call_command
from django.core.management.base import CommandError

from society import media_rules, storage


class Resp:
    def __init__(self, status=200, body=None, headers=None, text=""):
        self.status_code, self._body, self.headers = status, body, headers or {}
        self.text = text or (str(body) if body else "")

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class Session:
    """Records requests; replies from a queue or a default."""

    def __init__(self, *replies):
        self.calls, self.replies = [], list(replies)

    def request(self, method, url, **kw):
        self.calls.append((method, url, kw))
        return self.replies.pop(0) if self.replies else Resp()


BASE = "https://abc.supabase.co/storage/v1"


def client(*replies):
    s = Session(*replies)
    return storage.StorageClient("https://abc.supabase.co/", "svc", session=s), s


def test_requires_configuration():
    with pytest.raises(storage.StorageError):
        storage.StorageClient("", "")


def test_signed_upload_request_and_token_parsing():
    c, s = client(Resp(200, {"url": "/object/upload/sign/b/media/2026/a.jpg?token=T1", "token": "T1"}))
    assert c.create_signed_upload_url("b", "media/2026/a.jpg")["token"] == "T1"
    m, url, kw = s.calls[0]
    assert (m, url) == ("POST", f"{BASE}/object/upload/sign/b/media/2026/a.jpg")
    assert kw["headers"] == {"Authorization": "Bearer svc", "apikey": "svc"} and kw["timeout"] == storage.TIMEOUT
    c, _ = client(Resp(200, {"url": "/object/upload/sign/b/x?token=FROMURL"}))  # token only in the url
    assert c.create_signed_upload_url("b", "x")["token"] == "FROMURL"
    c, _ = client(Resp(200, {"url": "/nothing"}))
    with pytest.raises(storage.StorageError):
        c.create_signed_upload_url("b", "x")


def test_object_info_reads_head_headers_and_missing():
    c, s = client(Resp(200, headers={"Content-Length": "1234", "Content-Type": "Image/JPEG; charset=x"}))
    assert c.object_info("b", "p/a.jpg") == {"size": 1234, "content_type": "image/jpeg"}
    assert s.calls[0][:2] == ("HEAD", f"{BASE}/object/authenticated/b/p/a.jpg")
    c, _ = client(Resp(404), Resp(404))
    assert c.object_info("b", "p") is None and c.exists("b", "p") is False
    c, _ = client(Resp(400))
    assert c.object_info("b", "p") is None
    c, _ = client(Resp(500, text="boom"))
    with pytest.raises(storage.StorageError):
        c.object_info("b", "p")
    c, _ = client(Resp(200, headers={}))
    with pytest.raises(storage.StorageError):
        c.object_info("b", "p")


def test_delete_objects_body_and_batching():
    c, s = client()
    c.delete_objects("b", [f"p{i}" for i in range(250)])
    assert [len(call[2]["json"]["prefixes"]) for call in s.calls] == [100, 100, 50]
    assert s.calls[0][:2] == ("DELETE", f"{BASE}/object/b")


def test_signed_download_url_defaults_to_private_bucket(settings):
    settings.SUPABASE_PRIVATE_BUCKET = "priv"
    c, s = client(Resp(200, {"signedURL": "/object/sign/priv/doc.pdf?token=Z"}))
    assert c.create_signed_download_url("doc.pdf", 120) == f"{BASE}/object/sign/priv/doc.pdf?token=Z"
    assert s.calls[0][:2] == ("POST", f"{BASE}/object/sign/priv/doc.pdf") and s.calls[0][2]["json"] == {"expiresIn": 120}


def test_network_error_becomes_storage_error():
    class Boom:
        def request(self, *a, **k):
            raise requests.ConnectionError("x")

    with pytest.raises(storage.StorageError):
        storage.StorageClient("https://abc.supabase.co", "k", session=Boom()).exists("b", "p")


def test_public_url_and_tus_endpoint(settings):
    settings.SUPABASE_URL = "https://abc.supabase.co/"
    settings.SUPABASE_MEDIA_BUCKET = "m"
    settings.SUPABASE_TUS_ENDPOINT = ""
    assert storage.public_url("media/2026/a b.jpg") == f"{BASE}/object/public/m/media/2026/a%20b.jpg"
    assert storage.tus_endpoint() == "https://abc.storage.supabase.co/storage/v1/upload/resumable/sign"
    settings.SUPABASE_URL = "http://localhost:54321"
    assert storage.tus_endpoint() == "http://localhost:54321/storage/v1/upload/resumable/sign"
    settings.SUPABASE_TUS_ENDPOINT = "https://custom/x"
    assert storage.tus_endpoint() == "https://custom/x"


def test_ensure_bucket_creates_when_missing_and_updates_when_present():
    c, s = client(Resp(404), Resp(200))
    assert c.ensure_bucket("b", public=True, file_size_limit=5, allowed_mime_types=["image/png"]) == "created"
    assert [x[:2] for x in s.calls] == [("GET", f"{BASE}/bucket/b"), ("POST", f"{BASE}/bucket")]
    assert s.calls[1][2]["json"] == {"id": "b", "name": "b", "public": True, "file_size_limit": 5,
                                     "allowed_mime_types": ["image/png"]}
    c, s = client(Resp(400, {"statusCode": "404", "error": "Bucket not found"}), Resp(200))  # 400 carrying 404
    assert c.ensure_bucket("b", public=False, file_size_limit=5, allowed_mime_types=[]) == "created"
    c, s = client(Resp(200, {"id": "b"}), Resp(200))
    assert c.ensure_bucket("b", public=False, file_size_limit=5, allowed_mime_types=[]) == "updated"
    assert s.calls[1][:2] == ("PUT", f"{BASE}/bucket/b") and s.calls[1][2]["json"]["public"] is False
    c, _ = client(Resp(500, text="x"))
    with pytest.raises(storage.StorageError):
        c.ensure_bucket("b", public=False, file_size_limit=5, allowed_mime_types=[])


def test_setup_storage_command_configures_both_buckets(monkeypatch, settings, capsys):
    settings.SUPABASE_MEDIA_BUCKET, settings.SUPABASE_PRIVATE_BUCKET = "m", "p"
    calls = []

    class Fake:
        def ensure_bucket(self, name, **kw):
            calls.append((name, kw))
            return "created"

    monkeypatch.setattr(storage, "get_client", lambda: Fake())
    call_command("setup_storage")
    (m, mk), (p, pk) = calls
    assert (m, mk["public"], mk["file_size_limit"]) == ("m", True, 150 * media_rules.MiB)
    assert mk["allowed_mime_types"] == media_rules.ALLOWED_MIME_TYPES
    assert (p, pk["public"]) == ("p", False) and pk["allowed_mime_types"]


def test_setup_storage_reports_failure(monkeypatch):
    class Fake:
        def ensure_bucket(self, *a, **k):
            raise storage.StorageError("too big", 413)

    monkeypatch.setattr(storage, "get_client", lambda: Fake())
    with pytest.raises(CommandError, match="50 MB"):
        call_command("setup_storage")
