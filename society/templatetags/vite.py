"""{% vite_assets 'ts/main.ts' %}: script and style tags for a Vite entry.

Development: points at the Vite dev server (VITE_DEV_SERVER). Production: reads the build
manifest written by `npm run build` into static_build/.vite/manifest.json."""
import json

from django import template
from django.conf import settings
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

register = template.Library()
_manifest_cache: dict | None = None


def _manifest() -> dict:
    global _manifest_cache
    if _manifest_cache is None or settings.DEBUG:
        path = settings.VITE_BUILD_DIR / ".vite" / "manifest.json"
        if not path.exists():
            raise RuntimeError(f"{path} is missing. Run `npm run build` (or start `npm run dev` and set VITE_DEV_SERVER).")
        _manifest_cache = json.loads(path.read_text(encoding="utf-8"))
    return _manifest_cache


@register.simple_tag
def vite_assets(entry: str):
    if settings.VITE_DEV_SERVER:
        base = settings.VITE_DEV_SERVER.rstrip("/")
        return format_html(
            '<script type="module" src="{0}/static/@vite/client"></script>'
            '<script type="module" src="{0}/static/{1}"></script>',
            base,
            entry,
        )
    chunk = _manifest()[f"{entry}"]
    # Plain Vite names, NOT static(): Vite already puts a content hash in every file name, and its lazy chunks import
    # the entry by that name. Django's manifest storage serves the entry under a second, re-hashed URL, so the browser
    # ran the whole app twice (every toggle fired twice: theme, menu...).
    def url(name: str) -> str:
        return settings.STATIC_URL + name
    css = format_html_join("", '<link rel="stylesheet" href="{}">', ((url(f),) for f in chunk.get("css", [])))
    js = format_html('<script type="module" src="{}"></script>', url(chunk["file"]))
    return mark_safe(css + js)
