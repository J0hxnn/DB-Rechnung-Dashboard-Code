"""Excel-Abgleich als Golden-File-Test (T-058, Gerüst).

Ein Referenzmonat ist ein Ordner ``tests/fixtures/referenz/<monat>/`` mit vier CSV-Dateien
(UTF-8, Trennzeichen ``;``, Dezimalpunkt, erste Zeile = Kopf):

- ``daten.csv``: Rohdaten ``kanal;artikel;kostenart;betrag;basis;steuersatz`` (artikel und
  kostenart leer = keiner; steuersatz als Anteil, z. B. 0.19, nur bei brutto nötig).
- ``stufen.csv``: ``stufe;reihenfolge`` (die DB-Stufen in Rechenreihenfolge).
- ``kostenarten.csv``: ``kostenart;stufe`` (jede Kostenart genau einer Stufe).
- ``erwartet.csv``: ``ebene;schluessel;feld;wert`` mit den Zellen aus der Excel. ``ebene`` ist
  ``gesamt`` (schluessel leer), ``kanal`` oder ``artikel``; ``feld`` ist ``erloese``,
  ``kosten:<Stufe>`` oder ``db:<Stufe>``.

`vergleiche_monat` rechnet die Rohdaten ausschließlich mit calc/ nach (Netto aus calc.netto,
Stufenkaskade aus calc.stufen, Rundung aus calc.rundung) und vergleicht jede erwartete Zelle
centgenau (Toleranz 0,00 €). Abweichungen kommen als Liste mit Zelle, erwartet, berechnet und
Differenz zurück. Zellen, die berechnet, aber nicht erwartet werden, sind keine Abweichung
(die Excel kennt sie evtl. nicht) und werden nur gezählt.

Annahmen [E], bis die Excel vorliegt: Datenzeile ohne Kostenart = Erlös, mit Kostenart = Kosten
(Betrag positiv); Zeilen ohne Artikel zählen in ``gesamt`` und ``kanal``, nicht in ``artikel``.
"""

import csv
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from calc.netto import Basis, Umsatz, nettoerloes
from calc.rundung import runde
from calc.stufen import db_je_stufe

NULL = Decimal(0)
EBENEN = ("gesamt", "kanal", "artikel")


class ReferenzFehler(ValueError):
    """Der Referenzordner ist unvollständig oder fehlerhaft."""


@dataclass(frozen=True)
class Abweichung:
    zelle: str  # z. B. "kanal/Shop A/db:DB I"
    erwartet: Decimal
    berechnet: Decimal | None  # None: Plattform liefert die Zelle gar nicht
    differenz: Decimal | None

    def zeile(self) -> str:
        berechnet = "nicht berechnet" if self.berechnet is None else str(self.berechnet)
        diff = "-" if self.differenz is None else f"{self.differenz:+}"
        return f"{self.zelle}: Excel {self.erwartet}, Plattform {berechnet}, Differenz {diff}"


@dataclass
class Abgleich:
    monat: str
    verglichen: int = 0
    zusaetzlich: int = 0  # berechnet, aber nicht in der Excel
    abweichungen: list[Abweichung] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.abweichungen

    def bericht(self) -> str:
        kopf = (
            f"Monat {self.monat}: {self.verglichen} Zellen verglichen, "
            f"{len(self.abweichungen)} Abweichung(en)"
        )
        return "\n".join([kopf, *(a.zeile() for a in self.abweichungen)])


def _lies(ordner: Path, name: str, spalten: Iterable[str]) -> list[dict[str, str]]:
    pfad = ordner / name
    if not pfad.is_file():
        raise ReferenzFehler(f"{pfad} fehlt")
    with pfad.open(encoding="utf-8", newline="") as f:
        leser = csv.DictReader(f, delimiter=";")
        fehlend = [s for s in spalten if s not in (leser.fieldnames or [])]
        if fehlend:
            raise ReferenzFehler(f"{name}: Spalte(n) fehlen: {', '.join(fehlend)}")
        return list(leser)


def _dec(text: str, ort: str) -> Decimal:
    try:
        return Decimal(text.strip())
    except InvalidOperation:
        raise ReferenzFehler(f"{ort}: „{text}“ ist keine Zahl") from None


@dataclass(frozen=True)
class _Zeile:
    kanal: str
    artikel: str
    kostenart: str
    netto: Decimal


