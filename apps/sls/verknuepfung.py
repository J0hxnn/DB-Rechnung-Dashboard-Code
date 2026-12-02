"""Verknüpfung der SLS-Rechnungen mit den Vorgängen (T-133), wie die Excel es macht.

Die Excel schlägt mit der **Vorgangs-Belegnummer** (7-stellig, in der Plattform
`Datenzeile.position`) als Zahl in der Spalte **Auftragsnummer** der SLS-Rechnungen nach
(`XLOOKUP(Belegnummer*1, Auftragsnummer als Zahl, …)`), nicht in der 10-stelligen SLS-Belegnummer.
Es gilt der **erste Treffer** (Reihenfolge der Datei, bei mehreren Importen der ältere zuerst); eine
Summe über mehrere Rechnungszeilen desselben Auftrags bildet die Excel nicht. Versand je Artikel =
Gesamt / Anz. Art. dieser einen Zeile (ungerundet, wie die fertige Spalte „Gesamt SLS“ der Excel).
Land = Länderbezeichnung dieser Zeile. Ein Beleg ohne Treffer fehlt im Ergebnis (calc.vorgang
rechnet dann mit 0 und dem Standardland).

Beispiele (erfunden): Vorgangs-Belegnummer „2608554“ trifft die SLS-Zeile mit Auftragsnummer
„2608554“ (SLS-Belegnummer z. B. „2600000042“, die zählt hier nicht); „02608554“ und „2608554.0“
treffen dieselbe Zeile (Zahl wie bei *1); „A-77“ ist keine Zahl und trifft nie.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from apps.imports.models import Import

from .models import SlsRechnung

BLOCK = 500  # Parametergrenze der Datenbank
_ZAHL = re.compile(r"^\d+(\.0+)?$")


def auftrag_schluessel(wert: object) -> str:
    """Auftrags- bzw. Belegnummer als Zahl, wie die Excel mit `*1`: „02608554“ → „2608554“.

    Alles, was keine ganze Zahl ist (Buchstaben, Leerstellen), ergibt "" und trifft nie."""
    text = str(wert).strip()
    if not _ZAHL.match(text):
        return ""
    return str(int(text.split(".")[0]))


@dataclass(frozen=True)
class SlsInfo:
    je_artikel: Decimal
    land: str


def sls_je_beleg(belege: Iterable[str]) -> dict[str, SlsInfo]:
    """{Vorgangs-Belegnummer: SlsInfo} aus dem jeweils ersten Treffer der übernommenen Importe."""
    je_schluessel: dict[str, list[str]] = {}
    for beleg in belege:
        schluessel = auftrag_schluessel(beleg)
        if schluessel:
            je_schluessel.setdefault(schluessel, []).append(beleg)
    schluessel_liste = sorted(je_schluessel)
    erste: dict[str, SlsRechnung] = {}
    for i in range(0, len(schluessel_liste), BLOCK):
        zeilen = SlsRechnung.objects.filter(
            auftrag_schluessel__in=schluessel_liste[i : i + BLOCK],
            import_lauf__status=Import.Status.UEBERNOMMEN,
        ).order_by("import_lauf_id", "zeile_nr")
        for z in zeilen:
            erste.setdefault(z.auftrag_schluessel, z)  # der erste Treffer gilt
    ergebnis: dict[str, SlsInfo] = {}
    for schluessel, z in erste.items():
        info = SlsInfo(z.je_artikel, z.land)
        for beleg in je_schluessel[schluessel]:
            ergebnis[beleg] = info
    return ergebnis
