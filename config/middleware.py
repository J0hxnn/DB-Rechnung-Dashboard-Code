"""Echte Client-IP hinter dem Caddy-Proxy (T-039)."""

import ipaddress
import time
from collections.abc import Callable

from django.conf import settings
from django.contrib.auth import logout
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpRequest, HttpResponse


class ClientIpMiddleware:
    """Setzt REMOTE_ADDR auf die echte Client-IP aus X-Forwarded-For (T-039).

    ``TRUSTED_PROXIES`` sind IP-Adressen oder Netze (CIDR, z. B. ``172.16.0.0/12`` oder
    ``fd00::/8``), von denen vertrauenswürdige Proxys (Caddy, auch mehrere hintereinander)
    ankommen. Nur wenn die Verbindung von dort kommt, wird der Header gelesen, und zwar von
    rechts nach links: Einträge, die selbst aus vertrauten Netzen stammen (weitere Proxys),
    werden übersprungen, der erste fremde Eintrag ist der Client. Was ein Client vorn in den
    Header schreibt, zählt nie. Ungültige Einträge im Header werden ignoriert; ist nichts
    verwertbar, bleibt REMOTE_ADDR unverändert. Ungültige Konfiguration bricht den Start ab.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response
        self.vertraut = []
        for eintrag in getattr(settings, "TRUSTED_PROXIES", ()):
            try:
                self.vertraut.append(
                    ipaddress.ip_network(eintrag.strip(), strict=False)
                )
            except ValueError:
                raise ImproperlyConfigured(
                    f"TRUSTED_PROXIES: {eintrag!r} ist weder IP-Adresse noch Netz (CIDR)"
                ) from None

    def _vertraut(self, adresse: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
        return any(
            adresse in netz for netz in self.vertraut if netz.version == adresse.version
        )

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if self.vertraut:
            try:
                direkt = ipaddress.ip_address(request.META.get("REMOTE_ADDR", ""))
            except ValueError:
                direkt = None
            if direkt is not None and self._vertraut(direkt):
                for roh in reversed(
                    request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")
                ):
                    try:
                        adresse = ipaddress.ip_address(roh.strip())
                    except ValueError:
                        continue
                    if not self._vertraut(adresse):
                        request.META["REMOTE_ADDR"] = str(adresse)
                        break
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
