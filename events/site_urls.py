from django.urls import path

from . import cron, site_views as s

urlpatterns = [
    path("verify/<str:public_id>/", s.verify_redirect),
    path("ticket/recover/<str:token>/", s.recover_redirect),
    path("certificates/<str:public_id>.pdf", s.certificate_pdf),
    path("cron/outbox/", cron.outbox),
    path("cron/reminders/", cron.reminders),
    path("cron/retention/", cron.retention),
    path("cron/daily/", cron.daily),
]
