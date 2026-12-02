"""URL-Konf nur fuer Tests: echte URLs plus eine geschuetzte Beispielseite."""

from django.http import HttpResponse
from django.urls import path

from config.urls import urlpatterns as echte

urlpatterns = [
    *echte,
    path("geschuetzt/<int:pk>/", lambda request, pk: HttpResponse("geheim")),
]
