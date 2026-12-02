from django.urls import path

from . import views

urlpatterns = [
    path("auswertung/ranglisten/", views.ranglisten, name="ranglisten"),
    path(
        "auswertung/positionen/",
        views.drilldown_positionen,
        name="drilldown_positionen",
    ),
    path(
        "auswertung/quelle/<int:pk>/", views.drilldown_quelle, name="drilldown_quelle"
    ),
]
