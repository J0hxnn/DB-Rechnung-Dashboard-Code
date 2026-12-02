from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from . import services
from .forms import ImportForm
from .models import Import
from .pruefung import fehlerliste_xlsx

SEITENGROESSE = 500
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
    try:
        return Decimal(zeile.rohwerte.get("werte", {}).get("betrag", ""))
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
            "seite": seite,
            "status": status,
            "sortierung": sortierung,
            "absteigend": absteigend,
            "konflikte": konflikte,
            "kann_uebernehmen": imp.status == Import.Status.VORSCHAU
            and not imp.zeilen_fehler
            and not konflikte.get("doppelte_datei"),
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
