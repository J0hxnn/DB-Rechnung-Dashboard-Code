from django.urls import path

from . import views

app_name = "imports"

urlpatterns = [
    path("", views.hochladen, name="hochladen"),
    path("protokoll/", views.protokoll, name="protokoll"),
    path("datei/<str:token>/", views.originaldatei, name="originaldatei"),
    path("<int:pk>/", views.vorschau, name="vorschau"),
    path("<int:pk>/uebernehmen/", views.uebernehmen, name="uebernehmen"),
    path("<int:pk>/verwerfen/", views.verwerfen, name="verwerfen"),
    path("<int:pk>/zuruecknehmen/", views.zuruecknehmen, name="zuruecknehmen"),
    path("<int:pk>/fehlerliste.xlsx", views.fehlerliste, name="fehlerliste"),
]
