"""Generische Pflegeseiten: Liste, Neu, Ändern. Änderungen nur per POST (mit CSRF-Schutz).

Das Änderungsprotokoll schreiben die bestehenden Signale (apps.imports.protokoll) beim
Speichern; der Nutzer kommt aus AktuellerNutzerMiddleware.
"""

import re
from typing import Any

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .formulare import PflegeFormular
from .seite import Pflegeseite
from .seiten import SEITEN
from .suche import MAX_TREFFER, MIN_ZEICHEN, suche


def _seite(slug: str) -> Pflegeseite:
    try:
        return SEITEN[slug]
    except KeyError:
        raise Http404("Unbekannte Pflegeseite") from None


def _formularklasse(seite: Pflegeseite) -> type[forms.ModelForm]:
    basis = seite.formular or PflegeFormular
    meta = type(
        "Meta",
        (),
        {"model": seite.modell, "fields": seite.felder, "labels": seite.beschriftung},
    )
    return type(f"{seite.modell.__name__}Formular", (basis,), {"Meta": meta})


def _zeile(objekt: Any, spalten: tuple[tuple[str, str], ...]) -> list[Any]:
    return [getattr(objekt, name) for _, name in spalten]


@login_required
@require_http_methods(["GET"])
def uebersicht(request: HttpRequest) -> HttpResponse:
    return render(request, "pflege/uebersicht.html", {"seiten": SEITEN.values()})


@login_required
@never_cache
@require_http_methods(["GET"])
def liste(request: HttpRequest, slug: str) -> HttpResponse:
    seite = _seite(slug)
    zeilen = [
        (o.pk, _zeile(o, seite.spalten)) for o in seite.modell._default_manager.all()
    ]
    return render(
        request,
        "pflege/liste.html",
        {
            "seite": seite,
            "ueberschriften": [u for u, _ in seite.spalten],
            "zeilen": zeilen,
        },
    )


def _bearbeiten(
    request: HttpRequest, seite: Pflegeseite, objekt: Any | None
) -> HttpResponse:
    daten = request.POST if request.method == "POST" else None
    form = _formularklasse(seite)(daten, instance=objekt)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(
            request,
            f"{seite.einzahl} gespeichert." if objekt else f"{seite.einzahl} angelegt.",
        )
        return redirect("pflege:liste", slug=seite.slug)
    return render(
        request,
        "pflege/formular.html",
        {"seite": seite, "form": form, "objekt": objekt},
    )


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def neu(request: HttpRequest, slug: str) -> HttpResponse:
    return _bearbeiten(request, _seite(slug), None)


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def aendern(request: HttpRequest, slug: str, pk: int) -> HttpResponse:
    seite = _seite(slug)
    return _bearbeiten(request, seite, get_object_or_404(seite.modell, pk=pk))


_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


@login_required
@never_cache
@require_http_methods(["GET"])
def artikel_suche(request: HttpRequest) -> HttpResponse:
    """Treffer für das Artikel-Suchfeld (HTMX): höchstens 20 Artikel als Knopfliste.

    `ziel`/`anzeige` sind die Ids der Felder, die das Skript beim Anklicken füllt; `modus=nummer`
    liefert die Artikelnummer (SKU-Feld), sonst die Artikel-Id. Der Suchtext kommt als `q`
    oder, wenn das Feld selbst `sku` heißt, als `sku`.
    """
    ziel = request.GET.get("ziel", "")
    anzeige = request.GET.get("anzeige", "")
    if not _ID.match(ziel) or (anzeige and not _ID.match(anzeige)):
        return HttpResponse("Ungültige Anfrage", status=400)
    text = request.GET.get("q") or request.GET.get("sku") or ""
    artikel, mehr = suche(text)
    return render(
        request,
        "pflege/_artikel_treffer.html",
        {
            "artikel": artikel,
            "mehr": mehr,
            "zu_kurz": len(text.strip()) < MIN_ZEICHEN,
            "ziel": ziel,
            "anzeige": anzeige,
            "modus": "nummer" if request.GET.get("modus") == "nummer" else "pk",
            "max": MAX_TREFFER,
        },
    )
