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
from calc.stufen import db_je_stufe

# Welches Feld der Datenzeile die Belegnummer trägt (für „Anzahl Belege“). Die Excel zählt die
# verschiedenen Belegnummern der Vorgänge (7-stellige Zahl, Spalte Belegnummer); die WaWi-Vorlage legt
# sie in `position` ab (Abstimmung mit W5, T-100).
BELEG_FELD = "position"
VERSAND_ARTIKELNUMMER = "1000"  # Artikel 1000 ist Versand, kein Produkt (Excel: nicht als Artikelzeile gezählt)
VARIABLE_BEZUGSOBJEKTE = (
    Stufe.Bezug.ARTIKEL,
    Stufe.Bezug.BESTELLUNG,
)  # Annahme [E]; alle übrigen Stufen = Fixkosten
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


@dataclass(frozen=True)
class Summen:
    """Perioden-Summen, aus denen alle Kennzahlen berechnet werden."""

    erloese: Decimal
    variable_kosten: Decimal
    fixkosten: Decimal
    belege: int = 0  # Anzahl verschiedener Belege (Excel „Überblick“)
    artikelzeilen: int = 0  # Erlöszeilen mit Artikel, ohne Artikel 1000 (Versand)


def summen(periode: Periode) -> Summen:
    """Erlöse, variable und Fixkosten; die Stufenkaskade rechnet db_je_stufe aus calc.stufen."""
    pruefe_periode(periode)
    erloese = NULL
    kosten: dict[str, Decimal] = {}
    zuordnung: dict[str, str] = {}
    belege: set[str] = set()
    artikelzeilen = 0
    for z in _zeilen(periode):
        if z.kostenart is None:
            erloese += _netto(z)
            beleg = getattr(z, BELEG_FELD)
            if beleg:
                belege.add(beleg)
            if (
                z.artikel is not None
                and z.artikel.artikelnummer != VERSAND_ARTIKELNUMMER
            ):
                artikelzeilen += 1
        else:
            name = z.kostenart.name
            kosten[name] = kosten.get(name, NULL) + _netto(z)
            zuordnung[name] = z.kostenart.stufe.name if z.kostenart.stufe else ""
    stufen = list(Stufe.objects.all())  # nach Reihenfolge sortiert
    bezug = {s.name: s.bezugsobjekt for s in stufen}
    ergebnisse = db_je_stufe(erloese, kosten, zuordnung, [s.name for s in stufen])
    variabel = sum(
        (e.kosten for e in ergebnisse if bezug[e.stufe] in VARIABLE_BEZUGSOBJEKTE), NULL
    )
    fix = sum(
        (e.kosten for e in ergebnisse if bezug[e.stufe] not in VARIABLE_BEZUGSOBJEKTE),
        NULL,
    )
    return Summen(erloese, variabel, fix, len(belege), artikelzeilen)
