import json
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from apps.imports.models import Periode
from calc.stufen import StufenFehler

from .auswertung import db_je_artikel, db_je_kanal
from .kennzahlen import kennzahlen_der_periode
from .verlauf import db_kanaele, monatsverlauf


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


def _json(daten) -> str:
    """Für data-Attribute; Beträge als Text, damit kein float entsteht."""

    def kodiere(o):
        if isinstance(o, Decimal):
            return str(o)
        return o.__dict__

    return json.dumps(daten, ensure_ascii=False, default=kodiere)


@login_required
@never_cache
def diagramme(request):
    periode = waehle_periode(request)
    kontext = {
        "periode": periode,
        "perioden": Periode.objects.order_by("-jahr", "-monat"),
    }
    if periode is not None:
        try:
            labels, reihen = monatsverlauf(periode)
            kanal_namen, kanal_db = db_kanaele(periode)
        except StufenFehler as fehler:
            kontext["blockiert"] = str(fehler)
        else:
            kanaele = {
                "labels": kanal_namen,
                "reihen": [{"name": "Deckungsbeitrag", "werte": kanal_db}],
            }
            kontext["verlauf_json"] = _json(
                {"typ": "line", "labels": labels, "reihen": reihen}
            )
            kontext["kanaele_json"] = _json({"typ": "bar", **kanaele})
            kontext["verlauf_kopf"] = [r.name for r in reihen]
            kontext["verlauf_zeilen"] = [
                (m, [r.werte[i] for r in reihen]) for i, m in enumerate(labels)
            ]
            kontext["kanal_zeilen"] = list(zip(kanal_namen, kanal_db, strict=True))
    return render(request, "reports/diagramme.html", kontext)
