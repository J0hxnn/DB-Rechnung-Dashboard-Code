"""Deckungsbeitrag je Kanal und je Artikel aus den übernommenen Datenzeilen (T-074).

Rechnet ausschließlich über den Rechenkern (calc/): Netto aus calc.netto, DB aus calc.formeln.
Annahmen, bis die Excel vorliegt [E] und hier an EINER Stelle änderbar sind:
- Datenzeile ohne Kostenart = Erlös; Datenzeile mit Kostenart = Kosten dieser Kostenart (Betrag positiv).
- Als variable Kosten für den DB zählen Kostenarten, deren Stufe (apps.imports.models.Stufe) ein
  Bezugsobjekt aus VARIABLE_BEZUGSOBJEKTE hat; die Stufen selbst sind konfiguriert (T-047).
Nur Importe mit Status „übernommen“ zählen; die Stufenzuordnung muss vollständig sein.
"""

from dataclasses import dataclass
from decimal import Decimal

from apps.imports.models import Datenzeile, Import, Kostenart, Periode, Stufe
from apps.imports.stufen import pruefe_periode
from calc.formeln import db
from calc.netto import Basis, Umsatz, nettoerloes
from calc.rundung import runde

VARIABLE_BEZUGSOBJEKTE = (Stufe.Bezug.ARTIKEL, Stufe.Bezug.BESTELLUNG)  # Annahme [E]
NULL = Decimal(0)


@dataclass(frozen=True)
class DbZeile:
    name: str
    erloese: Decimal
    variable_kosten: Decimal
    db: Decimal
    ref: int | None = None  # ID von Kanal/Artikel, für den Drill-down (T-071)

    @property
    def negativ(self) -> bool:
        return self.db < 0


def ist_variabel(kostenart: Kostenart) -> bool:
    return (
        kostenart.stufe is not None
        and kostenart.stufe.bezugsobjekt in VARIABLE_BEZUGSOBJEKTE
    )


def _netto(zeile: Datenzeile) -> Decimal:
    return nettoerloes(Umsatz(zeile.betrag, Basis(zeile.basis), zeile.steuersatz))


def _zeilen(periode: Periode):
    return Datenzeile.objects.filter(
        import_lauf__periode=periode, import_lauf__status=Import.Status.UEBERNOMMEN
    ).select_related("kanal", "artikel", "kostenart__stufe")


def _db_je(periode: Periode, schluessel) -> list[DbZeile]:
    """Gruppiert nach `schluessel(zeile)` = (ID, Name) oder None; sortiert nach DB absteigend
    (Gleichstand: Name)."""
    pruefe_periode(periode)
    erloese: dict[str, Decimal] = {}
    kosten: dict[str, Decimal] = {}
    refs: dict[str, int] = {}
    for z in _zeilen(periode):
        schl = schluessel(z)
        if schl is None:
            continue
        ref, name = schl
        refs[name] = ref
        erloese.setdefault(name, NULL)
        kosten.setdefault(name, NULL)
        if z.kostenart is None:
            erloese[name] += _netto(z)
        elif ist_variabel(z.kostenart):
            kosten[name] += _netto(z)
    zeilen = [
        DbZeile(
            n,
            runde(erloese[n]),
            runde(kosten[n]),
            runde(db(erloese[n], kosten[n])),
            refs[n],
        )
        for n in erloese
    ]
    return sorted(zeilen, key=lambda r: (-r.db, r.name))


def db_je_kanal(periode: Periode) -> list[DbZeile]:
    return _db_je(periode, lambda z: (z.kanal_id, z.kanal.name))


def db_je_artikel(periode: Periode) -> list[DbZeile]:
    """Artikelzeilen ohne Artikelbezug (z. B. Kanalkosten) bleiben außen vor."""
    return _db_je(
        periode,
        lambda z: (
            (z.artikel_id, f"{z.artikel.artikelnummer} · {z.artikel.bezeichnung}")
            if z.artikel
            else None
        ),
    )
