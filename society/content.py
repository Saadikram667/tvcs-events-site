"""The wording on the public pages that staff can edit in Admin > Content.

Every editable piece is listed once in SECTIONS (key, label, kind, default). Templates read them as {{ T.key }}
(see society.context.site): the saved value if there is one, otherwise the default, which is the "[...]" placeholder.
Saving an empty value removes the override, so the placeholder comes back. Only keys listed here can be saved."""
import re
from dataclasses import dataclass
from urllib.parse import urlparse

from django.db import DatabaseError

from .models import SiteText

LINE, TEXT, LIST = "line", "text", "list"
MAX = {LINE: 150, TEXT: 600, LIST: 1500}
DEPT_MAX, DEPT_COUNT = 100, 40  # events.Registration.department is 100 characters


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    kind: str
    default: str = ""
    max: int = 0

    @property
    def limit(self) -> int:
        return self.max or MAX[self.kind]


def _f(key, label, kind, default, max=0):
    return Field(key, label, kind, default, max)


_HIST = [
    ("How the society started", "[Milestone: how the society started]", "[One or two sentences about it.]"),
    ("The first big event", "[Milestone: the first big event]", "[One or two sentences about it.]"),
    ("A contest win, award or partnership", "[Milestone: a contest win, award or partnership]",
     "[Who won or joined us, and what they achieved.]"),
    ("This year", "[Milestone: this year]", "[One or two sentences about it.]"),
]


def _history():
    out = []
    for i, (what, title, text) in enumerate(_HIST, 1):
        out += [_f(f"hist_{i}_year", f"Story {i} ({what}): year", LINE, "[YEAR]", 20),
                _f(f"hist_{i}_title", f"Story {i} ({what}): heading", LINE, title),
                _f(f"hist_{i}_text", f"Story {i} ({what}): description", TEXT, text)]
    return out


# (id, title shown in admin, where it appears, fields)
SECTIONS = [
    ("society", "Society page: introduction and mission", "Our Society page, top and Mission sections", [
        _f("society_lead", "Introduction under the society name", TEXT, "[One or two sentences: who you are, what you run, and why your events matter to students.]"),
        _f("why_text", "Why we exist (our motive)", TEXT, "[Our motive in two or three sentences: the gap we saw and why we started this society.]"),
        _f("mission_text", "Our mission", TEXT, "[Mission: one or two sentences about what the society sets out to do.]"),
        _f("goal_1", "Main goal 1", LINE, "[Goal 1, for example: teach practical skills beyond the syllabus]"),
        _f("goal_2", "Main goal 2", LINE, "[Goal 2, for example: connect students with industry]"),
        _f("goal_3", "Main goal 3", LINE, "[Goal 3, for example: build a friendly community]"),
        _f("offer_1", "What we offer students 1", LINE, "[Workshops and talks]"),
        _f("offer_2", "What we offer students 2", LINE, "[Contests and hackathons]"),
        _f("offer_3", "What we offer students 3", LINE, "[Certificates you can verify]"),
    ]),
    ("story", "Society page: our story and future plans", "Our Society page, Story and Future plans", [
        *_history(),
        _f("plan_1", "Future plan 1", LINE, "[Plan 1: how we want to improve our events]"),
        _f("plan_2", "Future plan 2", LINE, "[Plan 2: how we want to grow the society]"),
        _f("plan_3", "Future plan 3", LINE, "[Plan 3: a new space, partnership or programme]"),
    ]),
    ("team", "Team page: the line under each group", "Our Society page, Our Team. People themselves are in the Team tab", [
        _f("team_chair_intro", "Under Chairperson", LINE, "[One line: who leads the society and how the chairperson is chosen.]"),
        _f("team_elective_intro", "Under Elective members", LINE, "[One line: what elective members are and how a student becomes one.]"),
        _f("team_selected_intro", "Under Selected members", LINE, "[One line: who the selected members are and how they were chosen.]"),
        _f("team_volunteer_intro", "Under Volunteers", LINE, "[One line: how volunteers help at events and how to join them.]"),
    ]),
    ("contact", "Contact details", "Our Society page (Contact the society head) and the footer of every page", [
        _f("contact_blurb", "Sentence above the contact list", TEXT, "[Questions about an event, a sponsorship or the society? Say how fast the head replies.]"),
        _f("head_name", "Society head: full name", LINE, "[HEAD'S FULL NAME]", 80),
        _f("head_role", "Society head: post", LINE, "[POST, e.g. President]", 80),
        _f("contact_email", "Email", LINE, "[EMAIL]", 120),
        _f("contact_phone", "Phone", LINE, "[PHONE]", 40),
        _f("contact_instagram", "Instagram (a https link or @name)", LINE, "[@INSTAGRAM]", 200),
        _f("contact_linkedin", "LinkedIn (a https link)", LINE, "[@LINKEDIN]", 200),
        _f("contact_place", "Room or office, and the hours someone is there", LINE, "[ROOM OR OFFICE]"),
    ]),
    ("faq", "Questions students ask: answers", "Our Society page, Questions and answers (the fixed answers stay as they are)", [
        _f("faq_who", "What is the society and who runs it?", TEXT, "[Who we are and who runs the events, for example a student team led by a president and advised by a faculty member. See the team above.]"),
        _f("faq_eligible", "Who can take part?", TEXT, "[Which students can join in: all departments or only some, and any year or semester limits.]"),
        _f("faq_membership", "Is there a membership, and how do I join?", TEXT, "[Say whether there is a membership, its cost and how to join. This site has no membership sign-up: students register for each event with their Student ID/ARN number.]"),
        _f("faq_cost", "Do events cost anything?", TEXT, "[Say whether events are free or paid, and how to pay.]"),
        _f("faq_volunteer", "How can I volunteer or join the team?", TEXT, "[How students can help organise events, and when the team recruits.]"),
    ]),
    ("privacy", "Privacy notice and registration form", "Privacy page and the note under the registration form", [
        _f("privacy_updated", "Privacy notice: last updated (a date)", LINE, "[DATE]", 40),
        _f("reason_father", "Why we ask for the father's name", LINE, "[REASON]", 200),
        _f("reason_dept", "Why we ask for department and semester", LINE, "[REASON]", 200),
        _f("privacy_retention", "How long details are kept", TEXT, "[RETENTION PERIOD, for example until [MONTHS] months after the event]"),
        _f("departments", "Departments in the registration list (one per line)", LIST, ""),
    ]),
]

