from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from . import services
from .forms import ImportForm
from .models import TOKEN_MUSTER, Import
from .pruefung import fehlerliste_xlsx

SEITENGROESSE = 500
# Spalten der Vorschau je Importart: (Titel, Schlüssel in rohwerte.werte, Zahlenspalte)
ANZEIGE = {
    "daten": (
        ("Beleg", "bestellnummer", False),
        ("Datum", "belegzeit", False),
        ("Artikel", "artikel", False),
        ("Betrag", "betrag", True),
    ),
    "artikelstamm": (
        ("Artikelnummer", "artikel", False),
        ("Stil-Nummer", "nummer", False),
        ("Bezeichnung", "bezeichnung", False),
        ("Gruppe", "gruppe", False),
        ("EK", "ek", True),
    ),
    "ads": (
        ("Datum", "datum", False),
        ("Plattform", "plattform", False),
        ("Kampagne", "kampagne", False),
        ("Item", "item_id", False),
        ("Kosten netto", "kosten", True),
    ),
    "sls": (
        ("Datum", "historydatum", False),
        ("Beleg", "belegnummer", False),
        ("Land", "land", False),
        ("Artikel", "anzahl_artikel", True),
        ("Gesamt", "gesamt", True),
    ),
}
STATUS_FILTER = ("ok", "warnung", "fehler")


@login_required
@require_http_methods(["GET", "POST"])
def hochladen(request):
    form = ImportForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            imp = services.starte_import(
                form.cleaned_data["datei"],
                form.cleaned_data["datei"].name,
                form.periode(),
                form.cleaned_data["kanal"],
                request.user,
            )
        except services.ImportFehler as exc:
            form.add_error(None, str(exc))
        else:
            return redirect("imports:vorschau", pk=imp.pk)
    return render(request, "imports/hochladen.html", {"form": form})


def _betrag(zeile):
    werte = zeile.rohwerte.get("werte", {})
    try:
        return Decimal(
            werte.get("betrag") or werte.get("kosten") or werte.get("ek") or ""
        )
    except InvalidOperation:
        return Decimal(0)


@login_required
@require_http_methods(["GET"])
def vorschau(request, pk):
    imp = get_object_or_404(Import, pk=pk)
    status = request.GET.get("status", "")
    sortierung = request.GET.get("sort", "zeile")
    absteigend = request.GET.get("richtung") == "ab"
    zeilen = imp.vorschau_zeilen.all()
    if status in STATUS_FILTER:
        zeilen = zeilen.filter(status=status)
    zeilen = list(zeilen)
    schluessel = {
        "zeile": lambda z: z.zeile_nr,
        "status": lambda z: (STATUS_FILTER.index(z.status), z.zeile_nr),
        "betrag": _betrag,
    }.get(sortierung, lambda z: z.zeile_nr)
    zeilen.sort(key=schluessel, reverse=absteigend)
    seite = Paginator(zeilen, SEITENGROESSE).get_page(request.GET.get("seite"))
    konflikte = services.konflikte(imp) if imp.status == Import.Status.VORSCHAU else {}
    return render(
        request,
        "imports/vorschau.html",
        {
            "imp": imp,
            "art": services.art_des_imports(imp),
            "spalten": ANZEIGE.get(services.art_des_imports(imp), ANZEIGE["daten"]),
            "seite": seite,
            "status": status,
            "sortierung": sortierung,
            "absteigend": absteigend,
            "konflikte": konflikte,
            "offene_zuordnungen": services.offene_zuordnungen(imp),
            "kann_uebernehmen": imp.status == Import.Status.VORSCHAU
            and not imp.zeilen_fehler
            and not konflikte.get("doppelte_datei")
            and not konflikte.get("abgeschlossene_monate"),
        },
    )


@login_required
@require_POST
def uebernehmen(request, pk):
    imp = get_object_or_404(Import, pk=pk)
    try:
        anzahl = services.uebernehme(imp, modus=request.POST.get("modus") or None)
    except services.ImportFehler as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"{anzahl} Zeilen übernommen.")
    return redirect("imports:vorschau", pk=pk)


@login_required
@require_http_methods(["GET"])
def fehlerliste(request, pk):
    imp = get_object_or_404(Import, pk=pk)
    antwort = HttpResponse(
        fehlerliste_xlsx(services.ergebnis_aus_import(imp)),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    antwort["Content-Disposition"] = (
        f'attachment; filename="fehlerliste-import-{imp.pk}.xlsx"'
    )
    return antwort


@login_required
@require_http_methods(["GET"])
def protokoll(request):
    importe = Import.objects.select_related("nutzer", "periode", "kanal").order_by(
        "-erstellt"
    )
    return render(request, "imports/protokoll.html", {"importe": importe})


@login_required
@require_POST
def zuruecknehmen(request, pk):
    imp = get_object_or_404(Import, pk=pk)
    try:
        anzahl = services.nimm_zurueck(
            imp, nutzer=request.user, grund=request.POST.get("grund", "").strip()
        )
    except services.ImportFehler as exc:
        messages.error(request, str(exc))
    else:
        messages.success(
            request, f"Import zurückgenommen: {anzahl} Datensätze entfernt."
        )
    return redirect("imports:vorschau", pk=pk)


@login_required
@require_POST
def verwerfen(request, pk):
    imp = get_object_or_404(Import, pk=pk)
    try:
        services.verwirf_vorschau(imp)
    except services.ImportFehler as exc:
        messages.error(request, str(exc))
        return redirect("imports:vorschau", pk=pk)
    messages.success(request, "Vorschau verworfen.")
    return redirect("imports:protokoll")


@login_required
@never_cache
@require_http_methods(["GET"])
def originaldatei(request, token):
    """Originaldatei eines Imports (T-027): nur nach Login, nur über die Zufallskennung.

    Geöffnet wird nie ein gespeicherter Pfad, sondern Upload-Verzeichnis + geprüfte Kennung;
    ohne passenden Import-Eintrag gibt es keine Datei (404).
    """
    if not TOKEN_MUSTER.fullmatch(token):
        raise Http404
    imp = get_object_or_404(
        Import.objects.filter(
            Q(datei_pfad__endswith=f"/{token}.xlsx")
            | Q(datei_pfad__endswith=f"/{token}.csv")
        )
    )
    endung = Path(imp.datei_pfad).suffix
    pfad = Path(settings.IMPORT_UPLOAD_DIR) / f"{token}{endung}"
    if not pfad.is_file():
        raise Http404
    typ = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if endung == ".xlsx"
        else "text/csv"
    )
    antwort = FileResponse(
        open(pfad, "rb"),  # noqa: SIM115 - FileResponse schließt die Datei
        as_attachment=True,
        filename=imp.datei_name or f"import-{imp.pk}{endung}",
        content_type=typ,
    )
    antwort["X-Content-Type-Options"] = "nosniff"
    return antwort
