from django.urls import path

from . import team_views as v

urlpatterns = [
    path("", v.collection, name="team-collection"),
    path("<int:pk>/", v.member, name="team-member"),
]
