from django.urls import path

from . import views

app_name = "pflege"

urlpatterns = [
    path("", views.uebersicht, name="uebersicht"),
    path("artikel-suche/", views.artikel_suche, name="artikel_suche"),
    path("<slug:slug>/", views.liste, name="liste"),
    path("<slug:slug>/neu/", views.neu, name="neu"),
    path("<slug:slug>/<int:pk>/", views.aendern, name="aendern"),
]
