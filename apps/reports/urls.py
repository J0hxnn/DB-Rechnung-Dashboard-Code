from django.urls import path

from . import views, views_stufen, views_tabelle

urlpatterns = [
    path(
        "auswertung/produkte/vergleich/",
        views.schluesselvergleich,
        name="schluesselvergleich",
    ),
    path(
        "auswertung/produkte/<int:artikel_id>/ads/",
        views.produkt_ads,
        name="produkt_ads",
    ),
    path(
        "auswertung/positionen/",
        views.drilldown_positionen,
        name="drilldown_positionen",
    ),
    path(
        "auswertung/quelle/<int:pk>/", views.drilldown_quelle, name="drilldown_quelle"
    ),
    path("auswertung/monatsreview/", views.monatsreview, name="monatsreview"),
    path(
        "auswertung/monatsreview/<int:pk>/",
        views.monatsreview,
        name="monatsreview_periode",
    ),
    path("auswertung/produkte/", views.produkte, name="produkte"),
    path(
        "auswertung/produkte.xlsx", views.produkte_xlsx_download, name="produkte_xlsx"
    ),
    path("auswertung/kennzahlen.xlsx", views.kennzahlen_export, name="kennzahlen_xlsx"),
    path("auswertung/ranglisten.xlsx", views.ranglisten_xlsx, name="ranglisten_xlsx"),
    path("auswertung/plan/", views.plan_hochladen, name="plan_hochladen"),
    path("auswertung/diagramme/", views.diagramme, name="diagramme"),
    path("", views.startseite, name="startseite"),
    path("auswertung/ranglisten/", views.ranglisten, name="ranglisten"),
    path("auswertung/tabelle/", views_tabelle.tabelle, name="tabelle"),
    path("auswertung/ueberblick/", views_tabelle.ueberblick, name="ueberblick"),
    path(
        "auswertung/ueberblick.xlsx",
        views_tabelle.ueberblick_export,
        name="ueberblick_export",
    ),
    path("auswertung/stufen/", views_stufen.stufen, name="stufen"),
    path(
        "auswertung/tabelle.xlsx", views_tabelle.tabelle_export, name="tabelle_export"
    ),
]
