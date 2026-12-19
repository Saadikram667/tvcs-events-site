"""{% site_contacts as C %}: the contact details that are really configured (never a [placeholder]); see society.content.contacts."""
from django import template
from django.db import DatabaseError

from ..content import contacts

register = template.Library()
_NONE = {"email": None, "instagram": None, "linkedin": None, "place": None}


@register.simple_tag
def site_contacts() -> dict:
    """{email, instagram, linkedin: {label, href} | None, place: {label} | None}. The page still loads if the table cannot be read."""
    try:
        return contacts()
    except DatabaseError:
        return dict(_NONE)
