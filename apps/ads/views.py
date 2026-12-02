from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.imports import services
from apps.imports.models import Import

from .forms import AdsImportForm
from .importieren import starte_ads_import
from .itemzuordnung import ZuordnungFehler, nicht_zugeordnet, setze_zuordnung
from .models import ItemZuordnung


@login_required
@require_http_methods(["GET", "POST"])
def hochladen(request):
    form = AdsImportForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            imp = starte_ads_import(
                form.cleaned_data["datei"],
                form.cleaned_data["datei"].name,
                form.cleaned_data["kanal"],
                request.user,
                form.cleaned_data["kosten_basis"],
                form.steuersatz(),
                vorlage=form.cleaned_data["vorlage"],
                monat=form.monat_tag(),
            )
        except services.ImportFehler as exc:
            form.add_error(None, str(exc))
        else:
            return redirect("imports:vorschau", pk=imp.pk)
    return render(request, "ads/hochladen.html", {"form": form})


def _speichere_zuordnungen(request) -> int:
    """Liest parallele Listen plattform/item_id/sku; leere SKU-Felder werden übersprungen."""
    gespeichert = 0
    for plattform, item_id, sku in zip(
        request.POST.getlist("plattform"),
        request.POST.getlist("item_id"),
        request.POST.getlist("sku"),
        strict=False,
    ):
        if not sku.strip():
            continue
        try:
            setze_zuordnung(plattform, item_id, sku)
        except ZuordnungFehler as exc:
            messages.error(request, str(exc))
        else:
            gespeichert += 1
    return gespeichert


@login_required
@require_GET
def items(request):
    return render(
        request,
        "ads/items.html",
        {
            "offen": nicht_zugeordnet(),
            "zuordnungen": ItemZuordnung.objects.select_related("artikel"),
        },
    )


@login_required
@require_POST
def items_speichern(request):
    anzahl = _speichere_zuordnungen(request)
    if anzahl:
        messages.success(request, f"{anzahl} Zuordnung(en) gespeichert.")
    return redirect("ads:items")


@login_required
@require_POST
def item_loeschen(request, pk):
    zuordnung = get_object_or_404(ItemZuordnung, pk=pk)
    zuordnung.delete()
    messages.success(request, "Zuordnung entfernt.")
    return redirect("ads:items")


@login_required
@require_POST
def zuordnen(request, pk):
    """„Jetzt zuordnen“ aus der Vorschau: Zuordnungen speichern, Vorschau neu prüfen."""
    imp = get_object_or_404(Import, pk=pk)
    anzahl = _speichere_zuordnungen(request)
    try:
        services.neu_pruefen(imp)
    except services.ImportFehler as exc:
        messages.error(request, str(exc))
    else:
        if anzahl:
            messages.success(
                request, f"{anzahl} Zuordnung(en) gespeichert, Vorschau neu geprüft."
            )
    return redirect("imports:vorschau", pk=pk)
