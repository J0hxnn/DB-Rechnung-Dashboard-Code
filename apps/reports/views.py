import json
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from apps.imports.models import (
    Artikel,
    Datenzeile,
    Importzeile,
    Kanal,
    Monatsreview,
    Periode,
)
from calc.formeln import NV
from calc.stufen import StufenFehler

from .ads_drilldown import drilldown
from .auswertung import db_je_artikel, db_je_kanal
from .db2 import ads_aber_negativ, db2_je_produkt, top_und_flop
from .drilldown import SPALTEN, SPALTENNAMEN, positionen, summen
from .exporte import kennzahlen_xlsx, rangliste_xlsx
from .exporte_produkte import produkte_xlsx
from .forms import PlanUploadForm
from .kennzahlen import kennzahlen_der_periode
from .plan_import import lese_plan, uebernimm_plan
from .schluesselvergleich import SCHLUESSEL, vergleiche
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
            produkte_db2 = db2_je_produkt(periode)
        except StufenFehler as fehler:
            kontext["blockiert"] = str(fehler)
        else:
            top, flop = top_und_flop(produkte_db2)
            kontext["db2"] = {
                "summe": produkte_db2.summe(),
                "ads_verfuegbar": produkte_db2.ads_verfuegbar,
                "top": top,
                "flop": flop,
                "ads_negativ": ads_aber_negativ(produkte_db2),
            }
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


PRODUKT_SORTIERUNG = {
    "produkt": lambda z: z.artikelnummer,
    "umsatz": lambda z: z.nettoumsatz,
    "db1": lambda z: z.db1,
    "db1_marge": lambda z: (
        z.db1_marge if z.db1_marge is not NV else Decimal("-Infinity")
    ),
    "ads": lambda z: z.ads,
    "db2": lambda z: z.db2,
    "db2_marge": lambda z: (
        z.db2_marge if z.db2_marge is not NV else Decimal("-Infinity")
    ),
    "tacos": lambda z: z.tacos if z.tacos is not NV else Decimal("-Infinity"),
    "poas": lambda z: z.poas if z.poas is not NV else Decimal("-Infinity"),
    "break_even_roas": lambda z: (
        z.break_even_roas if z.break_even_roas is not NV else Decimal("-Infinity")
    ),
    "roas": lambda z: z.roas if z.roas is not NV else Decimal("-Infinity"),
}
PRODUKT_SPALTEN = (
    ("produkt", "Produkt"),
    ("umsatz", "Nettoumsatz"),
    ("db1", "DB1"),
    ("db1_marge", "DB1-Marge"),
    ("ads_direkt", "Ads direkt"),
    ("ads_geschluesselt", "Ads geschlüsselt"),
    ("db2", "DB2 (nach Ads)"),
    ("db2_marge", "DB2-Marge"),
    ("tacos", "TACoS"),
    ("poas", "POAS"),
    ("break_even_roas", "Break-even-ROAS"),
    ("roas", "ROAS"),
)


def _produktfilter(request):
    """Periode, Kanal und Sortierung aus der Adresse; Standard: DB2 absteigend."""
    periode = waehle_periode(request)
    try:
        kanal = Kanal.objects.filter(pk=int(request.GET.get("kanal", ""))).first()
    except ValueError:
        kanal = None
    sortierung = request.GET.get("sort", "db2")
    if sortierung not in PRODUKT_SORTIERUNG:
        sortierung = "db2"
    absteigend = request.GET.get("richtung", "ab") != "auf"
    return periode, kanal, sortierung, absteigend


def _sortiert(ergebnis, sortierung, absteigend):
    return sorted(
        ergebnis.zeilen, key=PRODUKT_SORTIERUNG[sortierung], reverse=absteigend
    )


