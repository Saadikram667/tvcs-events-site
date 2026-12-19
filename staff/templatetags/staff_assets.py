from django import template
from django.conf import settings
from django.utils.safestring import mark_safe

from society.templatetags.vite import vite_assets

register = template.Library()


@register.simple_tag
def staff_assets():
    """Vite tags for the staff pages. In DEBUG a missing build only leaves the page unstyled; in production it raises."""
    try:
        return vite_assets("ts/staff.ts")
    except (KeyError, RuntimeError):
        if settings.DEBUG:
            return mark_safe("")
        raise
