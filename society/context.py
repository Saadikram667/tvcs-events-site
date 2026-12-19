from django.conf import settings

from .content import Texts


def site(request):
    # T: the editable wording ({{ T.contact_email }}); it reads the database only when a template asks for a value.
    return {"SOCIETY_TIMEZONE": settings.SOCIETY_TIMEZONE, "DEMO_MODE": settings.DEMO_MODE,
            "MEDIA_VIDEO_MAX_MIB": settings.MEDIA_VIDEO_MAX_MIB, "T": Texts()}
