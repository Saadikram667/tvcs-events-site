"""Root conftest. The PostgreSQL provider fixtures live in tests/events/conftest.py and only apply to tests under
tests/events. If another test directory (for example tests/checkin) runs first, pytest-django builds the session
test database on SQLite before the events tests can switch it to PostgreSQL, and every later test fails. Running
the events directory first lets the whole session use PostgreSQL. (Proper fix: move those fixtures here.)"""


def pytest_collection_modifyitems(items):
    items.sort(key=lambda i: 0 if "tests/events/" in i.nodeid.replace("\\", "/") else 1)  # stable sort keeps the rest in order
