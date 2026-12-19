from django.urls import path

from . import team_views as v

urlpatterns = [
    path("", v.collection, name="team-collection"),
    path("groups/", v.groups, name="team-groups"),
    path("groups/order/", v.group_order, name="team-group-order"),
    path("groups/<int:pk>/", v.group, name="team-group"),
    path("<int:pk>/", v.member, name="team-member"),
]
