"""Views der Tabellenansicht (T-070); eigene Datei, damit views.py unberührt bleibt."""

from django.contrib.auth.decorators import login_required
from django.http import HttpResponseBadRequest
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.imports.models import Kanal, Periode
from calc.stufen import StufenFehler

from .tabelle import baue_tabelle
from .ueberblick import baue_ueberblick
from .xlsx_export import Spalte, tabelle_zu_xlsx, xlsx_antwort


def _periode_aus(roh: str):
    try:
        jahr, monat = (int(t) for t in roh.split("-"))
    except ValueError:
        return None
    return Periode.objects.filter(jahr=jahr, monat=monat).first()


def _tabellenparameter(request):
    """Zeitraum (von/bis, JJJJ-MM), Kanal, Artikel, Sortierung aus der Anfrage."""
    alle = list(Periode.objects.order_by("jahr", "monat"))
    neueste = alle[-1] if alle else None
    von = _periode_aus(request.GET.get("von", "")) or neueste
    bis = _periode_aus(request.GET.get("bis", "")) or von
    if von and bis and (von.jahr, von.monat) > (bis.jahr, bis.monat):
        von, bis = bis, von
    perioden = [
        p
        for p in alle
        if von
        and bis
        and (von.jahr, von.monat) <= (p.jahr, p.monat) <= (bis.jahr, bis.monat)
    ]
    try:
        kanal_id = int(request.GET["kanal"]) if request.GET.get("kanal") else None
    except ValueError:
        kanal_id = None
    return {
        "alle": alle,
        "von": von,
        "bis": bis,
        "perioden": perioden,
        "kanal_id": kanal_id,
        "artikel": request.GET.get("artikel", "").strip()[:100],
        "sortierung": request.GET.get("sort", "zeile"),
        "absteigend": request.GET.get("richtung") == "ab",
    }


@login_required
@never_cache
@require_GET
def tabelle(request):
    p = _tabellenparameter(request)
    kontext = {
        "p": p,
        "kanaele": Kanal.objects.all(),
        "perioden_liste": reversed(p["alle"]),
    }
    if p["perioden"]:
        try:
            kontext["tabelle"] = baue_tabelle(
                p["perioden"],
                p["kanal_id"],
                p["artikel"],
                sortierung=p["sortierung"],
                absteigend=p["absteigend"],
            )
        except StufenFehler as fehler:
            kontext["blockiert"] = str(fehler)
    return render(request, "reports/tabelle.html", kontext)


@login_required
@never_cache
@require_GET
def tabelle_export(request):
    p = _tabellenparameter(request)
    if not p["perioden"]:
        return HttpResponseBadRequest("Keine Periode gewählt.")
    try:
        t = baue_tabelle(
            p["perioden"],
            p["kanal_id"],
            p["artikel"],
            sortierung=p["sortierung"],
            absteigend=p["absteigend"],
        )
    except StufenFehler as fehler:
        return HttpResponseBadRequest(str(fehler))
    spalten = [Spalte(s.titel, s.art) for s in t.spalten]
    inhalt = tabelle_zu_xlsx(
        spalten, t.als_listen(), blattname="DB-Rechnung", summenzeile=True
    )
    von, bis = p["von"], p["bis"]
    return xlsx_antwort(inhalt, f"db-rechnung-{von}-{bis}.xlsx")


@login_required
@never_cache
@require_GET
def ueberblick(request):
    """Überblick Kanal × Land wie das Excel-Blatt „Überblick“ (T-070); Filter wie die Tabelle."""
    p = _tabellenparameter(request)
    kontext = {
        "p": p,
        "kanaele": Kanal.objects.all(),
        "perioden_liste": reversed(p["alle"]),
    }
    if p["perioden"]:
        try:
            kontext["ueberblick"] = baue_ueberblick(
                p["perioden"], p["kanal_id"], p["artikel"]
            )
        except StufenFehler as fehler:
            kontext["blockiert"] = str(fehler)
    return render(request, "reports/ueberblick.html", kontext)


@login_required
@never_cache
@require_GET
def ueberblick_export(request):
    """Ein Block des Überblicks als Excel-Datei: ?block=db|belege|db_je_beleg|… (Standard db)."""
    p = _tabellenparameter(request)
    if not p["perioden"]:
        return HttpResponseBadRequest("Keine Periode gewählt.")
    try:
        u = baue_ueberblick(p["perioden"], p["kanal_id"], p["artikel"])
    except StufenFehler as fehler:
        return HttpResponseBadRequest(str(fehler))
    schluessel = request.GET.get("block", "db")
    if schluessel not in {b.schluessel for b in u.bloecke}:
        return HttpResponseBadRequest("Unbekannter Block.")
    block = u.block(schluessel)
    art = "geld" if block.art == "geld" else "zahl"
    spalten = [
        Spalte("Kanal"),
        *(Spalte(land, art) for land in u.laender),
        Spalte("Summe", art),
    ]
    zeilen = [(z.kanal, *z.werte, z.summe) for z in (*block.zeilen, block.summenzeile)]
    inhalt = tabelle_zu_xlsx(spalten, zeilen, blattname=block.titel[:31])
    von, bis = p["von"], p["bis"]
    return xlsx_antwort(inhalt, f"ueberblick-{schluessel}-{von}-{bis}.xlsx")
