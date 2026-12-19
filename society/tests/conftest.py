import pytest
from django.contrib.auth.models import Permission, User

from society import storage


@pytest.fixture(autouse=True)
def _isolated_urls(settings):
    settings.ROOT_URLCONF = "society.tests.urls"


class FakeStorage:
    """In-memory stand-in for StorageClient; no network."""

    def __init__(self):
        self.objects = {}  # (bucket, path) -> {"size", "content_type"}
        self.deleted = []
        self.signed = []
        self.fail_signing = False

    def create_signed_upload_url(self, bucket, path):
        if self.fail_signing:
            raise storage.StorageError("down", 503)
        self.signed.append((bucket, path))
        return {"token": "tok-" + path, "url": ""}

    def object_info(self, bucket, path):
        return self.objects.get((bucket, path))

    def delete_object(self, bucket, path):
        self.deleted.append((bucket, path))
        self.objects.pop((bucket, path), None)


@pytest.fixture
def fake_storage(monkeypatch, settings):
    settings.SUPABASE_URL = "https://abc.supabase.co"
    settings.SUPABASE_SERVICE_ROLE_KEY = "service-key"
    settings.SUPABASE_MEDIA_BUCKET = "society-media"
    fake = FakeStorage()
    monkeypatch.setattr(storage, "get_client", lambda: fake)
    return fake


@pytest.fixture
def staff(client, db):
    u = User.objects.create_user("staffer", password="x", is_staff=True)
    u.user_permissions.add(Permission.objects.get(codename="manage_media"))
    client.force_login(u)
    return u


@pytest.fixture
def staff_no_perm(client, db):
    u = User.objects.create_user("nope", password="x", is_staff=True)
    client.force_login(u)
    return u
