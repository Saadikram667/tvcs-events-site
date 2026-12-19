"""Shared fixtures for the events tests.

Database: the whole suite runs on real PostgreSQL when one can be had, in this order:
  (a) DATABASE_URL pointing at postgres, (b) a throw-away Docker container (postgres:16-alpine),
  (c) the `pgserver` pip package with its data directory in a temp folder.
If none works the suite runs on SQLite and the concurrency tests are skipped with a reason.
"""
import os
import re
import shutil
import subprocess
import tempfile
import time
from datetime import timedelta

import pytest

os.environ.setdefault("DJANGO_DEBUG", "true")
os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-secret-key-for-events-tests")

STATE = {"source": "SQLite (no PostgreSQL available)", "postgres": False, "notes": []}


def _wait_ready(url, seconds=60):
    import psycopg

    end = time.time() + seconds
    while time.time() < end:
        try:
            psycopg.connect(url, connect_timeout=3).close()
            return True
        except Exception:
            time.sleep(1)
    return False


def _from_env():
    url = os.environ.get("DATABASE_URL", "")
    return (url, "DATABASE_URL (postgres)", None) if url.startswith(("postgres://", "postgresql://")) else None


def _from_docker():
    if not shutil.which("docker"):
        return None
    if subprocess.run(["docker", "info"], capture_output=True, timeout=30).returncode != 0:
        STATE["notes"].append("docker present but not ready")
        return None
    run = subprocess.run(
        ["docker", "run", "-d", "--rm", "-P", "-e", "POSTGRES_PASSWORD=pw", "postgres:16-alpine", "-c", "max_connections=300"],
        capture_output=True, text=True, timeout=600)
    if run.returncode != 0:
        STATE["notes"].append("docker run failed: " + run.stderr.strip()[:200])
        return None
    cid = run.stdout.strip()
    port = re.search(r":(\d+)", subprocess.run(["docker", "port", cid, "5432/tcp"], capture_output=True, text=True).stdout).group(1)
    url = f"postgresql://postgres:pw@127.0.0.1:{port}/postgres"
    stop = lambda: subprocess.run(["docker", "rm", "-f", cid], capture_output=True)
    if not _wait_ready(url):
        stop()
        STATE["notes"].append("docker postgres never became ready")
        return None
    return url, "Docker postgres:16-alpine", stop


def _from_pgserver():
    try:
        import pathlib

        import pgserver
        import tzdata

        # The Windows pgserver wheel ships no time-zone database, so "SET TIME ZONE 'UTC'" fails. Borrow Python's tzdata (same TZif format).
        zones = pathlib.Path(pgserver.__file__).parent / "pginstall" / "share" / "postgresql" / "timezone"
        if not zones.exists():
            shutil.copytree(pathlib.Path(tzdata.__file__).parent / "zoneinfo", zones)
        tmp = tempfile.mkdtemp(prefix="events-pg-")
        server = pgserver.get_server(tmp, cleanup_mode="stop")
        url = server.get_uri()
    except Exception as exc:  # noqa: BLE001 - any failure means "not available"
        STATE["notes"].append(f"pgserver failed: {exc}")
        return None

    def stop():
        server.cleanup()
        shutil.rmtree(tmp, ignore_errors=True)

    return (url, "pgserver pip package", stop) if _wait_ready(url) else (stop() and None)


@pytest.fixture(scope="session")
def pg_database():
    only = os.environ.get("EVENTS_TEST_PG")  # optional: env | docker | pgserver | none, to force one source
    for provider in (_from_env, _from_docker, _from_pgserver):
        if only and only != provider.__name__.removeprefix("_from_"):
            continue
        try:
            found = provider()
        except Exception as exc:  # noqa: BLE001
            STATE["notes"].append(f"{provider.__name__}: {exc}")
            found = None
        if found:
            url, name, stop = found
            STATE.update(source=name, postgres=True)
            yield url, name
            if stop:
                stop()
            return
    yield None, None


@pytest.fixture(scope="session")
def django_db_modify_db_settings(pg_database):
    url, name = pg_database
    if url and not name.startswith("DATABASE_URL"):
        import dj_database_url
        from django.db import connections

        cfg = dj_database_url.parse(url, conn_max_age=0)
        cfg["OPTIONS"] = {"sslmode": "disable"}  # local servers have no TLS
        connections.databases["default"].update(cfg)
        try:
            del connections["default"]  # a wrapper built from the SQLite settings may already exist; rebuild it
        except AttributeError:
            pass


def pytest_terminal_summary(terminalreporter):
    terminalreporter.write_sep("-", f"events tests ran on: {STATE['source']}" + (f"  notes: {STATE['notes']}" if STATE["notes"] else ""))


@pytest.fixture(autouse=True)
def _clean_cache():
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


# --------------------------------------------------------------------------- factories

DEPT = "[DEPARTMENT 1]"


@pytest.fixture
def base():
    from django.utils import timezone

    return timezone.now().replace(microsecond=0)


@pytest.fixture
def mk_event(base):
    from events.models import Event

    def make(capacity=60, **kw):
        vals = dict(name="Hack Night", category="Workshops", venue="Lab 1", capacity=capacity,
                    registration_opens_at=base - timedelta(days=1), registration_closes_at=base + timedelta(days=7),
                    starts_at=base + timedelta(days=8))
        vals.update(kw)
        return Event.objects.create(**vals)

    return make


def reg_data(i=1, **kw):
    d = {"full_name": "Ayesha Khan", "father_name": "Imran Khan", "email": f"s{i}@college.edu", "student_id": f"CS-{10000 + i}",
         "department": DEPT, "semester": 3, "consent": True}
    d.update(kw)
    return d


@pytest.fixture
def rd():
    return reg_data


@pytest.fixture
def register(base):
    from events import services

    def go(event, i=1, **kw):
        reg, token, _ = services.register(event.pk, reg_data(i, **kw), now=base)
        return reg, token

    return go


@pytest.fixture
def make_staff(db):
    from django.contrib.auth.models import Group, User

    def make(role=None, superuser=False):
        u = User.objects.create(username=f"u{User.objects.count()}", is_staff=True, is_superuser=superuser)  # no password: force_login only
        if role:
            u.groups.add(Group.objects.get(name=role))
        return u

    return make


@pytest.fixture
def staff_client(make_staff):
    from django.test import Client

    def make(role=None, superuser=False):
        c = Client()
        c.force_login(make_staff(role, superuser))
        return c

    return make
