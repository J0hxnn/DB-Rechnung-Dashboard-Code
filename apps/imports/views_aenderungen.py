"""Änderungsprotokoll (T-107): schreibgeschützte Seite, filterbar, in Seiten.

Eigene Datei, damit `views.py` (Import, W4) unberührt bleibt. Das Import-Protokoll (T-067)
steht unter `import/protokoll/`; dies hier ist das Protokoll der Stammdaten- und
Regeländerungen.
"""

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from .models import Aenderung

SEITENGROESSE = 100


@login_required
@require_GET
def aenderungen(request: HttpRequest) -> HttpResponse:
    modell = request.GET.get("modell", "").strip()
    suche = request.GET.get("q", "").strip()
    eintraege = Aenderung.objects.all()
    if modell:
        eintraege = eintraege.filter(modell=modell)
    if suche:
        eintraege = eintraege.filter(
            Q(objekt_text__icontains=suche)
            | Q(feld__icontains=suche)
            | Q(alt__icontains=suche)
            | Q(neu__icontains=suche)
            | Q(nutzer_name__icontains=suche)
        )
    seite = Paginator(eintraege, SEITENGROESSE).get_page(request.GET.get("seite"))
    modelle = (
        Aenderung.objects.order_by("modell").values_list("modell", flat=True).distinct()
    )
    return render(
        request,
        "imports/aenderungen.html",
        {"seite": seite, "modelle": list(modelle), "modell": modell, "suche": suche},
    )
