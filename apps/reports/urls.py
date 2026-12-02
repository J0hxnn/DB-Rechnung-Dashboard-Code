from django.urls import path

from . import views

urlpatterns = [path("auswertung/ranglisten/", views.ranglisten, name="ranglisten")]
