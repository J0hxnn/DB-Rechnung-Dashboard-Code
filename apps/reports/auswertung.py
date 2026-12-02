"""Deckungsbeitrag je Kanal und je Artikel aus den übernommenen Datenzeilen (T-074).

Rechnet ausschließlich über den Rechenkern (calc/): Netto aus calc.netto, DB aus calc.formeln.
Annahmen, bis die Excel vorliegt [E] und hier an EINER Stelle änderbar sind:
- Datenzeile ohne Kostenart = Erlös; Datenzeile mit Kostenart = Kosten dieser Kostenart (Betrag positiv).
- Als variable Kosten für den DB zählen Kostenarten, deren Stufe in VARIABLE_STUFEN steht.
Nur Importe mit Status „übernommen“ zählen; die Stufenzuordnung muss vollständig sein.
"""

from dataclasses import dataclass
from decimal import Decimal

from apps.imports.models import Datenzeile, Import, Periode
from apps.imports.stufen import pruefe_periode
from calc.formeln import db
from calc.netto import Basis, Umsatz, nettoerloes
from calc.rundung import runde

VARIABLE_STUFEN = ("variabel",)
FIXKOSTEN_STUFEN = (
    "fix",
)  # Annahme [E]: Kostenarten dieser Stufen bilden den Fixkostenblock
NULL = Decimal(0)


@dataclass(frozen=True)
class DbZeile:
    name: str
    erloese: Decimal
    variable_kosten: Decimal
    db: Decimal

    @property
    def negativ(self) -> bool:
        return self.db < 0


def _netto(zeile: Datenzeile) -> Decimal:
    return nettoerloes(Umsatz(zeile.betrag, Basis(zeile.basis), zeile.steuersatz))


def _zeilen(periode: Periode):
    return Datenzeile.objects.filter(
        import_lauf__periode=periode, import_lauf__status=Import.Status.UEBERNOMMEN
    ).select_related("kanal", "artikel", "kostenart")


def _db_je(periode: Periode, schluessel) -> list[DbZeile]:
    """Gruppiert nach `schluessel(zeile)`; sortiert nach DB absteigend (Gleichstand: Name)."""
    pruefe_periode(periode)
    erloese: dict[str, Decimal] = {}
    kosten: dict[str, Decimal] = {}
    for z in _zeilen(periode):
        name = schluessel(z)
        if name is None:
            continue
        erloese.setdefault(name, NULL)
        kosten.setdefault(name, NULL)
        if z.kostenart is None:
            erloese[name] += _netto(z)
        elif z.kostenart.stufe in VARIABLE_STUFEN:
            kosten[name] += _netto(z)
    zeilen = [
        DbZeile(
            n, runde(erloese[n]), runde(kosten[n]), runde(db(erloese[n], kosten[n]))
        )
        for n in erloese
    ]
    return sorted(zeilen, key=lambda r: (-r.db, r.name))


def db_je_kanal(periode: Periode) -> list[DbZeile]:
    return _db_je(periode, lambda z: z.kanal.name)


def db_je_artikel(periode: Periode) -> list[DbZeile]:
    """Artikelzeilen ohne Artikelbezug (z. B. Kanalkosten) bleiben außen vor."""
    return _db_je(
        periode,
        lambda z: (
            f"{z.artikel.artikelnummer} · {z.artikel.bezeichnung}"
            if z.artikel
            else None
        ),
    )


@dataclass(frozen=True)
class Summen:
    """Perioden-Summen, aus denen alle Kennzahlen berechnet werden."""

    erloese: Decimal
    variable_kosten: Decimal
    fixkosten: Decimal


def summen(periode: Periode) -> Summen:
    pruefe_periode(periode)
    erloese = variable = fix = NULL
    for z in _zeilen(periode):
        if z.kostenart is None:
            erloese += _netto(z)
        elif z.kostenart.stufe in VARIABLE_STUFEN:
            variable += _netto(z)
        elif z.kostenart.stufe in FIXKOSTEN_STUFEN:
            fix += _netto(z)
    return Summen(erloese, variable, fix)