FIELDS = {f.key: f for _, _, _, fields in SECTIONS for f in fields}


def clean(field: Field, value: str):
    """(clean value, error). An empty clean value means: remove the override."""
    from . import media_rules as rules
    if field.kind == LIST:
        rows, seen = [], set()
        for line in value.splitlines():  # split first: clean_text strips line breaks
            line = " ".join(rules.clean_text(line).split())
            if line and line.casefold() not in seen:
                seen.add(line.casefold())
                rows.append(line)
        if len(rows) > DEPT_COUNT:
            return "", f"At most {DEPT_COUNT} lines."
        if any(len(r) > DEPT_MAX for r in rows):
            return "", f"Each line at most {DEPT_MAX} characters."
        return "\n".join(rows), ""
    spaced = value.replace("\r", " ").replace("\n", " ").replace("\t", " ")  # before clean_text, which deletes them
    v = " ".join(rules.clean_text(spaced).split())  # one paragraph: line breaks and runs of spaces collapse
    if len(v) > field.limit:
        return "", f"At most {field.limit} characters."
    return v, ""


class Texts:
    """Template lookup {{ T.key }}: loads every saved value with one query, on first use, once per request."""

    def __init__(self):
        self._saved = None

    def saved(self) -> dict:
        if self._saved is None:
            try:
                self._saved = dict(SiteText.objects.values_list("key", "value"))
            except DatabaseError:  # the page must still render if the table cannot be read
                self._saved = {}
        return self._saved

    def __getitem__(self, key):
        f = FIELDS.get(key)
        if f is None:
            raise KeyError(key)  # Django then reports the template variable as invalid instead of showing nothing
        return self.saved().get(key) or f.default


def department_list() -> list[str]:
    """Departments saved in Admin > Content, or [] to use the DEPARTMENTS setting."""
    try:
        raw = SiteText.objects.filter(key="departments").values_list("value", flat=True).first() or ""
    except DatabaseError:
        return []
    return [d for d in raw.splitlines() if d.strip()]


# --------------------------------------------------------------------------- contact details for the footer and contact page

_HANDLE = re.compile(r"[A-Za-z0-9._]{1,30}")
_PATH = re.compile(r"/[A-Za-z0-9_%.\-]+(?:/[A-Za-z0-9_%.\-]+)*")


def _configured(key: str) -> str:
    """The saved value, or "" when nothing is saved, it still equals the default, or it is a [placeholder]."""
    v = " ".join(Texts().saved().get(key, "").split())
    return "" if not v or v == FIELDS[key].default or re.fullmatch(r"\[.*\]", v) else v


def _instagram(v: str):
    m = _HANDLE.fullmatch(v.removeprefix("@"))
    user = m.group(0) if m else None
    if user is None:
        u = urlparse(v)
        parts = [p for p in u.path.split("/") if p]
        if u.scheme == "https" and (u.hostname or "").lower() in ("instagram.com", "www.instagram.com") and parts and _HANDLE.fullmatch(parts[0]):
            user = parts[0]
    return {"label": f"@{user}", "href": f"https://www.instagram.com/{user}/"} if user else None


def _linkedin(v: str):
    u = urlparse(v)
    if u.scheme == "https" and (u.hostname or "").lower() in ("linkedin.com", "www.linkedin.com") and _PATH.fullmatch(u.path.rstrip("/") or "/"):
        return {"label": "LinkedIn", "href": f"https://www.linkedin.com{u.path.rstrip('/')}/"}
    return None


def contacts() -> dict:
    """What the page may show as links: only values that are really filled in and valid (https or mailto). Never a placeholder."""
    from events.services import MAIL_RE

    email, place = _configured("contact_email").lower(), _configured("contact_place")
    insta, linked = _configured("contact_instagram"), _configured("contact_linkedin")
    return {
        "email": {"label": email, "href": f"mailto:{email}"} if email and len(email) <= 254 and MAIL_RE.match(email) else None,
        "instagram": _instagram(insta) if insta else None,
        "linkedin": _linkedin(linked) if linked else None,
        "place": {"label": place} if place else None,
    }