def _daten(ordner: Path) -> list[_Zeile]:
    zeilen = []
    for nr, z in enumerate(
        _lies(
            ordner,
            "daten.csv",
            ("kanal", "artikel", "kostenart", "betrag", "basis", "steuersatz"),
        ),
        start=2,
    ):
        ort = f"daten.csv Zeile {nr}"
        satz = z["steuersatz"].strip()
        try:
            basis = Basis(z["basis"].strip())
        except ValueError:
            raise ReferenzFehler(f"{ort}: Basis „{z['basis']}“ ungültig") from None
        netto = nettoerloes(
            Umsatz(_dec(z["betrag"], ort), basis, _dec(satz, ort) if satz else None)
        )
        zeilen.append(
            _Zeile(
                z["kanal"].strip(), z["artikel"].strip(), z["kostenart"].strip(), netto
            )
        )
    return zeilen


def _gruppen(
    zeilen: list[_Zeile], schluessel: Callable[[_Zeile], str | None]
) -> dict[str, tuple[Decimal, dict[str, Decimal]]]:
    erloese: dict[str, Decimal] = {}
    kosten: dict[str, dict[str, Decimal]] = {}
    for z in zeilen:
        name = schluessel(z)
        if name is None:
            continue
        erloese.setdefault(name, NULL)
        kosten.setdefault(name, {})
        if z.kostenart:
            kosten[name][z.kostenart] = kosten[name].get(z.kostenart, NULL) + z.netto
        else:
            erloese[name] += z.netto
    return {n: (erloese[n], kosten[n]) for n in erloese}


def berechne_zellen(ordner: Path) -> dict[str, Decimal]:
    """Rechnet den Monat mit calc/ nach: {"ebene/schluessel/feld": Wert}."""
    stufen = [
        s["stufe"].strip()
        for s in sorted(
            _lies(ordner, "stufen.csv", ("stufe", "reihenfolge")),
            key=lambda s: int(s["reihenfolge"]),
        )
    ]
    zuordnung = {
        k["kostenart"].strip(): k["stufe"].strip()
        for k in _lies(ordner, "kostenarten.csv", ("kostenart", "stufe"))
    }
    zeilen = _daten(ordner)
    ebenen: dict[str, Callable[[_Zeile], str | None]] = {
        "gesamt": lambda z: "",
        "kanal": lambda z: z.kanal,
        "artikel": lambda z: z.artikel or None,
    }
    zellen: dict[str, Decimal] = {}
    for ebene, schluessel in ebenen.items():
        for name, (erloese, kosten) in _gruppen(zeilen, schluessel).items():
            basis = f"{ebene}/{name}"
            zellen[f"{basis}/erloese"] = runde(erloese)
            for s in db_je_stufe(erloese, kosten, zuordnung, stufen):
                zellen[f"{basis}/kosten:{s.stufe}"] = runde(s.kosten)
                zellen[f"{basis}/db:{s.stufe}"] = runde(s.db)
    return zellen


def erwartete_zellen(ordner: Path) -> dict[str, Decimal]:
    zellen: dict[str, Decimal] = {}
    for nr, z in enumerate(
        _lies(ordner, "erwartet.csv", ("ebene", "schluessel", "feld", "wert")), start=2
    ):
        ebene = z["ebene"].strip()
        if ebene not in EBENEN:
            raise ReferenzFehler(f"erwartet.csv Zeile {nr}: Ebene „{ebene}“ unbekannt")
        zelle = f"{ebene}/{z['schluessel'].strip()}/{z['feld'].strip()}"
        if zelle in zellen:
            raise ReferenzFehler(f"erwartet.csv Zeile {nr}: Zelle {zelle} doppelt")
        zellen[zelle] = _dec(z["wert"], f"erwartet.csv Zeile {nr}")
    if not zellen:
        raise ReferenzFehler("erwartet.csv enthält keine Zellen")
    return zellen


def vergleiche_monat(ordner: Path) -> Abgleich:
    """Vergleicht jede erwartete Zelle mit der Nachrechnung; Toleranz 0,00 €."""
    berechnet = berechne_zellen(ordner)
    erwartet = erwartete_zellen(ordner)
    ergebnis = Abgleich(ordner.name)
    for zelle, soll in erwartet.items():
        ergebnis.verglichen += 1
        ist = berechnet.get(zelle)
        if ist is None:
            ergebnis.abweichungen.append(Abweichung(zelle, soll, None, None))
        elif ist != soll:
            ergebnis.abweichungen.append(Abweichung(zelle, soll, ist, ist - soll))
    ergebnis.zusaetzlich = len(berechnet.keys() - erwartet.keys())
    return ergebnis


def referenzmonate(wurzel: Path) -> list[Path]:
    """Alle Monatsordner unter `wurzel` (Ordner mit erwartet.csv), sortiert."""
    return sorted(
        p for p in wurzel.iterdir() if p.is_dir() and (p / "erwartet.csv").is_file()
    )
