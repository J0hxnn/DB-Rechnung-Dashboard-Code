from django.urls import path

from . import views, views_tabelle

urlpatterns = [
    path("auswertung/kennzahlen.xlsx", views.kennzahlen_export, name="kennzahlen_xlsx"),
    path("auswertung/ranglisten.xlsx", views.ranglisten_xlsx, name="ranglisten_xlsx"),
    path("auswertung/plan/", views.plan_hochladen, name="plan_hochladen"),
    path("auswertung/diagramme/", views.diagramme, name="diagramme"),
    path("", views.startseite, name="startseite"),
    path("auswertung/ranglisten/", views.ranglisten, name="ranglisten"),
    path("auswertung/tabelle/", views_tabelle.tabelle, name="tabelle"),
    path(
        "auswertung/tabelle.xlsx", views_tabelle.tabelle_export, name="tabelle_export"
    ),
]
