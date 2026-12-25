from django.urls import path

from . import views as v

app_name = "events"
urlpatterns = [
    # public
    path("csrf/", v.csrf),
    path("meta/", v.meta),
    path("viewer/", v.viewer),
    path("events/", v.events_list),
    path("events/<int:pk>/", v.event_detail),
    path("registrations/", v.registrations),
    path("tickets/recover/", v.ticket_recover),
    path("tickets/recover/redeem/", v.ticket_redeem),
    path("feedback/", v.feedback_submit),
    path("certificates/claim/", v.certificate_claim),
    path("ideas/", v.idea_submit),
    path("verify/<str:public_id>/", v.verify),
    path("testimonials/", v.testimonials_public),
    # staff
    path("staff/me/", v.staff_me),
    path("staff/events/", v.staff_events),
    path("staff/events/<int:pk>/", v.staff_event),
    path("staff/events/<int:pk>/registrations/", v.staff_event_registrations),
    path("staff/events/<int:pk>/registrations/export.csv", v.staff_export),
    path("staff/events/<int:pk>/certificates/bulk-issue/", v.staff_bulk_issue),
    path("staff/registrations/<int:pk>/cancel/", v.staff_cancel),
    path("staff/registrations/<int:pk>/promote/", v.staff_promote),
    path("staff/check-in/", v.staff_check_in),
    path("staff/events/<int:pk>/attendance/", v.staff_attendance),
    path("staff/ideas/", v.staff_ideas),
    path("staff/ideas/<int:pk>/", v.staff_idea),
    path("staff/feedback/", v.staff_feedback),
    path("staff/feedback/<int:pk>/", v.staff_feedback_delete),
    path("staff/certificates/", v.staff_certificates),
    path("staff/certificates/<int:pk>/revoke/", v.staff_cert_revoke),
    path("staff/certificates/<int:pk>/restore/", v.staff_cert_restore),
    path("staff/testimonials/", v.staff_testimonials),
    path("staff/testimonials/<int:pk>/", v.staff_testimonial),
    path("staff/audit-log/", v.staff_audit_log),
]