@login_required
@never_cache
def produkte(request):
    periode, kanal, sortierung, absteigend = _produktfilter(request)
    kontext: dict[str, object] = {
        "periode": periode,
        "kanal": kanal,
        "perioden": Periode.objects.order_by("-jahr", "-monat"),
        "kanaele": Kanal.objects.order_by("name"),
        "sortierung": sortierung,
        "absteigend": absteigend,
        "spalten": PRODUKT_SPALTEN,
    }
    if periode is not None:
        try:
            ergebnis = db2_je_produkt(periode, kanal)
        except StufenFehler as fehler:
            kontext["blockiert"] = str(fehler)
        else:
            kontext["ergebnis"] = ergebnis
            kontext["zeilen"] = _sortiert(ergebnis, sortierung, absteigend)
            kontext["summe"] = ergebnis.summe()
    return render(request, "reports/produkte.html", kontext)


@login_required
@never_cache
def produkte_xlsx_download(request):
    periode, kanal, sortierung, absteigend = _produktfilter(request)
    if periode is None:
        raise Http404("Keine Periode")
    try:
        ergebnis = db2_je_produkt(periode, kanal)
    except StufenFehler as fehler:
        return HttpResponse(
            str(fehler), status=409, content_type="text/plain; charset=utf-8"
        )
    zeilen = _sortiert(ergebnis, sortierung, absteigend)
    inhalt = produkte_xlsx(ergebnis, zeilen, f"Produkte {periode}")
    zusatz = f"-{kanal.pk}" if kanal else ""
    return xlsx_antwort(inhalt, f"produkte-{periode}{zusatz}.xlsx")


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


@login_required
@never_cache
def schluesselvergleich(request):
    """DB2 je Produkt unter zwei Verteilschlüsseln: ?a=Nettoumsatz&b=Stückzahl (Standard)."""
    periode = waehle_periode(request)
    try:
        kanal = Kanal.objects.filter(pk=int(request.GET.get("kanal", ""))).first()
    except ValueError:
        kanal = None
    a = SCHLUESSEL.get(request.GET.get("a", ""), SCHLUESSEL["Nettoumsatz"])
    b = SCHLUESSEL.get(request.GET.get("b", ""), SCHLUESSEL["Stückzahl"])
    kontext: dict[str, object] = {
        "periode": periode,
        "kanal": kanal,
        "perioden": Periode.objects.order_by("-jahr", "-monat"),
        "kanaele": Kanal.objects.order_by("name"),
        "schluessel": list(SCHLUESSEL),
        "a": a,
        "b": b,
    }
    if periode is not None:
        try:
            kontext["vergleich"] = vergleiche(periode, a, b, kanal)
        except StufenFehler as fehler:
            kontext["blockiert"] = str(fehler)
    return render(request, "reports/schluesselvergleich.html", kontext)


@login_required
@never_cache
@require_http_methods(["GET"])
def monatsreview(request, pk=None):
    """Monats-Review (T-078): das jüngste oder das der Periode `pk`."""
    alle = Monatsreview.objects.select_related("periode")
    review = get_object_or_404(alle, periode_id=pk) if pk is not None else alle.first()
    return render(
        request,
        "reports/monatsreview.html",
        {"review": review, "inhalt": review.inhalt if review else None, "alle": alle},
    )


@login_required
@never_cache
def produkt_ads(request, artikel_id):
    """Ads-Kostensätze eines Produkts in der Periode (Drill-down aus der Produktansicht)."""
    artikel = get_object_or_404(Artikel.objects.select_related("gruppe"), pk=artikel_id)
    periode = waehle_periode(request)
    if periode is None:
        raise Http404("Keine Periode")
    try:
        ergebnis = db2_je_produkt(periode)
    except StufenFehler as fehler:
        return render(
            request,
            "reports/produkt_ads.html",
            {"artikel": artikel, "periode": periode, "blockiert": str(fehler)},
        )
    zeile = next((z for z in ergebnis.zeilen if z.artikel_id == artikel.pk), None)
    return render(
        request,
        "reports/produkt_ads.html",
        {
            "artikel": artikel,
            "periode": periode,
            "zeile": zeile,
            "detail": drilldown(periode, artikel),
        },
    )
