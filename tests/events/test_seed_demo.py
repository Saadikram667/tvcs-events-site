import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from events.models import Event


@pytest.mark.django_db
def test_refuses_without_demo_mode(settings):
    settings.DEMO_MODE = False
    with pytest.raises(CommandError):
        call_command("seed_demo")
    assert not Event.objects.exists()


@pytest.mark.django_db
def test_seeds_and_resets(settings):
    settings.DEMO_MODE = True
    call_command("seed_demo")
    n = Event.objects.count()
    assert n >= 10
    call_command("seed_demo")  # idempotent
    assert Event.objects.count() == n
    call_command("seed_demo", "--reset")
    assert Event.objects.count() == n
