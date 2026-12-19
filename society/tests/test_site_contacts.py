"""The footer contact tag: placeholders are hidden, valid values are links, unsafe values are never rendered."""
from django.template import Context, Template

from society.models import SiteText


def save(**kw):
    for k, v in kw.items():
        SiteText.objects.update_or_create(key=k, defaults={"value": v})


def footer() -> str:
    return Template("{% include 'partials/footer.html' %}").render(Context({}))


def test_placeholders_hide_the_whole_contact_column(db):
    save(contact_email="[EMAIL]", contact_instagram="[@INSTAGRAM]", contact_linkedin="[@LINKEDIN]", contact_place="[ROOM OR OFFICE]")
    html = footer()
    assert "Contact" not in html and "[" not in html and "foot-base" not in html and "Back to top" not in html


def test_valid_contacts_are_clickable_with_readable_labels(db):
    save(contact_email="hello@example.test", contact_instagram="@tv_society", contact_linkedin="https://www.linkedin.com/company/tv-society/",
         contact_place="Room 4, Block B")
    html = footer()
    assert '<a href="mailto:hello@example.test">hello@example.test</a>' in html
    assert 'href="https://www.instagram.com/tv_society/" target="_blank" rel="noopener noreferrer">Instagram' in html
    assert 'href="https://www.linkedin.com/company/tv-society/" target="_blank" rel="noopener noreferrer">LinkedIn' in html
    assert "<li>Room 4, Block B</li>" in html


def test_only_configured_entries_render_and_unsafe_hrefs_never_do(db):
    save(contact_email="hello@example.test", contact_instagram="javascript:alert(1)", contact_linkedin="http://www.linkedin.com/in/x",
         contact_place="[ROOM OR OFFICE]")
    html = footer()
    assert "mailto:hello@example.test" in html
    assert "javascript:" not in html and "linkedin" not in html.lower() and "Instagram" not in html and "ROOM" not in html


def test_privacy_page_links_the_email_only_when_configured(db):
    render = lambda: Template("{% include 'partials/privacy.html' %}").render(Context({"T": {}}))  # noqa: E731
    assert "Ask the organisers" in render()
    save(contact_email="hello@example.test")
    assert '<a href="mailto:hello@example.test">' in render()
