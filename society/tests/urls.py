"""Isolated URL conf so media tests do not depend on other apps' routes."""
from django.urls import include, path

urlpatterns = [path("", include("society.urls"))]
