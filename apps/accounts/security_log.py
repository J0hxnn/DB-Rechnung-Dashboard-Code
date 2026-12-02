"""Sicherheits-Protokoll (T-042).

Eine Zeile je Ereignis im Logger "security", Format ``ereignis=... schluessel=wert``.
Regeln: keine Passwörter, keine Session-IDs, Zeilenumbrüche und Steuerzeichen in
Nutzereingaben werden neutralisiert, Werte werden gekürzt.
"""

import logging
import re

from django.views.csrf import csrf_failure as django_csrf_failure

logger = logging.getLogger("security")

_STEUERZEICHEN = re.compile(r"[\x00-\x1f\x7f  ]")
_MAX_LAENGE = 200


def bereinigen(wert) -> str:
    """Steuerzeichen (inkl. Zeilenumbrüche) ersetzen, damit keine Logzeilen gefälscht werden."""
    text = _STEUERZEICHEN.sub(lambda m: f"\\x{ord(m.group()):02x}", str(wert))
    if len(text) > _MAX_LAENGE:
        text = text[:_MAX_LAENGE] + "…"
    return text


def ereignis(name: str, **felder) -> None:
    teile = [f"ereignis={bereinigen(name)}"]
    for schluessel, wert in felder.items():
        if wert is None:
            continue
        teile.append(f'{schluessel}="{bereinigen(wert)}"')
    logger.info(" ".join(teile))


def _ip(request) -> str | None:
    return request.META.get("REMOTE_ADDR") if request is not None else None


def login_erfolgreich(request, user) -> None:
    ereignis("login_erfolgreich", nutzer=user.get_username(), ip=_ip(request))


def login_fehlgeschlagen(request, benutzername) -> None:
    ereignis("login_fehlgeschlagen", nutzer=benutzername, ip=_ip(request))


def logout(request, user) -> None:
    ereignis("logout", nutzer=user.get_username() if user else None, ip=_ip(request))


def passwort_geaendert(request, user) -> None:
    ereignis("passwort_geaendert", nutzer=user.get_username(), ip=_ip(request))


def sperre(benutzername, ip=None) -> None:
    ereignis("sperre", nutzer=benutzername, ip=ip)


def entsperrung(benutzername, wer=None) -> None:
    ereignis("entsperrung", nutzer=benutzername, durch=wer)


def upload(user, dateiname, sha256, ergebnis, request=None) -> None:
    ereignis(
        "upload",
        nutzer=user.get_username() if user else None,
        datei=dateiname,
        sha256=sha256,
        ergebnis=ergebnis,
        ip=_ip(request),
    )


def zugriff_abgelehnt(request, status) -> None:
    user = getattr(request, "user", None)
    name = (
        user.get_username() if user is not None and user.is_authenticated else "anonym"
    )
    ereignis(
        "zugriff_abgelehnt",
        nutzer=name,
        pfad=request.path,
        status=status,
        ip=_ip(request),
    )


def csrf_failure(request, reason="", **kwargs):
    ereignis("csrf_fehler", pfad=request.path, grund=reason, ip=_ip(request))
    return django_csrf_failure(request, reason=reason, **kwargs)


class SecurityLogMiddleware:
    """Protokolliert abgelehnte Zugriffe (HTTP 403)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if response.status_code == 403:
            zugriff_abgelehnt(request, 403)
        return response
