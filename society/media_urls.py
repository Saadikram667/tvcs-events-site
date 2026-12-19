from django.urls import path

from . import media_views as v

urlpatterns = [
    path("", v.public_list, name="media-list"),
    path("staff/", v.staff_list, name="media-staff-list"),
    path("sign/", v.sign, name="media-sign"),
    path("complete/", v.complete, name="media-complete"),
    path("<int:pk>/", v.item, name="media-item"),
]
