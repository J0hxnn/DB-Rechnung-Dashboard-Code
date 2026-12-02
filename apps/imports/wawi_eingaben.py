"""Eingabewerte der Excel-Kette aus den WaWi-Importen (T-100, Abgleich gegen calc/abgleich_vorgaenge).

Aus den Datenzeilen eines WaWi-Imports entstehen je Verkaufszeile die Eingaben, die der Rechenkern
(calc/vorgang) aus dem WaWi-Export bekommt: Beleg, Kanal, Artikelnummer, Summe brutto,
Liefermenge und die rohe Retourenmenge. EK, Land und Versandkosten kommen aus Artikelstamm und
SLS-Rechnungen (T-132, T-133), nicht aus dem WaWi-Export.

Retouren: Eine Retourenzeile ist eine Datenzeile mit negativer Menge und Positionsnummer „RET…“
(Importformat apps/imports/wawi.py). Verknüpft wird wie in der Excel über die **Vorgangsbezeichnung**
(Verkaufszeile) und den Artikel: Die Vorgangsbezeichnung ist die erste Nummer der Auftragsnummer
(„extern,intern“ -> „extern“). Die Menge wird für jede passende Verkaufszeile gezählt (wie in der Excel)
und erst im Rechenkern auf die gelieferte Menge begrenzt. `auftragsnummern()` liefert dagegen alle
Nummern (für den Abgleich mit der Avocado-Abrechnung).
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from .models import Datenzeile

NULL = Decimal(0)


@dataclass(frozen=True)
class Eingabe:
    zeile_nr: int  # Zeile in der Quelldatei
    beleg: str
    kanal: str
    artikelnummer: str
    summe_brutto: Decimal
    menge_liefer: Decimal
    retoure_roh: Decimal


def auftragsnummern(bestellnummer: str) -> list[str]:
    """„A123,4567“ -> ["A123", "4567"] (ohne Leerraum, ohne Dubletten, Reihenfolge bleibt)."""
    gesehen: list[str] = []
    for teil in bestellnummer.split(","):
        teil = teil.strip()
        if teil and teil not in gesehen:
            gesehen.append(teil)
    return gesehen


_ZAHL_MIT_PUNKT = re.compile(r"^\d+\.\d+$")


def vorgangsbezeichnung(bestellnummer: str) -> str:
    """Schlüssel der Retouren: die erste Nummer der Auftragsnummer (Vorgangsbezeichnung der Excel).

    „ext1,int2“ -> „ext1“. Eine rein numerische Auftragsnummer mit Punkt („21621638.1“) ist die
    Excel-Zahl-Fassung von „21621638,1“ (das Komma wurde zum Dezimaltrenner): auch dort zählt der
    Teil vor dem Trenner.
    """
    text = bestellnummer.strip()
    if _ZAHL_MIT_PUNKT.match(text):
        return text.split(".")[0]
    return text.split(",")[0].strip()


def ist_retoure(zeile: Datenzeile) -> bool:
    return zeile.position.upper().startswith("RET") and (zeile.menge or NULL) < 0


def _retourenindex(
    retouren: list[Datenzeile],
) -> dict[tuple[str, str], list[int]]:
    """(Vorgangsbezeichnung, Artikelnummer) -> Positionen der Retourenzeilen in der Liste."""
    index: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i, r in enumerate(retouren):
        artikel = r.artikel.artikelnummer if r.artikel else ""
        index[(vorgangsbezeichnung(r.bestellnummer), artikel)].append(i)
    return index


def eingaben(verkaeufe: list[Datenzeile], retouren: list[Datenzeile]) -> list[Eingabe]:
    """Eingabewerte je Verkaufszeile (in der Reihenfolge der Quelldatei).

    Rohe Retourenmenge wie in der Excel: Summe der Retouren mit gleicher Vorgangsbezeichnung (erste
    Nummer der Auftragsnummer) und gleichem Artikel; der Rechenkern begrenzt auf die gelieferte Menge.
    """
    index = _retourenindex(retouren)
    ergebnis = []
    for z in sorted(verkaeufe, key=lambda x: x.zeile_nr):
        artikel = z.artikel.artikelnummer if z.artikel else ""
        treffer = index.get((vorgangsbezeichnung(z.bestellnummer), artikel), ())
        roh = sum((-(retouren[i].menge or NULL) for i in treffer), NULL)
        ergebnis.append(
            Eingabe(
                z.zeile_nr,
                z.position,
                z.kanal.name,
                artikel,
                z.betrag,
                z.menge or NULL,
                roh,
            )
        )
    return ergebnis
