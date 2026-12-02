"""Tabellenansicht wie die Excel (T-070, Gerüst [E]).

Eine Monatstabelle im Stil der DB-Rechnung: je Zeile ein Artikel (oder Kanal), Spalten für
Menge, Erlöse und je Stufe die Kosten und den DB nach dieser Stufe. Die Werte kommen aus dem
Rechenkern (calc.netto für Netto, calc.stufen.db_je_stufe für die Kaskade), gerundet wird nur
über calc.rundung.runde beim Ausweis.

Wie die Excel genau aussieht, steht noch nicht fest. Alles, was sich ändern wird, steht
deshalb hier oben an EINER Stelle:
- ZEILEN_NACH: was eine Zeile ist ("artikel" oder "kanal"),
- SPALTEN: Reihenfolge der Spaltengruppen; "stufen" steht für je Stufe (in konfigurierter
  Reihenfolge) die Spalten aus STUFEN_SPALTEN,
- BESCHRIFTUNG: Spaltenüberschriften, `{stufe}` wird durch den Stufennamen ersetzt.
Zwischensummen und die Reihenfolge der Zeilen folgen, sobald die Excel vorliegt.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from django.db.models import Q

from apps.imports.models import Datenzeile, Import, Periode, Stufe
from apps.imports.stufen import pruefe_periode
from calc.rundung import runde
from calc.stufen import db_je_stufe

from .auswertung import NULL, _netto

# ---- Einstellungen (Excel-Abgleich [E]) --------------------------------------------------
ZEILEN_NACH: Literal["artikel", "kanal"] = "artikel"
SPALTEN: tuple[str, ...] = ("zeile", "menge", "erloese", "stufen")
STUFEN_SPALTEN: tuple[str, ...] = ("kosten", "db")
BESCHRIFTUNG: dict[str, str] = {
    "zeile_artikel": "Artikel",
    "zeile_kanal": "Kanal",
    "menge": "Menge",
    "erloese": "Erlöse netto",
    "kosten": "Kosten {stufe}",
    "db": "DB nach {stufe}",
}
OHNE_ARTIKEL = "(ohne Artikel)"
# ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SpalteDef:
    key: str
    titel: str
    art: Literal["text", "geld", "zahl"]


@dataclass
class Tabelle:
    spalten: list[SpalteDef]
    zeilen: list[dict[str, object]]
    summe: dict[str, object]
    perioden: list[Periode] = field(default_factory=list)

    def als_listen(self) -> list[list[object]]:
        return [[z[s.key] for s in self.spalten] for z in self.zeilen]

    def zellen(self, zeile: dict[str, object]) -> list[tuple[str, object]]:
        """(Art, Wert) je Spalte in der Reihenfolge der Spaltendefinition (für die Anzeige)."""
        return [(s.art, zeile[s.key]) for s in self.spalten]

    @property
    def anzeige_zeilen(self) -> list[list[tuple[str, object]]]:
        return [self.zellen(z) for z in self.zeilen]

    @property
    def anzeige_summe(self) -> list[tuple[str, object]]:
        return self.zellen(self.summe)


def spalten_definition(
    stufen: Sequence[str],
    zeilen_nach: str | None = None,
    spalten: Sequence[str] | None = None,
) -> list[SpalteDef]:
    """Spaltenköpfe aus den Einstellungen oben (werden bei jedem Aufruf neu gelesen)."""
    zeilen_nach = zeilen_nach or ZEILEN_NACH
    spalten = SPALTEN if spalten is None else spalten
    ergebnis: list[SpalteDef] = []
    for gruppe in spalten:
        if gruppe == "zeile":
            ergebnis.append(
                SpalteDef("zeile", BESCHRIFTUNG[f"zeile_{zeilen_nach}"], "text")
            )
        elif gruppe == "menge":
            ergebnis.append(SpalteDef("menge", BESCHRIFTUNG["menge"], "zahl"))
        elif gruppe == "erloese":
            ergebnis.append(SpalteDef("erloese", BESCHRIFTUNG["erloese"], "geld"))
        elif gruppe == "stufen":
            for stufe in stufen:
                for teil in STUFEN_SPALTEN:
                    ergebnis.append(
                        SpalteDef(
                            f"{teil}:{stufe}",
                            BESCHRIFTUNG[teil].format(stufe=stufe),
                            "geld",
                        )
                    )
        else:
            raise ValueError(f"Unbekannte Spaltengruppe: {gruppe}")
    return ergebnis


def _zeilen(perioden: Sequence[Periode], kanal_id: int | None, artikel: str):
    qs = Datenzeile.objects.filter(
        import_lauf__periode__in=perioden,
        import_lauf__status=Import.Status.UEBERNOMMEN,
    ).select_related("kanal", "artikel", "kostenart__stufe")
    if kanal_id is not None:
        qs = qs.filter(kanal_id=kanal_id)
    if artikel:
        qs = qs.filter(
            Q(artikel__artikelnummer__icontains=artikel)
            | Q(artikel__bezeichnung__icontains=artikel)
        )
    return qs


def baue_tabelle(
    perioden: Sequence[Periode],
    kanal_id: int | None = None,
    artikel: str = "",
    zeilen_nach: str | None = None,
    spalten: Sequence[str] | None = None,
    sortierung: str = "zeile",
    absteigend: bool = False,
) -> Tabelle:
    """Baut die Tabelle für einen Zeitraum. Wirft StufenFehler, wenn die Zuordnung fehlt."""
    zeilen_nach = zeilen_nach or ZEILEN_NACH
    for periode in perioden:
        pruefe_periode(periode)
    stufen = list(Stufe.objects.values_list("name", flat=True))
    definition = spalten_definition(stufen, zeilen_nach, spalten)

    erloese: dict[str, Decimal] = {}
    mengen: dict[str, Decimal] = {}
    kosten: dict[str, dict[str, Decimal]] = {}
    zuordnung: dict[str, str] = {}
    for z in _zeilen(perioden, kanal_id, artikel):
        if zeilen_nach == "kanal":
            name = z.kanal.name
        elif z.artikel is not None:
            name = f"{z.artikel.artikelnummer} · {z.artikel.bezeichnung}"
        else:
            name = OHNE_ARTIKEL
        erloese.setdefault(name, NULL)
        mengen.setdefault(name, NULL)
        kosten.setdefault(name, {})
        if z.kostenart is None:
            erloese[name] += _netto(z)
            if z.menge is not None:
                mengen[name] += z.menge
        else:
            kosten[name][z.kostenart.name] = kosten[name].get(
                z.kostenart.name, NULL
            ) + _netto(z)
            if z.kostenart.stufe is not None:
                zuordnung[z.kostenart.name] = z.kostenart.stufe.name

    def zeile(name: str, e: Decimal, m: Decimal, k: dict[str, Decimal]):
        wert: dict[str, object] = {
            "zeile": name,
            "menge": m,
            "erloese": runde(e),
        }
        for s in db_je_stufe(e, k, zuordnung, stufen):
            wert[f"kosten:{s.stufe}"] = runde(s.kosten)
            wert[f"db:{s.stufe}"] = runde(s.db)
        return wert

    zeilen = [zeile(n, erloese[n], mengen[n], kosten[n]) for n in erloese]
    schluessel = sortierung if any(d.key == sortierung for d in definition) else "zeile"
    zeilen.sort(key=lambda r: (r[schluessel], r["zeile"]), reverse=absteigend)

    gesamt_k: dict[str, Decimal] = {}
    for k in kosten.values():
        for art, betrag in k.items():
            gesamt_k[art] = gesamt_k.get(art, NULL) + betrag
    summe = zeile(
        "Summe",
        sum(erloese.values(), NULL),
        sum(mengen.values(), NULL),
        gesamt_k,
    )
    return Tabelle(definition, zeilen, summe, list(perioden))
