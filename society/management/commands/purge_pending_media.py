from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from society.models import MediaAsset


class Command(BaseCommand):
    help = "Delete media rows (and any partial storage object) still pending after --hours."

    def add_arguments(self, parser):
        parser.add_argument("--hours", type=int, default=24)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, hours, dry_run, **opts):
        stale = MediaAsset.objects.filter(status="pending", created_at__lt=timezone.now() - timedelta(hours=hours))
        n = stale.count()
        if not dry_run:
            for asset in stale:  # per row so the pre_delete signal removes each storage object
                asset.delete()
        self.stdout.write(f"{'Would purge' if dry_run else 'Purged'} {n} pending upload(s) older than {hours}h.")
