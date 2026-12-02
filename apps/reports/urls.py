from django.urls import path

from . import views

urlpatterns = [
    path("", views.startseite, name="startseite"),
    path("auswertung/ranglisten/", views.ranglisten, name="ranglisten"),
]
