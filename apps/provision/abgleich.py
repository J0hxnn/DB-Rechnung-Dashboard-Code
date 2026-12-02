"""Abgleich Pauschale gegen Ist je Bestellung und Monat (T-099 Teil 2), Brücke Datenbank -> calc.

Ist: Nettogebühr der übernommenen Provisionsabrechnungen des Monats je Bestellnummer
(ungerundet, Erstattungen mindern). Pauschale: Satz der hinterlegten Provisionsregel (Gebührenregel
des Kanals, gültig am Belegdatum) auf den Erlös nach Retoure, gerechnet mit der Excel-Kette
(calc/vorgang.py) aus den Datenzeilen des WaWi-Imports. DB1 bleibt bei der Pauschale; hier wird
nur gegenübergestellt.

Zuordnung über die Bestellnummer: Die Auftragsnummer der Datenzeilen kann mehrere Nummern
enthalten (kommagetrennt, apps/imports/wawi_eingaben.auftragsnummern); die Avocado-Nummer ist
eine davon. Eine Datenzeile gehört zu der Nummer, die in der Abrechnung steht. Steht keine in der
Abrechnung, gilt die ganze Auftragsnummer als Schlüssel und nur Zeilen im Monat zählen als „nur in
den Daten“.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.utils import timezone

from apps.imports.models import Datenzeile, Import, Kanal
from apps.imports.stammdaten import KeinGueltigerWert, gebuehrenregel_am
from apps.imports.wawi_eingaben import auftragsnummern, eingaben, ist_retoure
from calc.provision_abgleich import MonatsAbgleich, vergleiche
from calc.vorgang import Parameter, Vorgang, rechne_vorgaenge

from .models import Provisionsabrechnung, Provisionszeile

NULL = Decimal(0)
STANDARD_UST = Decimal("0.19")  # wie WAWI_UST_SATZ: ein Satz wie in der Excel


@dataclass(frozen=True)
class AbgleichErgebnis:
    kanal: Kanal
    jahr: int
    monat: int
    von: date
    bis: date
    abgleich: MonatsAbgleich
    abrechnungen: list[Provisionsabrechnung]
    hinweise: list[str] = field(default_factory=list)


def _monatsgrenzen(jahr: int, monat: int) -> tuple[date, date]:
    import calendar

    return date(jahr, monat, 1), date(jahr, monat, calendar.monthrange(jahr, monat)[1])


def abrechnungen_des_monats(
    kanal: Kanal, jahr: int, monat: int
) -> list[Provisionsabrechnung]:
    return list(
        Provisionsabrechnung.objects.filter(
            kanal=kanal,
            status=Provisionsabrechnung.Status.UEBERNOMMEN,
            zeitraum_von__year=jahr,
            zeitraum_von__month=monat,
        )
    )


def ist_je_bestellung(abrechnungen: list[Provisionsabrechnung]) -> dict[str, Decimal]:
    """Nettogebühr je Bestellnummer, ungerundet (Brutto / (1 + USt) je Zeile)."""
    ist: dict[str, Decimal] = defaultdict(lambda: NULL)
    for z in Provisionszeile.objects.filter(abrechnung__in=abrechnungen):
        ist[z.bestellnummer] += z.provision_netto
    return dict(ist)


def _datenzeilen(kanal: Kanal):
    return Datenzeile.objects.filter(
        kanal=kanal, import_lauf__status=Import.Status.UEBERNOMMEN
    ).select_related("artikel", "kanal")


def pauschale_je_zeile(
    kanal: Kanal,
) -> tuple[list[tuple[Datenzeile, Decimal]], list[str]]:
    """Pauschal gerechnete Provision je Verkaufszeile (ungerundet) und Hinweise."""
    zeilen = list(_datenzeilen(kanal))
    retouren = [z for z in zeilen if ist_retoure(z)]
    verkaeufe = sorted(
        (z for z in zeilen if not ist_retoure(z)), key=lambda z: (z.zeile_nr, z.pk)
    )
    ergebnis: list[tuple[Datenzeile, Decimal]] = []
    ohne_regel: list[Datenzeile] = []
    for z, e in zip(verkaeufe, eingaben(verkaeufe, retouren), strict=True):
        belegtag = timezone.localtime(z.belegzeit).date()
        try:
            satz = gebuehrenregel_am(kanal, "provision", belegtag).satz
        except KeinGueltigerWert:
            ohne_regel.append(z)
            continue
        ust = z.steuersatz if z.steuersatz is not None else STANDARD_UST
        parameter = Parameter(
            ust_satz=ust,
            provision={kanal.name: satz},
            bearbeitung_je_stueck=NULL,
            rueckversand={"Sonstige": NULL},
            standardland="Sonstige",
        )
        vorgang = Vorgang(
            beleg=e.beleg,
            kanal=kanal.name,
            artikelnummer=e.artikelnummer,
            summe_brutto=e.summe_brutto,
            menge_liefer=e.menge_liefer,
            retoure_roh=e.retoure_roh,
            ek_stueck=NULL,
            sls_je_artikel=None,
            land="Sonstige",
        )
        ergebnis.append((z, rechne_vorgaenge([vorgang], parameter)[0].provision))
    hinweise = []
    if ohne_regel:
        erste = ohne_regel[0]
        hinweise.append(
            f"Für {len(ohne_regel)} Verkaufszeilen gibt es keine gültige Provisionsregel für "
            f"{kanal} (z. B. Beleg {erste.position} vom "
            f"{timezone.localtime(erste.belegzeit).date():%d.%m.%Y}); sie fehlen in der Pauschale."
        )
    return ergebnis, hinweise


def abgleich_fuer(kanal: Kanal, jahr: int, monat: int) -> AbgleichErgebnis:
    von, bis = _monatsgrenzen(jahr, monat)
    abrechnungen = abrechnungen_des_monats(kanal, jahr, monat)
    ist = ist_je_bestellung(abrechnungen)
    zeilen, hinweise = pauschale_je_zeile(kanal)
    pauschale: dict[str, Decimal] = defaultdict(lambda: NULL)
    for z, wert in zeilen:
        treffer = next((n for n in auftragsnummern(z.bestellnummer) if n in ist), None)
        if treffer is not None:
            pauschale[treffer] += wert
        elif von <= timezone.localtime(z.belegzeit).date() <= bis:
            pauschale[z.bestellnummer.strip()] += wert
    return AbgleichErgebnis(
        kanal,
        jahr,
        monat,
        von,
        bis,
        vergleiche(dict(pauschale), ist),
        abrechnungen,
        hinweise,
    )
