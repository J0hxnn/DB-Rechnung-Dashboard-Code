from django.http import HttpRequest, HttpResponse
from django.urls import path
from django.views.decorators.http import require_POST

zaehler = {"n": 0}


@require_POST
def aendern(request: HttpRequest) -> HttpResponse:
    zaehler["n"] += 1  # steht stellvertretend für Login, Upload, Logout
    return HttpResponse("ok")


urlpatterns = [
    path("login/", aendern),
    path("upload/", aendern),
    path("logout/", aendern),
]
