from django.contrib.auth import authenticate, login, logout
from django.http import HttpRequest, HttpResponse
from django.urls import path


def anmelden(request: HttpRequest) -> HttpResponse:
    user = authenticate(request, username=request.POST["u"], password=request.POST["p"])
    if user is None:
        return HttpResponse(status=401)
    login(request, user)
    return HttpResponse("ok")


def abmelden(request: HttpRequest) -> HttpResponse:
    logout(request)
    return HttpResponse("weg")


def geschuetzt(request: HttpRequest) -> HttpResponse:
    if not request.user.is_authenticated:
        return HttpResponse("login", status=302)
    return HttpResponse("daten")


urlpatterns = [
    path("anmelden/", anmelden),
    path("abmelden/", abmelden),
    path("daten/", geschuetzt),
]
