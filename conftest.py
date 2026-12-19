"""Root conftest. The PostgreSQL provider fixtures live in tests/events/conftest.py and only apply to tests under
tests/events. If another test directory (for example tests/checkin) runs first, pytest-django builds the session
test database on SQLite before the events tests can switch it to PostgreSQL, and every later test fails. Running
the events directory first lets the whole session use PostgreSQL. (Proper fix: move those fixtures here.)"""


def pytest_collection_modifyitems(items):
    items.sort(key=lambda i: 0 if "tests/events/" in i.nodeid.replace("\\", "/") else 1)  # stable sort keeps the rest in order


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _original_team_groups(request):
    """The four original Our Team groups are seeded by a data migration. Tests that flush the database (tests/events)
    delete them, so put them back for every later test that uses the database."""
    if {"db", "transactional_db"} & set(request.fixturenames):
        request.getfixturevalue("db" if "db" in request.fixturenames else "transactional_db")
        from society.models import TeamGroup

        for i, (key, label) in enumerate([("chair", "Chairperson"), ("elective", "Elective members"),
                                          ("selected", "Selected members"), ("volunteer", "Volunteers")]):
            TeamGroup.objects.get_or_create(key=key, defaults={"label": label, "position": i})
