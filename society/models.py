import logging

from django.conf import settings
from django.db import models, transaction
from django.db.models.signals import pre_delete
from django.dispatch import receiver

from . import storage

log = logging.getLogger(__name__)


class MediaAsset(models.Model):
    KINDS = [("image", "Photo"), ("video", "Video")]
    # "prof" = a team member's profile photo: kept out of the public memories gallery (see media_views.public_list).
    # "cover" = an event's cover image and "site" = a page background or panel (SiteMedia): both stay out of the gallery too.
    CATEGORIES = [("team", "Team"), ("bts", "Behind the scenes"), ("prep", "Certificates & awards"), ("prof", "Profile photo"),
                  ("cover", "Event cover"), ("site", "Site media")]
    STATUSES = [("pending", "Pending"), ("ready", "Ready")]

    kind = models.CharField(max_length=5, choices=KINDS)
    category = models.CharField(max_length=8, choices=CATEGORIES, default="team")
    caption = models.CharField(max_length=120, blank=True)
    alt_text = models.CharField(max_length=150, blank=True)  # photos only
    link_url = models.CharField(max_length=500, blank=True)  # photos only: an https link to a video hosted elsewhere; the picture becomes its play button
    storage_path = models.CharField(max_length=255, unique=True)  # chosen by the server, never the client
    original_name = models.CharField(max_length=120)
    content_type = models.CharField(max_length=50)
    size_bytes = models.BigIntegerField()
    # Deleting an event deletes its media rows; the pre_delete receiver below removes the stored files.
    event = models.ForeignKey("events.Event", null=True, blank=True, on_delete=models.CASCADE, related_name="media")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    status = models.CharField(max_length=7, choices=STATUSES, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["status", "-created_at"])]
        constraints = [models.CheckConstraint(condition=models.Q(size_bytes__gt=0), name="media_size_positive")]
        permissions = [("manage_media", "Can upload and delete team and event media")]

    def __str__(self):
        return f"{self.kind}:{self.storage_path} ({self.status})"


class TeamGroup(models.Model):
    """A heading on the Our Team page. The page lists groups by (position, id). The four original groups (BUILTIN) cannot be
    deleted and take their line under the heading from Admin > Content; a group added in Admin > Team uses its own `intro`."""
    BUILTIN = ("chair", "elective", "selected", "volunteer")

    key = models.CharField(max_length=24, unique=True)
    label = models.CharField(max_length=60)
    intro = models.CharField(max_length=200, blank=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return self.label


class TeamMember(models.Model):
    """One card on the Our Team page, inside one TeamGroup (by key). Members are shown by (position, id)."""
    group = models.CharField(max_length=24)
    name = models.CharField(max_length=80)
    role = models.CharField(max_length=80, blank=True)  # the small tag under the name
    bio = models.CharField(max_length=300, blank=True)
    photo = models.ForeignKey(MediaAsset, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    avatar = models.CharField(max_length=6, blank=True, default="", choices=[("male", "Male"), ("female", "Female")])  # shown when there is no photo
    position = models.PositiveSmallIntegerField(default=0)
    published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "id"]
        permissions = [("manage_team", "Can add, edit and remove team members")]

    def __str__(self):
        return f"{self.group}: {self.name}"


class SiteText(models.Model):
    """One editable piece of wording on a public page (Admin > Content). Only keys listed in society/content.py are
    accepted; a key with no row, or an empty value, shows the default placeholder from that list."""
    key = models.CharField(max_length=60, unique=True)
    value = models.TextField(max_length=2000)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [("manage_content", "Can edit the wording on the public pages")]

    def __str__(self):
        return self.key


class SiteMedia(models.Model):
    """The picture or clip behind one fixed spot on the public site (the three home panels, the campus photo on the team page)."""
    KEYS = [("panel_past", "Past events panel"), ("panel_team", "Team panel"), ("panel_memories", "Memories panel"),
            ("team_campus", "Team page campus photo")]

    key = models.CharField(max_length=20, unique=True, choices=KEYS)
    asset = models.ForeignKey(MediaAsset, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    focus_x = models.PositiveSmallIntegerField(default=50)
    focus_y = models.PositiveSmallIntegerField(default=50)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(focus_x__lte=100) & models.Q(focus_y__lte=100), name="sitemedia_focus_range")]

    def __str__(self):
        return self.key


@receiver(pre_delete, sender=MediaAsset)
def _remove_storage_object(sender, instance, **kwargs):
    """Rows can disappear through cascades (event deleted) or admin; the object must follow.
    Runs after commit so a rolled-back delete never orphans a row without its file."""
    if getattr(instance, "_storage_deleted", False):
        return
    path = instance.storage_path

    def _go():
        try:
            storage.get_client().delete_object(settings.SUPABASE_MEDIA_BUCKET, path)
        except storage.StorageError:
            log.exception("Could not delete storage object %s; remove it by hand", path)

    transaction.on_commit(_go)
