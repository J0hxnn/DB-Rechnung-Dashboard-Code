"""Einordnung der Ads-Kosten einer Periode (T-115, T-117), die EINE Stelle dafür.

Jeder Kostensatz mit Datum in der Periode aus einem übernommenen Import wird genau einer Art
zugeordnet, in dieser Reihenfolge:
1. **direkt**: Die Item-ID ist über die Item-Zuordnung (T-111) einem Artikel zugeordnet, oder die
   am Kostendatum gültige Kampagnenzuordnung (T-112) zeigt auf ein Produkt.
2. **geschlüsselt**: Die Kampagnenzuordnung zeigt auf einen Kanal oder eine Produktgruppe; die
   Verteilung auf die Produkte rechnet calc/ads_verteilung.py.
3. **firma**: Die Kampagne ist in dieser Periode bewusst auf Firmenebene gebucht
   (FirmenebenenBuchung).
4. **geschluesselt ohne Mapping** (T-130, Rückfall): nichts davon, aber die Plattform ist ein
   bekannter Kanal (calc/kanaele.py: Otto, About You ...). Die Kosten bleiben im Kanal des
   Imports (dem beim Upload gewählten Kanal) und werden dort nach dem Verteilschlüssel dieses Kanals
   (Standard Nettoumsatz der Produkte im Monat) verteilt, gekennzeichnet als „ohne Mapping“. So
   bekommt About You nie Avocado- oder Otto-Umsätze und umgekehrt. Weicht der Kanal der Plattform
   (z. B. „AY“) vom Upload-Kanal ab, steht das als Hinweis an der Einordnung.
5. **nicht_zugeordnet**: nichts davon und die Plattform ist unbekannt (z. B. Google). Das blockiert
   den Monatsabschluss (apps/ads/abstimmung.py). Die ausdrückliche Firmenebenenbuchung (3.) hat
   Vorrang vor dem Rückfall.

`einordne_saetze` liefert diese Einordnung. Daraus bauen beide Verbraucher ihre Sicht, damit die
Regel nirgends doppelt steht: die Abstimmung am Abschluss (`abstimmung.buchungen_der_periode`) und
die Eingabe für den Rechenkern (`ausgaben_der_periode`; dort bleiben „firma“ und „nicht
zugeordnet“ auf der Firmenebene, damit keine Ads aus DB2 verschwinden).

Produkte und Töpfe werden im Rechenkern über Texte angesprochen: Produkt = Primärschlüssel als
Text, Kanal und Produktgruppe = Name.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from apps.imports.models import Artikel, Import, Periode
from calc.ads_verteilung import Ausgabe, Topf
from calc.kanaele import gleicher_kanal, kuerzel_fuer
from calc.verteilung import largest_remainder, verteile_nach_gewicht

from .itemzuordnung import sku_zuordnung
from .models import (
    AdsKostensatz,
    FirmenebenenBuchung,
    Kampagnenzuordnung,
)
from .varianten import verteile_ausgabe


@dataclass(frozen=True)
class Einordnung:
    satz: AdsKostensatz
    art: str  # direkt | geschluesselt | firma | nicht_zugeordnet
    ziel: str  # Anzeigetext: Artikelnummer, Name des Topfs, "Firmenebene" oder "plattform/kampagne"
    artikel_id: int | None = None  # nur bei direkt
    topf: Topf | None = None  # nur bei geschluesselt
    # Marktplatz-Artikel mit mehreren Varianten-SKUs (T-127): (Artikel-ID, Artikelnummer, Betrag) je
    # SKU, nach Nettoumsatz im Kanal und Monat verteilt; die Beträge ergeben genau den Kostensatz.
    verteilung: tuple[tuple[int, str, Decimal], ...] = ()
    ohne_mapping: bool = False  # Rückfall: Kanal des Imports, keine Zuordnung vorhanden
    hinweis: str = ""  # z. B. Plattform und Upload-Kanal passen nicht zusammen
    quelle: str = ""  # bei direkt: „Item-ID“, „Item-ID (Variante)“ oder „Kampagne“


@dataclass(frozen=True)
class PlattformInfo:
    """Von der Plattform gemeldete Werte eines Artikels (nur Information, nie verrechnet)."""

    umsatz: Decimal | None = None  # Summe „Umsatz“/„Ad GMV“ der direkten Kostensätze
    roas: Decimal | None = None  # ROAS laut Plattform, gewichtet nach Kosten


@dataclass(frozen=True)
class AdsDaten:
    ausgaben: list[Ausgabe]
    conversion: dict[
        str, Decimal
    ]  # Conversion-Wert je Artikel (nur direkt, nur wo geliefert)
    vorhanden: bool  # gibt es in der Periode überhaupt Ads-Kosten?
    plattform: dict[str, PlattformInfo] = field(
        default_factory=dict
    )  # je Artikel, nur Info
    ohne_mapping: Decimal = Decimal(0)  # Summe der Kosten im Rückfall (ohne Mapping)
    hinweise: tuple[str, ...] = ()  # z. B. Kanalabweichungen, einmal je Fall


def _zuordnungen() -> dict[tuple[str, str, str], list[Kampagnenzuordnung]]:
    je_kampagne: dict[tuple[str, str, str], list[Kampagnenzuordnung]] = defaultdict(
        list
    )
    alle = Kampagnenzuordnung.objects.select_related(
        "kanal", "artikelgruppe", "artikel"
    )
    for z in alle.order_by("gueltig_ab"):
        je_kampagne[(z.plattform, z.konto, z.kampagne)].append(z)
    return je_kampagne


def _gueltig(liste: list[Kampagnenzuordnung], datum: date) -> Kampagnenzuordnung | None:
    treffer = None
    for z in liste:  # aufsteigend nach gueltig_ab
        if z.gueltig_ab <= datum:
            treffer = z
    return treffer


def einordne_saetze(periode: Periode) -> list[Einordnung]:
    """Ordnet jeden Kostensatz der Periode einer Art zu (Reihenfolge nach Kostendatum)."""
    saetze = (
        AdsKostensatz.objects.filter(
            datum__gte=periode.beginn,
            datum__lte=periode.ende,
            import_lauf__status=Import.Status.UEBERNOMMEN,
        )
        .order_by("datum", "id")
        .select_related("import_lauf__kanal")
    )
    skus_je_id = sku_zuordnung()
    alle_skus = {sku for liste in skus_je_id.values() for sku in liste}
    artikel_je_sku = {
        a.artikelnummer: a for a in Artikel.objects.filter(artikelnummer__in=alle_skus)
    }
    firma = {
        (f.plattform, f.konto, f.kampagne)
        for f in FirmenebenenBuchung.objects.filter(periode=periode)
    }
    zuordnungen = _zuordnungen()
    ergebnis: list[Einordnung] = []
    for s in saetze:
        skus = [
            sku
            for sku in skus_je_id.get((s.plattform, s.item_id), [])
            if sku in artikel_je_sku
        ]
        if len(skus) == 1:  # eine SKU: direkt auf dieses Produkt
            artikel = artikel_je_sku[skus[0]]
            ergebnis.append(Einordnung(s, "direkt", artikel.artikelnummer, artikel.pk))
            continue
        if (
            len(skus) > 1
        ):  # mehrere Varianten: nach Nettoumsatz im Kanal und Monat verteilen
            try:
                teile = verteile_ausgabe(
                    s.kosten_netto, skus, periode, s.import_lauf.kanal
                )
            except ValueError:  # nur der Versand übrig: wie nicht gemappt weiter
                teile = {}
            teile = {sku: b for sku, b in teile.items() if b != 0}
            if teile:
                ergebnis.append(
                    Einordnung(
                        s,
                        "direkt",
                        ", ".join(sorted(teile)) + " (Varianten)",
                        quelle="Item-ID (Variante)",
                        verteilung=tuple(
                            (artikel_je_sku[sku].pk, sku, betrag)
                            for sku, betrag in sorted(teile.items())
                        ),
                    )
                )
                continue
        z = _gueltig(zuordnungen.get((s.plattform, s.konto, s.kampagne), []), s.datum)
        if z is not None:
            topf = z.topf
            if isinstance(topf, Artikel):
                ergebnis.append(
                    Einordnung(
                        s, "direkt", topf.artikelnummer, topf.pk, quelle="Kampagne"
                    )
                )
            else:
                art = "kanal" if z.kanal is not None else "gruppe"
                ergebnis.append(
                    Einordnung(s, "geschluesselt", str(topf), topf=Topf(art, topf.name))
                )
        elif (s.plattform, s.konto, s.kampagne) in firma:
            ergebnis.append(Einordnung(s, "firma", "Firmenebene"))
        elif kuerzel_fuer(s.plattform) is None:
            ergebnis.append(
                Einordnung(s, "nicht_zugeordnet", f"{s.plattform}/{s.kampagne}")
            )
        else:
            kanal = s.import_lauf.kanal
            hinweis = ""
            if not gleicher_kanal(s.plattform, kanal.name):
                hinweis = (
                    f"Plattform {s.plattform}, aber im Kanal {kanal.name} hochgeladen: "
                    f"die Kosten bleiben im Kanal {kanal.name}"
                )
            ergebnis.append(
                Einordnung(
                    s,
                    "geschluesselt",
                    f"{kanal.name} (ohne Mapping)",
                    topf=Topf("kanal", kanal.name),
                    ohne_mapping=True,
                    hinweis=hinweis,
                )
            )
    return ergebnis


def _verteile_betrag(
    betrag: Decimal | None, gewichte: dict[str, Decimal]
) -> dict[str, Decimal] | None:
    """Geldbetrag im Verhältnis der Gewichte auf den Cent verteilt; None bleibt None."""
    if betrag is None:
        return None
    if len(gewichte) == 1:
        return {next(iter(gewichte)): betrag}
    return dict(verteile_nach_gewicht(betrag, gewichte))


def _verteile_zahl(anzahl: int, gewichte: dict[str, Decimal]) -> dict[str, int]:
    """Ganze Zahl (Klicks) im Verhältnis der Gewichte, Σ bleibt genau `anzahl`."""
    schluessel = sorted(gewichte)
    anteile = largest_remainder(anzahl, [gewichte[k] for k in schluessel], schluessel)
    return dict(zip(schluessel, anteile, strict=True))


def ausgaben_der_periode(periode: Periode) -> AdsDaten:
    """Eingabe für calc/ads_verteilung.py aus der Einordnung der Periode."""
    einordnungen = einordne_saetze(periode)
    ausgaben: list[Ausgabe] = []
    conversion: dict[str, Decimal] = {}
    umsatz: dict[str, Decimal] = {}
    roas_summe: dict[str, Decimal] = {}  # Σ ROAS × Kosten
    roas_kosten: dict[str, Decimal] = {}  # Σ Kosten der Sätze mit ROAS
    for e in einordnungen:
        k = e.satz
        klicks = Decimal(k.klicks)
        if e.art == "direkt":
            # Ein Produkt, oder mehrere Varianten mit ihrem Anteil. Klicks, Conversion und
            # Plattform-Umsatz werden im selben Verhältnis wie die Kosten verteilt, centgenau
            # (Largest Remainder), damit keine unendlichen Dezimalbrüche entstehen.
            teile = e.verteilung or ((e.artikel_id, "", k.kosten_netto),)
            gewichte = {str(a): anteil for a, _, anteil in teile}
            klicks_je = _verteile_zahl(k.klicks, gewichte)
            conv_je = _verteile_betrag(k.conversion_wert, gewichte)
            umsatz_je = _verteile_betrag(k.plattform_umsatz, gewichte)
            for artikel, anteil in gewichte.items():
                ausgaben.append(
                    Ausgabe(anteil, Decimal(klicks_je[artikel]), artikel=artikel)
                )
                if conv_je is not None and k.item_id:
                    conversion[artikel] = (
                        conversion.get(artikel, Decimal(0)) + conv_je[artikel]
                    )
                if umsatz_je is not None:
                    umsatz[artikel] = (
                        umsatz.get(artikel, Decimal(0)) + umsatz_je[artikel]
                    )
                if k.plattform_roas is not None and anteil > 0:
                    roas_summe[artikel] = (
                        roas_summe.get(artikel, Decimal(0)) + k.plattform_roas * anteil
                    )
                    roas_kosten[artikel] = roas_kosten.get(artikel, Decimal(0)) + anteil
        elif e.art == "geschluesselt":
            ausgaben.append(Ausgabe(k.kosten_netto, klicks, topf=e.topf))
        else:  # firma und nicht_zugeordnet: auf der Firmenebene, damit nichts verschwindet
            ausgaben.append(Ausgabe(k.kosten_netto, klicks))
    plattform = {
        a: PlattformInfo(
            umsatz.get(a),
            roas_summe[a] / roas_kosten[a] if a in roas_summe else None,
        )
        for a in set(umsatz) | set(roas_summe)
    }
    ohne_mapping = sum(
        (e.satz.kosten_netto for e in einordnungen if e.ohne_mapping), Decimal(0)
    )
    hinweise = tuple(dict.fromkeys(e.hinweis for e in einordnungen if e.hinweis))
    return AdsDaten(
        ausgaben,
        conversion,
        bool(einordnungen),
        plattform,
        ohne_mapping,
        hinweise,
    )
