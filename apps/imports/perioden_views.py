"""Perioden verwalten: abschließen, wiederöffnen, gespeicherten Stand ansehen (T-069)."""

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from calc.stufen import StufenFehler

from .abschluss import (
    AbschlussFehler,
    abschliessen,
    abweichungen,
    gespeicherter_stand,
    ist_offen,
    wiederoeffnen,
)
from .models import Periode, Periodenabschluss


@login_required
@never_cache
@require_GET
def perioden(request):
    liste = []
    for p in Periode.objects.order_by("-jahr", "-monat"):
        letzte = Periodenabschluss.objects.filter(periode=p).first()
        liste.append(
            {
                "periode": p,
                "offen": ist_offen(p),
                "letzte": letzte,
                "hat_stand": gespeicherter_stand(p) is not None,
            }
        )
    return render(request, "imports/perioden.html", {"liste": liste})


@login_required
@require_POST
def periode_abschliessen(request, pk):
    periode = get_object_or_404(Periode, pk=pk)
    try:
        abschliessen(periode, request.user)
    except AbschlussFehler as fehler:
        messages.error(request, f"{periode}: {fehler}")
    except StufenFehler as fehler:
        messages.error(request, f"{periode}: Abschluss nicht möglich. {fehler}")
    else:
        messages.success(request, f"{periode} ist abgeschlossen.")
    return redirect("perioden")


@login_required
@require_POST
def periode_wiederoeffnen(request, pk):
    periode = get_object_or_404(Periode, pk=pk)
    try:
        wiederoeffnen(periode, request.user, request.POST.get("begruendung", ""))
    except AbschlussFehler as fehler:
        messages.error(request, f"{periode}: {fehler}")
    else:
        messages.success(
            request, f"{periode} ist wieder offen. Der Vorgang ist protokolliert."
        )
    return redirect("perioden")


def _dec(zeilen):
    return [
        {
            "name": z["name"],
            "erloese": Decimal(z["erloese"]),
            "variable_kosten": Decimal(z["variable_kosten"]),
            "db": Decimal(z["db"]),
        }
        for z in zeilen
    ]


@login_required
@never_cache
@require_GET
def periode_stand(request, pk):
    periode = get_object_or_404(Periode, pk=pk)
    abschluss = Periodenabschluss.objects.filter(
        periode=periode, aktion=Periodenabschluss.Aktion.ABGESCHLOSSEN
    ).first()
    if abschluss is None:
        return render(
            request, "imports/stand.html", {"periode": periode, "abschluss": None}
        )
    stand = abschluss.stand
    kontext = {
        "periode": periode,
        "abschluss": abschluss,
        "stand": stand,
        "kanaele": _dec(stand.get("kanaele", [])),
        "artikel": _dec(stand.get("artikel", [])),
        "summe_betrag": Decimal(stand["summe_betrag"]),
        "offen": ist_offen(periode),
        "protokoll": Periodenabschluss.objects.filter(periode=periode),
    }
    try:
        kontext["abweichungen"] = abweichungen(periode)
    except StufenFehler as fehler:
        kontext["abweichungen"] = [str(fehler)]
    return render(request, "imports/stand.html", kontext)
