"""Seiten der Provisionsabrechnung (T-099): Liste, Hochladen, Vorschau/Detail, Aktionen."""

from collections import defaultdict
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.imports.models import Kanal
from calc.provision import TITEL
from calc.rundung import runde

from . import services
from .abgleich import abgleich_fuer
from .forms import ProvisionsImportForm
from .models import Provisionsabrechnung, Provisionszeile

NULL = Decimal(0)


@login_required
@never_cache
@require_GET
def liste(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        "provision/liste.html",
        {"abrechnungen": Provisionsabrechnung.objects.select_related("kanal")},
    )


@login_required
@require_http_methods(["GET", "POST"])
def hochladen(request: HttpRequest) -> HttpResponse:
    form = ProvisionsImportForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        datei = form.cleaned_data["datei"]
        try:
            abrechnung = services.starte_import(
                datei, datei.name, form.cleaned_data["kanal"], request.user
            )
        except services.ProvisionsFehler as fehler:
            form.add_error(None, str(fehler))
        else:
            messages.success(
                request,
                "Vorschau erzeugt. Erst „Übernehmen“ macht die Abrechnung gültig.",
            )
            return redirect("provision:detail", pk=abrechnung.pk)
    return render(request, "provision/hochladen.html", {"form": form})


def _abschnitte(abrechnung: Provisionsabrechnung) -> list[dict]:
    je: dict[str, list[Provisionszeile]] = defaultdict(list)
    for z in abrechnung.zeilen.all():
        je[z.abschnitt].append(z)
    ergebnis = []
    for schluessel, titel in TITEL.items():
        zeilen = je.get(schluessel, [])
        if not zeilen:
            continue
        brutto = sum((z.provision_brutto for z in zeilen), NULL)
        je_satz: dict[Decimal, Decimal] = defaultdict(lambda: NULL)
        for z in zeilen:
            je_satz[z.ust_satz] += z.provision_brutto
        netto = sum((runde(b / (1 + satz)) for satz, b in je_satz.items()), NULL)
        ergebnis.append(
            {
                "titel": titel,
                "anzahl": len(zeilen),
                "warenwert": sum((z.warenwert for z in zeilen), NULL),
                "brutto": brutto,
                "netto": netto,
                "auffaellig": schluessel == "nicht_verfuegbar" and brutto > 0,
            }
        )
    return ergebnis


@login_required
@never_cache
@require_GET
def detail(request: HttpRequest, pk: int) -> HttpResponse:
    abrechnung = get_object_or_404(
        Provisionsabrechnung.objects.select_related("kanal"), pk=pk
    )
    meldungen = abrechnung.meldungen
    return render(
        request,
        "provision/detail.html",
        {
            "abr": abrechnung,
            "abschnitte": _abschnitte(abrechnung),
            "fehler": [m for m in meldungen if m["schwere"] == "fehler"],
            "warnungen": [m for m in meldungen if m["schwere"] == "warnung"],
            "hinweise": [m for m in meldungen if m["schwere"] == "hinweis"],
            "kann_uebernehmen": abrechnung.status
            == Provisionsabrechnung.Status.VORSCHAU
            and not abrechnung.hat_fehler,
            "ist_vorschau": abrechnung.status == Provisionsabrechnung.Status.VORSCHAU,
            "ist_uebernommen": abrechnung.status
            == Provisionsabrechnung.Status.UEBERNOMMEN,
        },
    )


def _aktion(
    request: HttpRequest, pk: int, funktion, erfolg: str, ziel_liste: bool = False
):
    abrechnung = get_object_or_404(Provisionsabrechnung, pk=pk)
    try:
        funktion(abrechnung)
    except services.ProvisionsFehler as fehler:
        messages.error(request, str(fehler))
    else:
        messages.success(request, erfolg)
        if ziel_liste:
            return redirect("provision:liste")
    return redirect("provision:detail", pk=pk)


@login_required
@require_POST
def uebernehmen(request: HttpRequest, pk: int) -> HttpResponse:
    return _aktion(request, pk, services.uebernehme, "Abrechnung übernommen.")


@login_required
@require_POST
def verwerfen(request: HttpRequest, pk: int) -> HttpResponse:
    return _aktion(
        request, pk, services.verwirf, "Vorschau verworfen.", ziel_liste=True
    )


@login_required
@require_POST
def zuruecknehmen(request: HttpRequest, pk: int) -> HttpResponse:
    return _aktion(request, pk, services.nimm_zurueck, "Abrechnung zurückgenommen.")


def _monat(text: str) -> tuple[int, int] | None:
    try:
        jahr, monat = (int(t) for t in text.split("-"))
    except ValueError:
        return None
    return (jahr, monat) if 2000 <= jahr <= 2100 and 1 <= monat <= 12 else None


@login_required
@never_cache
@require_GET
def abgleich(request: HttpRequest) -> HttpResponse:
    """Pauschale gegen Ist je Monat und Bestellung; nur lesend, DB1 bleibt bei der Pauschale."""
    letzte = (
        Provisionsabrechnung.objects.filter(
            status=Provisionsabrechnung.Status.UEBERNOMMEN
        )
        .order_by("-zeitraum_von")
        .first()
    )
    kanal = None
    if request.GET.get("kanal", "").isdigit():
        kanal = Kanal.objects.filter(pk=int(request.GET["kanal"])).first()
    monat = _monat(request.GET.get("monat", ""))
    if kanal is None and letzte is not None:
        kanal = letzte.kanal
    if monat is None and letzte is not None:
        monat = (letzte.zeitraum_von.year, letzte.zeitraum_von.month)
    ergebnis = abgleich_fuer(kanal, *monat) if kanal is not None and monat else None
    return render(
        request,
        "provision/abgleich.html",
        {
            "kanaele": Kanal.objects.all(),
            "kanal": kanal,
            "monat": f"{monat[0]}-{monat[1]:02d}" if monat else "",
            "ergebnis": ergebnis,
            "zeilen": _abgleichzeilen(ergebnis),
        },
    )


def _abgleichzeilen(ergebnis) -> list[dict]:
    if ergebnis is None:
        return []
    return [
        {
            "bestellnummer": b.bestellnummer,
            "status": b.status,
            "pauschale": None if b.pauschale is None else runde(b.pauschale),
            "ist": None if b.ist is None else runde(b.ist),
            "differenz": None if b.differenz is None else runde(b.differenz),
        }
        for b in ergebnis.abgleich.bestellungen
    ]
