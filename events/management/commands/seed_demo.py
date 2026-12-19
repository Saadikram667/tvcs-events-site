"""Demo events and registrations for local development and UI tests. Refuses to run unless DEMO_MODE is true.

    python manage.py seed_demo            # adds the demo set (skips when demo events already exist)
    python manage.py seed_demo --reset    # deletes ALL events, registrations, certificates, outbox rows and testimonials first
    python manage.py seed_demo --with-testimonials

Prints the ticket tokens of the demo registrations so a browser walk-through can use them.
"""
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from events import services as s
from events.models import Event, EventIdea, OutboxMessage, Testimonial

TAG = "[DEMO] "


class Command(BaseCommand):
    help = "Create demo events, registrations and ideas (only when DEMO_MODE is true). None of the demo events has a cover picture."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="delete all events (cascades), outbox rows and testimonials first")
        parser.add_argument("--with-testimonials", action="store_true", help="also add two approved testimonials")

    def handle(self, *args, **opts):
        if not settings.DEMO_MODE:
            raise CommandError("seed_demo only runs when DEMO_MODE is true. It will not touch a real database.")
        with transaction.atomic():
            if opts["reset"]:
                Event.objects.all().delete()
                OutboxMessage.objects.all().delete()
                EventIdea.objects.all().delete()
                Testimonial.objects.all().delete()
            elif Event.objects.filter(name__startswith=TAG).exists():
                self.stdout.write("Demo events already exist. Use --reset to rebuild them.")
                return
            now = timezone.now()
            D = timedelta
            dept = s.departments()[0]

            def ev(name, cat, start, opens, closes, cap, **kw):
                return s.create_event({"name": TAG + name, "category": cat, "venue": "[VENUE]", "starts_at": now + start,
                                       "registration_opens_at": now + opens, "registration_closes_at": now + closes,
                                       "capacity": cap, **kw})

            def reg(event, n, name, at, *, checkin=False, feedback=False, cert=False):
                data = {"full_name": name, "father_name": "Demo Parent", "email": f"demo{n}@example.com", "student_id": f"DEMO-{n:03d}",
                        "department": dept, "semester": 3, "consent": True}
                r, token, _ = s.register(event.pk, data, now=at)
                if checkin:
                    s.check_in(token=token, now=event.starts_at)
                if feedback:
                    s.submit_feedback(event.pk, data["student_id"], data["email"], 5, 4, "Demo feedback (private).")
                r.refresh_from_db()  # check-in changed the row
                if cert:
                    s.issue_certificate(r, now=event.starts_at + D(days=1))
                self.stdout.write(f"  {event.name[:34]:34} {data['student_id']:9} {r.status:10} {token}")
                return r

            self.stdout.write("Upcoming")
            ev("Open event A", "Competitions", D(days=9), D(days=-2), D(days=8), 60)
            ev("Opens in 3 hours", "Workshops", D(days=14), D(hours=3), D(days=13), 40)
            ev("Open event B", "Talks", D(days=5), D(days=-3), D(days=4), 80)
            full = ev("Full event", "Workshops", D(days=8), D(days=-5), D(days=6), 2)
            reg(full, 1, "Demo Student One", now - D(days=4))
            reg(full, 2, "Demo Student Two", now - D(days=4))
            ev("Registration closed", "Talks", D(days=1), D(days=-10), D(hours=-1), 50)
            self.stdout.write("Past")
            kinds = [("Talks", True), ("Workshops", True), ("Socials", False), ("Competitions", True), ("Talks", False), ("Workshops", False)]
            past = []
            for i, (cat, video) in enumerate(kinds):
                start = D(days=-25 - 30 * i)
                past.append(ev(f"Past event {i + 1}", cat, start, start - D(days=15), start - D(days=1), 60 + 10 * i,
                               video_url="https://example.com/recap" if video else ""))
            reg(past[0], 3, "Demo Student Three", past[0].registration_opens_at + D(hours=1), checkin=True)  # checked in, no feedback yet
            reg(past[1], 4, "Demo Student Four", past[1].registration_opens_at + D(hours=1), checkin=True, feedback=True)  # feedback sent, certificate claimable
            reg(past[1], 5, "Demo Student Five", past[1].registration_opens_at + D(hours=1), checkin=True, feedback=True, cert=True)
            reg(past[2], 6, "Demo Student Six", past[2].registration_opens_at + D(hours=1))  # registered, never checked in
            self.stdout.write("Switch combinations (past events)")
            reg_off = ev("Walk-ins only (registration off)", "Workshops", D(days=-5), D(days=-20), D(days=-6), 60, registration_enabled=False)
            for n, who in ((7, "Demo Walk-in One"), (8, "Demo Walk-in Two")):
                s.manual_attendance(reg_off.pk, {"student_id": f"DEMO-{n:03d}", "full_name": who, "email": f"demo{n}@example.com"}, now=reg_off.starts_at)
            no_fb = ev("Certificates without feedback", "Talks", D(days=-12), D(days=-30), D(days=-13), 60, feedback_enabled=False)
            reg(no_fb, 9, "Demo Student Nine", no_fb.registration_opens_at + D(hours=1), checkin=True, cert=True)
            no_cert = ev("Feedback without certificates", "Talks", D(days=-18), D(days=-35), D(days=-19), 60, certificates_enabled=False)
            reg(no_cert, 10, "Demo Student Ten", no_cert.registration_opens_at + D(hours=1), checkin=True, feedback=True)
            ev("Everything off (gallery only)", "Socials", D(days=-40), D(days=-60), D(days=-41), 60,
               registration_enabled=False, feedback_enabled=False, certificates_enabled=False)
            for title, kind, name, email in (("Intro to Git night", "Workshop", "Demo Student One", "demo1@example.com"),
                                             ("Inter-department quiz", "Competition", "", ""),
                                             ("Alumni career talk", "Talk", "Demo Student Three", "")):
                s.submit_idea({"title": title, "description": "Demo idea (private): a short description of what could run and why.",
                               "event_type": kind, "name": name, "email": email})
            if opts["with_testimonials"]:
                Testimonial.objects.create(quote="Clear, friendly and well organised. I learned something new in an hour.", attribution="A student", rating=5, approved=True)
                Testimonial.objects.create(quote="Registration took a minute and check-in was quick.", attribution="A student", rating=5, approved=True)
        self.stdout.write(self.style.SUCCESS("Demo data ready."))
