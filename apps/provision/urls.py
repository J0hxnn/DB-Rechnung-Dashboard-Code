from django.urls import path

from . import views

app_name = "provision"

urlpatterns = [
    path("", views.liste, name="liste"),
    path("abgleich/", views.abgleich, name="abgleich"),
    path("neu/", views.hochladen, name="hochladen"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/uebernehmen/", views.uebernehmen, name="uebernehmen"),
    path("<int:pk>/verwerfen/", views.verwerfen, name="verwerfen"),
    path("<int:pk>/zuruecknehmen/", views.zuruecknehmen, name="zuruecknehmen"),
]
