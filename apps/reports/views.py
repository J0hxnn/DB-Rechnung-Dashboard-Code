import json

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.imports.models import Artikel, Datenzeile, Importzeile, Kanal, Periode
from calc.stufen import StufenFehler

from .auswertung import db_je_artikel, db_je_kanal
from .drilldown import SPALTEN, SPALTENNAMEN, positionen, summen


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


SEITE = 200


@login_required
@never_cache
@require_GET
def drilldown_positionen(request):
    """Beteiligte Positionen einer Summe: ?periode=JJJJ-MM&kanal=ID|artikel=ID&spalte=db|erloese|kosten."""
    periode = waehle_periode(request)
    if periode is None:
        raise Http404("Keine Periode")
    spalte = request.GET.get("spalte", "db")
    if spalte not in SPALTEN:
        raise Http404("Unbekannte Spalte")
    try:
        kanal_id = int(request.GET["kanal"]) if "kanal" in request.GET else None
        artikel_id = int(request.GET["artikel"]) if "artikel" in request.GET else None
    except ValueError:
        raise Http404("Ungültige Auswahl") from None
    if kanal_id is None and artikel_id is None:
        raise Http404("Kanal oder Artikel angeben")
    kontext = {
        "periode": periode,
        "spalte": spalte,
        "spaltenname": SPALTENNAMEN[spalte],
    }
    if kanal_id is not None:
        kontext["bezug"] = get_object_or_404(Kanal, pk=kanal_id).name
        kontext["bezugsart"] = "Kanal"
    else:
        a = get_object_or_404(Artikel, pk=artikel_id)
        kontext["bezug"] = f"{a.artikelnummer} · {a.bezeichnung}"
        kontext["bezugsart"] = "Artikel"
    try:
        pos = positionen(
            periode, kanal_id=kanal_id, artikel_id=artikel_id, spalte=spalte
        )
    except StufenFehler as fehler:
        kontext["blockiert"] = str(fehler)
        return render(request, "reports/drilldown_positionen.html", kontext)
    erloese, kosten, db_summe = summen(pos)
    seite = Paginator(pos, SEITE).get_page(request.GET.get("seite"))
    kontext.update(
        {
            "seite": seite,
            "anzahl": len(pos),
            "summe_erloese": erloese,
            "summe_kosten": kosten,
            "summe_db": db_summe,
            "summe": {"db": db_summe, "erloese": erloese, "kosten": kosten}[spalte],
        }
    )
    return render(request, "reports/drilldown_positionen.html", kontext)


@login_required
@never_cache
@require_GET
def drilldown_quelle(request, pk):
    """Ursprungszeile einer Position: Import, Dateiname, Zeilennummer, Rohwerte."""
    zeile = get_object_or_404(
        Datenzeile.objects.select_related(
            "import_lauf",
            "import_lauf__periode",
            "import_lauf__kanal",
            "kanal",
            "artikel",
            "kostenart",
        ),
        pk=pk,
    )
    lauf = zeile.import_lauf
    vorschau = Importzeile.objects.filter(
        import_lauf=lauf, zeile_nr=zeile.zeile_nr
    ).first()
    return render(
        request,
        "reports/drilldown_quelle.html",
        {
            "zeile": zeile,
            "lauf": lauf,
            "datei": lauf.datei_name or lauf.quelle,
            "rohwerte": json.dumps(vorschau.rohwerte, indent=2, ensure_ascii=False)
            if vorschau
            else "",
            "zurueck": request.GET.get("zurueck", ""),
        },
    )
