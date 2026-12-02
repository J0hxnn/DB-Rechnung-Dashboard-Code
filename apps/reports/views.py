import json
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.imports.models import Periode
from calc.stufen import StufenFehler

from .auswertung import db_je_artikel, db_je_kanal
from .exporte import kennzahlen_xlsx, rangliste_xlsx
from .forms import PlanUploadForm
from .kennzahlen import kennzahlen_der_periode
from .plan_import import lese_plan, uebernimm_plan
from .verlauf import db_kanaele, monatsverlauf
from .xlsx_export import xlsx_antwort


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


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def plan_hochladen(request):
    form = PlanUploadForm(request.POST or None, request.FILES or None)
    kontext: dict[str, object] = {"form": form}
    if request.method == "POST" and form.is_valid():
        datei = form.cleaned_data["datei"]
        zeilen, fehler = lese_plan(datei, datei.name)
        if fehler:
            kontext["fehler"] = fehler  # alles oder nichts: nichts wurde übernommen
        else:
            kontext["ergebnis"] = uebernimm_plan(zeilen, request.user)
    return render(request, "reports/plan.html", kontext)


def _periode_oder_404(request):
    periode = waehle_periode(request)
    if periode is None:
        raise Http404("Keine Periode")
    return periode


def _blockiert(fehler: StufenFehler) -> HttpResponse:
    return HttpResponse(
        str(fehler), status=409, content_type="text/plain; charset=utf-8"
    )


@login_required
@never_cache
def ranglisten_xlsx(request):
    """Download einer Rangliste; ?art=kanal oder ?art=artikel, ?periode=JJJJ-MM."""
    periode = _periode_oder_404(request)
    art = request.GET.get("art", "")
    if art not in ("kanal", "artikel"):
        raise Http404("art muss kanal oder artikel sein")
    try:
        zeilen = db_je_kanal(periode) if art == "kanal" else db_je_artikel(periode)
    except StufenFehler as fehler:
        return _blockiert(fehler)
    titel = "Kanal" if art == "kanal" else "Artikel"
    inhalt = rangliste_xlsx(zeilen, titel, f"DB je {titel}")
    return xlsx_antwort(inhalt, f"ranglisten-{art}-{periode}.xlsx")


@login_required
@never_cache
def kennzahlen_export(request):
    periode = _periode_oder_404(request)
    try:
        anzeigen = kennzahlen_der_periode(periode)
    except StufenFehler as fehler:
        return _blockiert(fehler)
    return xlsx_antwort(
        kennzahlen_xlsx(anzeigen, f"Kennzahlen {periode}"), f"kennzahlen-{periode}.xlsx"
    )
