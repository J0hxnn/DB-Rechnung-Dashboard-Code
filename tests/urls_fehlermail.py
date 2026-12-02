from django.http import HttpRequest, HttpResponse
from django.urls import path


def kaputt(request: HttpRequest) -> HttpResponse:
    kunde = (
        "anna.kunde@example.invalid"  # lokale Variable, darf nicht in der Mail stehen
    )
    raise RuntimeError(f"Test-Fehler ({len(kunde)})")


urlpatterns = [path("kaputt/", kaputt)]
