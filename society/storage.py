"""Minimal Supabase Storage REST client (server side only).

Endpoints used, all relative to ``{SUPABASE_URL}/storage/v1`` and authorised with the
service-role key (Authorization: Bearer + apikey). Checked against the Supabase Storage
source (supabase/storage, src/http/routes) and docs on 2026-12-08; see docs/MEDIA.md.

  GET    /bucket/{id}                       does the bucket exist
  POST   /bucket                            {id,name,public,file_size_limit,allowed_mime_types}
  PUT    /bucket/{id}                       {public,file_size_limit,allowed_mime_types}
  POST   /object/upload/sign/{bucket}/{path}      -> {url, token}   signed upload token
  HEAD   /object/authenticated/{bucket}/{path}    -> Content-Length / Content-Type
  DELETE /object/{bucket}                   {"prefixes": [paths]}
  POST   /object/sign/{bucket}/{path}       {"expiresIn": seconds} -> {signedURL}
  (public bucket)  GET /object/public/{bucket}/{path}   no auth, built locally

The service-role key never leaves this module's HTTP calls. Browsers only ever receive the
short-lived signed upload token.
"""
from __future__ import annotations

import logging
from urllib.parse import parse_qs, quote, urlparse

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger(__name__)

CHUNK_SIZE = 6 * 1024 * 1024  # Supabase TUS requires exactly 6 MiB chunks
TIMEOUT = (3.05, 8)  # connect, read seconds; with one retry the worst case stays under the 30 s function limit (SEC-13)
DELETE_BATCH = 100
SIGNED_TUS_SUFFIX = "/upload/resumable/sign"  # TUS routes accepting x-signature (no JWT)


class StorageError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def _code(resp: requests.Response) -> int:
    """Storage sometimes answers HTTP 400 with {"statusCode": "404"} in the body."""
    try:
        return int(resp.json().get("statusCode") or resp.status_code)
    except (ValueError, AttributeError, TypeError):
        return resp.status_code


def _quote(path: str) -> str:
    return quote(path, safe="/")


def _session() -> requests.Session:
    s = requests.Session()
    retry = Retry(total=1, backoff_factor=0.3, status_forcelist=(502, 503, 504),
                  allowed_methods=frozenset({"GET", "HEAD", "PUT", "DELETE"}))  # never POST
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


class StorageClient:
    def __init__(self, url: str, key: str, session=None):
        if not url or not key:
            raise StorageError("Supabase Storage is not configured (SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY).")
        self.root = url.rstrip("/")
        self.base = self.root + "/storage/v1"
        self._headers = {"Authorization": f"Bearer {key}", "apikey": key}
        self.session = session or _session()

    def _request(self, method: str, path: str, **kw) -> requests.Response:
        try:
            return self.session.request(method, self.base + path, headers=self._headers, timeout=TIMEOUT, allow_redirects=False, **kw)  # a redirect must not carry the service key elsewhere
        except requests.RequestException as exc:
            raise StorageError(f"Storage request failed: {exc.__class__.__name__}") from exc

    def _check(self, resp: requests.Response, what: str) -> requests.Response:
        if not 200 <= resp.status_code < 300:
            raise StorageError(f"{what} failed ({resp.status_code}): {resp.text[:300]}", resp.status_code)
        return resp

    # ---- buckets
    def ensure_bucket(self, name: str, *, public: bool, file_size_limit: int, allowed_mime_types: list[str]) -> str:
        """Create the bucket, or update its settings if it exists. Idempotent. Returns 'created'|'updated'."""
        got = self._request("GET", f"/bucket/{quote(name, safe='')}")
        if got.status_code == 200:
            self._check(self._request("PUT", f"/bucket/{quote(name, safe='')}", json={
                "public": public, "file_size_limit": file_size_limit, "allowed_mime_types": allowed_mime_types}),
                "Updating bucket")
            return "updated"
        if _code(got) != 404:
            self._check(got, "Looking up bucket")
        self._check(self._request("POST", "/bucket", json={
            "id": name, "name": name, "public": public, "file_size_limit": file_size_limit,
            "allowed_mime_types": allowed_mime_types}), "Creating bucket")
        return "created"

    # ---- objects
    def create_signed_upload_url(self, bucket: str, path: str) -> dict:
        """Server-issued, short-lived upload authorisation for exactly this bucket/path."""
        data = self._check(self._request("POST", f"/object/upload/sign/{quote(bucket, safe='')}/{_quote(path)}"),
                           "Signing upload").json()
        token = data.get("token") or (parse_qs(urlparse(data.get("url", "")).query).get("token") or [""])[0]
        if not token:
            raise StorageError("Storage did not return an upload token.")
        return {"token": token, "url": data.get("url", "")}

    def object_info(self, bucket: str, path: str) -> dict | None:
        """{'size': int, 'content_type': str} or None if the object does not exist."""
        resp = self._request("HEAD", f"/object/authenticated/{quote(bucket, safe='')}/{_quote(path)}")
        if resp.status_code in (400, 404):  # HEAD has no body, so 400 is also "no such key"
            return None
        self._check(resp, "Reading object info")
        try:
            size = int(resp.headers.get("Content-Length", ""))
        except ValueError as exc:
            raise StorageError("Storage returned no object size.") from exc
        return {"size": size, "content_type": resp.headers.get("Content-Type", "").split(";")[0].strip().lower()}

    def exists(self, bucket: str, path: str) -> bool:
        return self.object_info(bucket, path) is not None

    def delete_objects(self, bucket: str, paths: list[str]) -> None:
        for i in range(0, len(paths), DELETE_BATCH):
            self._check(self._request("DELETE", f"/object/{quote(bucket, safe='')}",
                                      json={"prefixes": paths[i:i + DELETE_BATCH]}), "Deleting objects")

    def delete_object(self, bucket: str, path: str) -> None:
        self.delete_objects(bucket, [path])

    def create_signed_download_url(self, path: str, expires: int = 3600, bucket: str | None = None) -> str:
        bucket = bucket or settings.SUPABASE_PRIVATE_BUCKET
        data = self._check(self._request("POST", f"/object/sign/{quote(bucket, safe='')}/{_quote(path)}",
                                         json={"expiresIn": int(expires)}), "Signing download").json()
        rel = data.get("signedURL", "")
        if not rel:
            raise StorageError("Storage did not return a signed URL.")
        return self.base + (rel if rel.startswith("/") else "/" + rel)


def get_client() -> StorageClient:
    return StorageClient(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)


def public_url(path: str, bucket: str | None = None) -> str:
    """Public URL of an object in the public-read media bucket. No network, no key."""
    bucket = bucket or settings.SUPABASE_MEDIA_BUCKET
    return f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/public/{quote(bucket, safe='')}/{_quote(path)}"


def tus_endpoint() -> str:
    """Browser-facing signed resumable-upload endpoint (docs recommend the storage.* host)."""
    if getattr(settings, "SUPABASE_TUS_ENDPOINT", ""):
        return settings.SUPABASE_TUS_ENDPOINT
    u = urlparse(settings.SUPABASE_URL)
    host = u.netloc
    if host.endswith(".supabase.co") and ".storage." not in host:
        host = host[: -len(".supabase.co")] + ".storage.supabase.co"
    return f"{u.scheme}://{host}/storage/v1{SIGNED_TUS_SUFFIX}"
