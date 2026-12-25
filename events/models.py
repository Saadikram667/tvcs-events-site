"""Events domain. Times are stored in UTC. Seat correctness is enforced twice: by the service
(row lock on the event) and by database constraints (unique join order, unique student per event)."""
import uuid

from django.conf import settings
from django.core.validators import URLValidator
from django.db import models
from django.db.models import F, Q


class Event(models.Model):
    name = models.CharField(max_length=100)
    category = models.CharField(max_length=60)
    venue = models.CharField(max_length=100)
    starts_at = models.DateTimeField()
    registration_opens_at = models.DateTimeField()
    registration_closes_at = models.DateTimeField()
    capacity = models.PositiveIntegerField()
    waitlist_capacity = models.PositiveIntegerField(default=10, db_default=10)  # places on the waitlist once the seats are gone; 0: no waitlist
    theme = models.SmallIntegerField(default=-1)  # -1 automatic, 0..7 index into the prototype EVT list
    about = models.CharField(max_length=600, blank=True)
    video_url = models.URLField(max_length=500, blank=True, validators=[URLValidator(schemes=["http", "https"])])
    published = models.BooleanField(default=True)
    check_in_opens_minutes_before = models.PositiveIntegerField(default=60)
    check_in_closes_minutes_after = models.PositiveIntegerField(default=240)
    requires_checkin = models.BooleanField(default=True)  # certificate policy
    requires_feedback = models.BooleanField(default=True)  # certificate policy (only applies while feedback_enabled)
    registration_enabled = models.BooleanField(default=True)  # off: the event stays listed but nobody can register online
    feedback_enabled = models.BooleanField(default=True)
    certificates_enabled = models.BooleanField(default=True)
    cover = models.ForeignKey("society.MediaAsset", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    cover_focus_x = models.PositiveSmallIntegerField(default=50)  # object-position, percent
    cover_focus_y = models.PositiveSmallIntegerField(default=50)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["starts_at", "id"]
        indexes = [models.Index(fields=["published", "starts_at"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(registration_opens_at__lt=F("registration_closes_at"))
                & Q(registration_closes_at__lte=F("starts_at")),
                name="event_opens_lt_closes_lte_starts",
            ),
            models.CheckConstraint(condition=Q(capacity__gte=1) & Q(capacity__lte=5000), name="event_capacity_range"),
            models.CheckConstraint(condition=Q(waitlist_capacity__lte=5000), name="event_waitlist_capacity_range"),
            models.CheckConstraint(condition=Q(theme__gte=-1) & Q(theme__lte=7), name="event_theme_range"),
            models.CheckConstraint(condition=Q(cover_focus_x__lte=100) & Q(cover_focus_y__lte=100), name="event_cover_focus_range"),
        ]

    def __str__(self):
        return self.name

    @property
    def registration_cutoff(self):
        return min(self.registration_closes_at, self.starts_at)


class Registration(models.Model):
    CONFIRMED, WAITLISTED, CANCELLED = "confirmed", "waitlisted", "cancelled"
    STATUSES = [(CONFIRMED, "Confirmed"), (WAITLISTED, "Waitlisted"), (CANCELLED, "Cancelled")]
    ONLINE, MANUAL = "online", "manual"
    SOURCES = [(ONLINE, "Online"), (MANUAL, "Added by staff")]

    public_id = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)  # salt for the ticket token
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="registrations")
    student_id_normalized = models.CharField(max_length=20)
    student_id_display = models.CharField(max_length=40)
    full_name = models.CharField(max_length=80)
    father_name = models.CharField(max_length=80)
    email = models.CharField(max_length=254)  # lower-cased
    department = models.CharField(max_length=100)
    semester = models.PositiveSmallIntegerField(null=True, blank=True)  # unknown for walk-ins added by staff
    source = models.CharField(max_length=6, choices=SOURCES, default=ONLINE)
    accessibility_needs = models.CharField(max_length=200, blank=True)  # sensitive: separate permission
    photo_consent = models.BooleanField(default=False)
    consented_at = models.DateTimeField()
    status = models.CharField(max_length=10, choices=STATUSES)
    join_order = models.PositiveIntegerField()
    ticket_token_hash = models.CharField(max_length=64, unique=True)  # sha256 hex; the token itself is never stored
    idempotency_key = models.CharField(max_length=64, null=True, blank=True, unique=True)
    request_fingerprint = models.CharField(max_length=64, blank=True)
    checked_in_at = models.DateTimeField(null=True, blank=True)
    checked_in_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    promoted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)  # set on cancel (soft delete)

    class Meta:
        ordering = ["event_id", "join_order"]
        permissions = [
            ("view_registration_details", "Can see email and father's name of registrations"),
            ("view_accessibility_needs", "Can see accessibility needs"),
            ("export_registrations", "Can export registrations as CSV"),
            ("check_in_registration", "Can check students in"),
            ("cancel_registration", "Can cancel registrations"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "student_id_normalized"],
                condition=Q(deleted_at__isnull=True),
                name="uniq_event_student_active",
            ),
            models.UniqueConstraint(fields=["event", "join_order"], name="uniq_event_join_order"),
            models.CheckConstraint(
                condition=Q(semester__isnull=True) | (Q(semester__gte=1) & Q(semester__lte=12)), name="reg_semester_range"),
            models.CheckConstraint(
                condition=Q(status__in=["confirmed", "waitlisted", "cancelled"]), name="reg_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(checked_in_at__isnull=True) | ~Q(status="waitlisted"), name="reg_waitlisted_not_checked_in"
            ),
        ]
        indexes = [
            models.Index(fields=["event", "status", "join_order"], name="reg_event_status_order"),
            models.Index(fields=["student_id_normalized", "email"], name="reg_student_email"),
        ]

    def __str__(self):
        return f"{self.student_id_display} @ {self.event_id} ({self.status})"


