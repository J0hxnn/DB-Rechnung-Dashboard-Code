from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from apps.imports.models import Periode
from calc.stufen import StufenFehler

from .auswertung import db_je_artikel, db_je_kanal
from .kennzahlen import kennzahlen_der_periode


def waehle_periode(request):
    """?periode=JJJJ-MM, sonst die jüngste Periode."""
    roh = request.GET.get("periode", "")
    try:
        jahr, monat = (int(t) for t in roh.split("-"))
        return Periode.objects.filter(jahr=jahr, monat=monat).first()
    except ValueError:
        return Periode.objects.order_by("-jahr", "-monat").first()


@login_required
@never_cache
def ranglisten(request):
    periode = waehle_periode(request)
    kontext = {
        "periode": periode,
        "perioden": Periode.objects.order_by("-jahr", "-monat"),
    }
    if periode is not None:
        try:
            kontext["kanaele"] = db_je_kanal(periode)
            kontext["artikel"] = db_je_artikel(periode)
        except StufenFehler as fehler:
            kontext["blockiert"] = str(fehler)
    return render(request, "reports/ranglisten.html", kontext)


@login_required
@never_cache
def startseite(request):
    periode = waehle_periode(request)
    kontext = {
        "periode": periode,
        "perioden": Periode.objects.order_by("-jahr", "-monat"),
    }
    if periode is not None:
        try:
            kontext["kennzahlen"] = kennzahlen_der_periode(periode)
        except StufenFehler as fehler:
            kontext["blockiert"] = str(fehler)
    return render(request, "reports/startseite.html", kontext)
