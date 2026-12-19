from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from society import media_rules, storage

PRIVATE_MIME_TYPES = ["application/pdf", "image/png", "image/jpeg"]


class Command(BaseCommand):
    help = "Create (or update) the Supabase Storage buckets. Safe to run repeatedly."

    def handle(self, *args, **opts):
        try:
            client = storage.get_client()
            plan = [
                (settings.SUPABASE_MEDIA_BUCKET, True, media_rules.max_bytes("video"), media_rules.ALLOWED_MIME_TYPES),
                (settings.SUPABASE_PRIVATE_BUCKET, False, 10 * media_rules.MiB, PRIVATE_MIME_TYPES),
            ]
            for name, public, limit, mimes in plan:
                done = client.ensure_bucket(name, public=public, file_size_limit=limit, allowed_mime_types=mimes)
                self.stdout.write(f"{name}: {done} (public={public}, limit={limit // media_rules.MiB} MiB)")
        except storage.StorageError as exc:
            hint = ""
            if exc.status in (400, 413):
                hint = (" If this mentions a maximum size, the project's global Storage file-size limit is lower"
                        " than the bucket limit (Free plan: 50 MB). Raise it in Storage Settings (paid plan).")
            raise CommandError(f"{exc}.{hint}") from exc
