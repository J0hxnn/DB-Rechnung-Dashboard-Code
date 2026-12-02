from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.imports import services
from apps.imports.abschluss import ist_offen
from apps.imports.models import Import, Periode

from .firmenebene import (
    FirmenebeneFehler,
    buche_auf_firmenebene,
    hebe_auf,
    offene_kampagnen,
)
from .forms import AdsImportForm
from .importieren import starte_ads_import
from .itemzuordnung import ZuordnungFehler, nicht_zugeordnet, setze_zuordnung
from .models import FirmenebenenBuchung, ItemZuordnung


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


def _periode_aus_anfrage(request):
    """?periode=JJJJ-MM (GET oder POST), sonst die jüngste Periode."""
    roh = request.POST.get("periode") or request.GET.get("periode", "")
    try:
        jahr, monat = (int(t) for t in roh.split("-"))
        return Periode.objects.filter(jahr=jahr, monat=monat).first()
    except ValueError:
        return Periode.objects.order_by("-jahr", "-monat").first()


@login_required
@never_cache
@require_GET
def firmenebene(request):
    periode = _periode_aus_anfrage(request)
    kontext = {
        "periode": periode,
        "perioden": Periode.objects.order_by("-jahr", "-monat"),
    }
    if periode is not None:
        kontext["offen"] = ist_offen(periode)
        kontext["kampagnen"] = offene_kampagnen(periode)
        kontext["buchungen"] = FirmenebenenBuchung.objects.filter(periode=periode)
    return render(request, "ads/firmenebene.html", kontext)


@login_required
@require_POST
def firmenebene_buchen(request):
    periode = _periode_aus_anfrage(request)
    if periode is None:
        messages.error(request, "Es gibt noch keine Periode.")
        return redirect("ads:firmenebene")
    try:
        buche_auf_firmenebene(
            periode,
            request.POST.get("plattform", ""),
            request.POST.get("konto", ""),
            request.POST.get("kampagne", ""),
            request.POST.get("begruendung", ""),
            request.user,
        )
    except FirmenebeneFehler as exc:
        messages.error(request, str(exc))
    else:
        messages.success(
            request,
            f"Kampagne „{request.POST.get('kampagne', '')}“ in {periode} auf Firmenebene gebucht.",
        )
    return redirect(f"{reverse('ads:firmenebene')}?periode={periode}")


@login_required
@require_POST
def firmenebene_aufheben(request, pk):
    buchung = get_object_or_404(FirmenebenenBuchung, pk=pk)
    periode = buchung.periode
    try:
        hebe_auf(buchung)
    except FirmenebeneFehler as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "Firmenebenen-Buchung aufgehoben.")
    return redirect(f"{reverse('ads:firmenebene')}?periode={periode}")
