from django.http import HttpRequest, HttpResponse
from django.urls import path


def boom(request: HttpRequest) -> HttpResponse:
    raise RuntimeError("geheim /Users/x/app.py SELECT * FROM users")


urlpatterns = [path("boom/", boom)]
