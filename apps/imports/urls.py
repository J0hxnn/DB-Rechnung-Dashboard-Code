from django.urls import path

from . import views

urlpatterns = [
    path("perioden/", views.perioden, name="perioden"),
    path(
        "perioden/<int:pk>/abschliessen/",
        views.periode_abschliessen,
        name="periode_abschliessen",
    ),
    path(
        "perioden/<int:pk>/wiederoeffnen/",
        views.periode_wiederoeffnen,
        name="periode_wiederoeffnen",
    ),
    path("perioden/<int:pk>/stand/", views.periode_stand, name="periode_stand"),
]
