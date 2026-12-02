from django.urls import path

from . import views

urlpatterns = [
    path("auswertung/diagramme/", views.diagramme, name="diagramme"),
    path("", views.startseite, name="startseite"),
    path("auswertung/ranglisten/", views.ranglisten, name="ranglisten"),
]