class Feedback(models.Model):
    """PRIVATE. Never serialised by a public endpoint. No 'show my name' option exists."""

    registration = models.OneToOneField(Registration, on_delete=models.CASCADE, related_name="feedback")
    rating = models.PositiveSmallIntegerField()
    usefulness = models.PositiveSmallIntegerField(null=True, blank=True)  # 1-5; empty on rows from before it existed
    comment = models.CharField(max_length=600)  # "one thing to keep or improve"
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=Q(rating__gte=1) & Q(rating__lte=5), name="feedback_rating_range"),
            models.CheckConstraint(
                condition=Q(usefulness__isnull=True) | (Q(usefulness__gte=1) & Q(usefulness__lte=5)), name="feedback_usefulness_range"),
        ]


class Certificate(models.Model):
    registration = models.OneToOneField(Registration, on_delete=models.CASCADE, related_name="certificate")
    public_id = models.CharField(max_length=64, unique=True)  # random, >= 128 bits, printed on the certificate
    issued_at = models.DateTimeField()
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-issued_at", "-id"]
        permissions = [
            ("issue_certificate", "Can issue certificates"),
            ("revoke_certificate", "Can revoke and restore certificates"),
        ]


class OutboxMessage(models.Model):
    TICKET, RECOVERY, PROMOTION, REMINDER, CERT_LINK = "ticket", "recovery", "waitlist_promotion", "reminder", "certificate_link"
    KINDS = [(TICKET, "Ticket"), (RECOVERY, "Recovery"), (PROMOTION, "Waitlist promotion"), (REMINDER, "Reminder"),
             (CERT_LINK, "Certificate link")]
    QUEUED, SENT, FAILED = "queued", "sent", "failed"
    STATUSES = [(QUEUED, "Queued"), (SENT, "Sent"), (FAILED, "Failed")]

    kind = models.CharField(max_length=20, choices=KINDS)
    to_email = models.CharField(max_length=254)
    payload = models.JSONField(default=dict)  # never contains the raw ticket token
    status = models.CharField(max_length=10, choices=STATUSES, default=QUEUED)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.TextField(blank=True)
    available_at = models.DateTimeField()
    dedupe_key = models.CharField(max_length=120, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["status", "available_at"], name="outbox_status_available")]


class AuditLog(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=60)
    object = models.CharField(max_length=120, blank=True)
    detail = models.JSONField(default=dict)
    ip = models.GenericIPAddressField(null=True, blank=True)
    at = models.DateTimeField()

    class Meta:
        ordering = ["-at", "-id"]
        indexes = [models.Index(fields=["at"]), models.Index(fields=["action", "at"])]


class Testimonial(models.Model):
    """Public quote that staff typed or approved. Separate from Feedback on purpose."""

    quote = models.CharField(max_length=300)
    attribution = models.CharField(max_length=60, default="A student")
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    approved = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class EventIdea(models.Model):
    """PRIVATE suggestion from a visitor. Never serialised by a public endpoint; staff with review_ideas only."""

    NEW, REVIEW, PLANNED, ARCHIVED = "new", "review", "planned", "archived"
    STATUSES = [(NEW, "New"), (REVIEW, "In review"), (PLANNED, "Planned"), (ARCHIVED, "Archived")]

    title = models.CharField(max_length=120)
    description = models.CharField(max_length=1000)
    event_type = models.CharField(max_length=60, blank=True)
    name = models.CharField(max_length=80, blank=True)
    email = models.CharField(max_length=254, blank=True)  # lower-cased; personal data, wiped by the retention job
    status = models.CharField(max_length=8, choices=STATUSES, default=NEW)
    fingerprint = models.CharField(max_length=64, blank=True)  # sha256 of the submitter's address, for rate limiting only
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        permissions = [("review_ideas", "Can read and triage event ideas")]
        indexes = [models.Index(fields=["status", "-created_at"], name="idea_status_created")]
        constraints = [models.CheckConstraint(condition=Q(status__in=["new", "review", "planned", "archived"]), name="idea_status_valid")]
