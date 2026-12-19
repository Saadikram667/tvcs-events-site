from django.urls import include, path

from . import content_views, site_views, views

app_name = "society"
urlpatterns = [
    path("", views.index, name="index"),
    path("api/v1/media/", include("society.media_urls")),
    path("api/v1/team/public/", views.team_public, name="team-public"),
    path("api/v1/team/", include("society.team_urls")),
    path("api/v1/site/", site_views.public, name="site-public"),
    path("api/v1/site/staff/", site_views.staff, name="site-staff"),
    path("api/v1/content/", content_views.content, name="content"),
]
