from django.urls import path

from . import views

urlpatterns = [
    path("auswertung/produkte/", views.produkte, name="produkte"),
    path(
        "auswertung/produkte.xlsx", views.produkte_xlsx_download, name="produkte_xlsx"
    ),
    path("auswertung/plan/", views.plan_hochladen, name="plan_hochladen"),
    path("auswertung/diagramme/", views.diagramme, name="diagramme"),
    path("", views.startseite, name="startseite"),
    path("auswertung/ranglisten/", views.ranglisten, name="ranglisten"),
]
