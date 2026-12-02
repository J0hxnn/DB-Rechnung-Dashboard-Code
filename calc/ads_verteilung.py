"""Ads je Produkt verteilen und DB2 rechnen (T-113, T-117), reine Funktionen auf Decimal.

DB2 (nach Ads) = DB1 − Ads direkt − Ads geschlüsselt. Ungerundet; die Verteilung selbst läuft
centgenau über `calc.verteilung.verteile` (T-114, Largest Remainder).

Zuordnung einer Ausgabe (eine Zeile Werbekosten):
1. Hat sie ein Produkt (Produkt-ID aufgelöst) oder gehört ihre Kampagne direkt zu einem
   Produkt (Topf „artikel“): **Ads direkt** für dieses Produkt.
2. Sonst, mit Kostentopf Kanal oder Produktgruppe: **Ads geschlüsselt**, verteilt auf die
   Produkte des Topfs nach dem Verteilschlüssel des Topfs (Standard Nettoumsatz; Stückzahl,
   Klicks, DB1).
3. Ohne Kostentopf, oder wenn der Topf keine Produkte mit Gewicht hat: **Firmenebene** (die
   Ads gehen nie verloren, ein Hinweis nennt den Grund).

Verteilschlüssel: Nettoumsatz und Stückzahl nehmen die Werte im Topf (Kanal: nur dieser Kanal),
Klicks die Klicks der direkt zugeordneten Zeilen je Produkt. DB1 als Schlüssel gibt mehr Ads auf
Produkte mit hohem DB1 und **verschleiert Verluste**: Er ist nur mit Warnhinweis zulässig.
Negative Gewichte zählen als 0. Ein Produkt mit Ads, aber ohne Umsatz erscheint mit DB1 0 und
negativem DB2.
"""

from collections import defaultdict
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from importlib import import_module

NULL = Decimal(0)
TOPF_ARTEN = ("kanal", "gruppe", "artikel")

Verteiler = Callable[[Decimal, Mapping[str, Decimal]], Mapping[str, Decimal]]


class Schluessel(Enum):
    NETTOUMSATZ = "Nettoumsatz"
    STUECKZAHL = "Stückzahl"
    KLICKS = "Klicks"
    DB1 = "DB1"


def _dec(wert: object, name: str) -> Decimal:
    if isinstance(wert, bool) or not isinstance(wert, Decimal):
        raise TypeError(f"{name}: Decimal erwartet, nicht {type(wert).__name__}")
    return wert


@dataclass(frozen=True)
class Topf:
    """Kostentopf einer Kampagne: ein Kanal, eine Produktgruppe oder ein Produkt."""

    art: str
    name: str

    def __post_init__(self) -> None:
        if self.art not in TOPF_ARTEN:
            raise ValueError(
                f"Topfart {self.art!r} unbekannt, erlaubt: {', '.join(TOPF_ARTEN)}"
            )


@dataclass(frozen=True)
class Verkauf:
    """Umsatz, Stückzahl und DB1 eines Produkts in einem Kanal (eine Zeile je Produkt und Kanal)."""

    artikel: str
    kanal: str
    gruppe: str | None
    nettoumsatz: Decimal
    stueck: Decimal
    db1: Decimal

    def __post_init__(self) -> None:
        for name in ("nettoumsatz", "stueck", "db1"):
            _dec(getattr(self, name), name)


@dataclass(frozen=True)
class Ausgabe:
    """Werbekosten (netto): direkt einem Produkt, einem Kostentopf oder niemandem zugeordnet."""

    betrag: Decimal
    klicks: Decimal
    artikel: str | None = None
    topf: Topf | None = None

    def __post_init__(self) -> None:
        _dec(self.betrag, "betrag")
        _dec(self.klicks, "klicks")


@dataclass(frozen=True)
class ArtikelAds:
    artikel: str
    nettoumsatz: Decimal
    db1: Decimal
    ads_direkt: Decimal
    ads_geschluesselt: Decimal
    schluessel: tuple[
        str, ...
    ]  # genutzte Verteilschlüssel, leer ohne geschlüsselte Ads

    @property
    def ads(self) -> Decimal:
        return self.ads_direkt + self.ads_geschluesselt

    @property
    def db2(self) -> Decimal:
        return self.db1 - self.ads_direkt - self.ads_geschluesselt


@dataclass(frozen=True)
class AdsVerteilung:
    artikel: dict[str, ArtikelAds]
    firmenebene_ads: Decimal
    warnungen: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ads_gesamt(self) -> Decimal:
        return sum((a.ads for a in self.artikel.values()), NULL) + self.firmenebene_ads

    @property
    def db2_firmenebene(self) -> Decimal:
        return -self.firmenebene_ads

    @property
    def db2_gesamt(self) -> Decimal:
        """DB2 aller Produkte plus Firmenebene."""
        return sum((a.db2 for a in self.artikel.values()), NULL) + self.db2_firmenebene


def _standard_verteiler() -> Verteiler:
    try:
        modul = import_module("calc.verteilung")
    except ImportError:
        raise ImportError(
            "calc/verteilung.py (centgenaue Verteilung, T-114) fehlt: Verteiler übergeben "
            "oder T-114 abwarten"
        ) from None
    verteiler: Verteiler = modul.verteile
    return verteiler


def _gewicht(
    schluessel: Schluessel,
    nettoumsatz: Decimal,
    stueck: Decimal,
    db1: Decimal,
    klicks: Decimal,
) -> Decimal:
    wert = {
        Schluessel.NETTOUMSATZ: nettoumsatz,
        Schluessel.STUECKZAHL: stueck,
        Schluessel.DB1: db1,
        Schluessel.KLICKS: klicks,
    }[schluessel]
    return max(wert, NULL)


