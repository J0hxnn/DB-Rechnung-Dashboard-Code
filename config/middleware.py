"""Echte Client-IP hinter dem Caddy-Proxy (T-039)."""

import time
from collections.abc import Callable

from django.conf import settings
from django.contrib.auth import logout
from django.http import HttpRequest, HttpResponse


class ClientIpMiddleware:
    """Setzt REMOTE_ADDR aus dem letzten Eintrag von X-Forwarded-For, aber nur wenn die
    Anfrage von einem vertrauten Proxy (``TRUSTED_PROXIES``) kommt. Caddy hängt die
    Adresse des Verbindungspartners hinten an; vom Client mitgeschickte Einträge stehen
    davor und werden ignoriert."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        trusted = getattr(settings, "TRUSTED_PROXIES", ())
        if trusted and request.META.get("REMOTE_ADDR") in trusted:
            xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
            if xff:
                request.META["REMOTE_ADDR"] = xff.split(",")[-1].strip()
        return self.get_response(request)


class NoStoreMiddleware:
    """Cache-Control: no-store auf allen Antworten der Anwendung (Datenseiten, Downloads).
    Statische Dateien liefert Caddy aus und sind davon nicht betroffen (T-038)."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        response.headers["Cache-Control"] = "no-store"
        return response


INAKTIVITAET_SEKUNDEN = 30 * 60
MAX_DAUER_SEKUNDEN = 10 * 60 * 60


class SessionLifetimeMiddleware:
    """Serverseitige Zeitlimits (T-035): 30 Minuten Inaktivität, spätestens 10 Stunden
    nach dem Login. Läuft nach der AuthenticationMiddleware. Der Anmeldezeitpunkt wird bei
    der ersten Anfrage einer angemeldeten Session festgehalten (Django erneuert die
    Session-ID beim Login selbst)."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.user.is_authenticated:
            jetzt = time.time()
            login_at = request.session.setdefault("login_at", jetzt)
            zuletzt = request.session.get("letzte_aktivitaet", login_at)
            if (
                jetzt - float(login_at) > MAX_DAUER_SEKUNDEN
                or jetzt - float(zuletzt) > INAKTIVITAET_SEKUNDEN
            ):
                logout(request)  # leert die Session serverseitig
            else:
                request.session["letzte_aktivitaet"] = jetzt
        return self.get_response(request)