def verteile_ads(
    verkaeufe: Sequence[Verkauf],
    ausgaben: Sequence[Ausgabe],
    schluessel: Mapping[Topf, Schluessel] | None = None,
    verteiler: Verteiler | None = None,
    ohne_ads: Collection[str] = (),
) -> AdsVerteilung:
    """Verteilt die Ausgaben auf Produkte und Firmenebene und liefert DB2 je Produkt.

    `ohne_ads`: Artikel, die nie Werbekosten bekommen (der Versand, Artikel 1000). Sie erhalten
    kein Gewicht im Verteilschlüssel; Ads, die direkt auf sie gebucht wären, gehen mit Hinweis
    auf die Firmenebene. Ihre Zeile (Umsatz, DB1) bleibt in der Auswertung.
    """
    schluessel = schluessel or {}
    gesperrt = frozenset(ohne_ads)
    umsatz: dict[str, Decimal] = defaultdict(lambda: NULL)
    stueck: dict[str, Decimal] = defaultdict(lambda: NULL)
    db1: dict[str, Decimal] = defaultdict(lambda: NULL)
    gruppe: dict[str, str] = {}
    je_kanal: dict[tuple[str, str], list[Decimal]] = defaultdict(
        lambda: [NULL, NULL, NULL]
    )
    for v in verkaeufe:
        umsatz[v.artikel] += v.nettoumsatz
        stueck[v.artikel] += v.stueck
        db1[v.artikel] += v.db1
        if v.gruppe is not None:
            gruppe.setdefault(v.artikel, v.gruppe)
        zeile = je_kanal[(v.kanal, v.artikel)]
        zeile[0] += v.nettoumsatz
        zeile[1] += v.stueck
        zeile[2] += v.db1

    direkt: dict[str, Decimal] = defaultdict(lambda: NULL)
    klicks: dict[str, Decimal] = defaultdict(lambda: NULL)
    toepfe: dict[Topf, Decimal] = defaultdict(lambda: NULL)
    firma = NULL
    gesperrt_warnung: set[str] = set()
    for a in ausgaben:
        ziel = a.artikel or (
            a.topf.name if a.topf and a.topf.art == "artikel" else None
        )
        if ziel is not None and ziel in gesperrt:
            firma += a.betrag
            gesperrt_warnung.add(ziel)
        elif ziel is not None:
            direkt[ziel] += a.betrag
            klicks[ziel] += a.klicks
        elif a.topf is not None:
            toepfe[a.topf] += a.betrag
        else:
            firma += a.betrag

    geschluesselt: dict[str, Decimal] = defaultdict(lambda: NULL)
    genutzt: dict[str, set[str]] = defaultdict(set)
    warnungen: list[str] = []
    for topf in sorted(toepfe, key=lambda t: (t.art, t.name)):
        betrag = toepfe[topf]
        art = schluessel.get(topf, Schluessel.NETTOUMSATZ)
        gewichte: dict[str, Decimal] = {}
        if topf.art == "kanal":
            for (kanal, artikel), (u, s, d) in je_kanal.items():
                if kanal == topf.name and artikel not in gesperrt:
                    gewichte[artikel] = _gewicht(art, u, s, d, klicks[artikel])
        else:
            for artikel, g in gruppe.items():
                if g == topf.name and artikel not in gesperrt:
                    gewichte[artikel] = _gewicht(
                        art,
                        umsatz[artikel],
                        stueck[artikel],
                        db1[artikel],
                        klicks[artikel],
                    )
        gewichte = {k: w for k, w in gewichte.items() if w > 0}
        if art is Schluessel.DB1:
            warnungen.append(
                f"Verteilschlüssel DB1 für {topf.art} {topf.name}: verschleiert Verluste"
            )
        if not gewichte:
            firma += betrag
            warnungen.append(
                f"Kostentopf {topf.art} {topf.name}: keine Produkte mit Gewicht nach "
                f"{art.value}, {betrag} auf die Firmenebene gebucht"
            )
            continue
        verteilt = (verteiler or _standard_verteiler())(betrag, gewichte)
        for artikel, anteil in verteilt.items():
            geschluesselt[artikel] += anteil
            genutzt[artikel].add(art.value)

    warnungen.extend(
        f"Artikel {artikel} bekommt keine Ads (Versand): direkt gebuchte Ads auf die Firmenebene"
        for artikel in sorted(gesperrt_warnung)
    )
    alle = set(umsatz) | set(direkt) | set(geschluesselt)
    ergebnis = {
        artikel: ArtikelAds(
            artikel,
            umsatz[artikel],
            db1[artikel],
            direkt[artikel],
            geschluesselt[artikel],
            tuple(sorted(genutzt[artikel])),
        )
        for artikel in sorted(alle)
    }
    return AdsVerteilung(ergebnis, firma, tuple(warnungen))


@dataclass(frozen=True)
class Db2Abstimmung:
    ok: bool
    differenz: Decimal
    meldung: str


def pruefe_db2(verteilung: AdsVerteilung, ausgaben: Sequence[Ausgabe]) -> Db2Abstimmung:
    """Abstimmtest: Σ DB2 aller Produkte + Firmenebene = Σ DB1 − Σ Ausgaben (nichts verloren)."""
    erwartet = sum((a.db1 for a in verteilung.artikel.values()), NULL) - sum(
        (a.betrag for a in ausgaben), NULL
    )
    differenz = verteilung.db2_gesamt - erwartet
    if differenz == 0:
        return Db2Abstimmung(
            True, differenz, "DB2 stimmt: Produkte plus Firmenebene gleich gesamt."
        )
    return Db2Abstimmung(
        False,
        differenz,
        f"DB2 stimmt nicht: Differenz {differenz} (Ads gingen verloren oder wurden doppelt gezählt).",
    )
