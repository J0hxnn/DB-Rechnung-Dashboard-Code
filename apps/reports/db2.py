"""DB1/DB2 je Produkt: Brücke Datenbank -> Rechenkern (T-118).

`db2_je_produkt` liefert je Artikel Nettoumsatz, DB1 und die Ads-Beträge. Alles Weitere (DB2, Margen,
TACoS, POAS, ROAS) rechnet calc/produktkennzahlen.py. Die Funktion ist die Nahtstelle zu T-117 (W3):
Bis der Rechenkern für Ads steht, liefert sie DB1 wie die Artikel-Rangliste und Ads = 0 mit
`ads_verfuegbar=False`. Felder werden von T-117 nur additiv ergänzt; `schluessel` ist heute ein Text
und kann später eine Liste werden (eine Zeile in `schluessel_text`).
"""

from dataclasses import dataclass
from decimal import Decimal

from apps.imports.models import Kanal, Periode
from apps.imports.stufen import pruefe_periode
from calc import produktkennzahlen as pk
from calc.formeln import Ergebnis, db
from calc.rundung import runde

from .auswertung import NULL, _netto, _zeilen, ist_variabel


@dataclass(frozen=True)
class Db2Zeile:
    artikel_id: int | None  # None = Firmenebene (Ads ohne Produkt)
    artikelnummer: str
    bezeichnung: str
    nettoumsatz: Decimal
    db1: Decimal
    ads_direkt: Decimal = NULL
    ads_geschluesselt: Decimal = NULL
    schluessel: str = (
        ""  # "" wenn nur direkt zugeordnet; T-113 kann das zur Liste machen
    )
    conversion_wert: Decimal | None = (
        None  # für ROAS, None ohne Conversion-Werte im Import
    )

    @property
    def name(self) -> str:
        return (
            f"{self.artikelnummer} · {self.bezeichnung}"
            if self.artikelnummer
            else self.bezeichnung
        )

    @property
    def ads(self) -> Decimal:
        return pk.ads(self.ads_direkt, self.ads_geschluesselt)

    @property
    def db2(self) -> Decimal:
        return pk.db2(self.db1, self.ads_direkt, self.ads_geschluesselt)

    @property
    def db1_marge(self) -> Ergebnis:
        return pk.marge(self.db1, self.nettoumsatz)

    @property
    def db2_marge(self) -> Ergebnis:
        return pk.marge(self.db2, self.nettoumsatz)

    @property
    def tacos(self) -> Ergebnis:
        return pk.tacos(self.ads, self.nettoumsatz)

    @property
    def poas(self) -> Ergebnis:
        return pk.poas(self.db1, self.ads)

    @property
    def break_even_roas(self) -> Ergebnis:
        return pk.break_even_roas(self.db1_marge)

    @property
    def roas(self) -> Ergebnis:
        return pk.roas(self.conversion_wert, self.ads)

    @property
    def schluessel_text(self) -> str:
        return self.schluessel or "direkt"

    @property
    def negativ(self) -> bool:
        return self.db2 < 0


@dataclass(frozen=True)
class Db2Ergebnis:
    zeilen: list[Db2Zeile]
    firmenebene: Db2Zeile
    ads_verfuegbar: bool

    def summe(self) -> Db2Zeile:
        """Gesamtzeile: Produkte plus Firmenebene, Margen aus den Summen."""
        alle = [*self.zeilen, self.firmenebene]
        return Db2Zeile(
            None,
            "",
            "Summe",
            sum((z.nettoumsatz for z in alle), NULL),
            sum((z.db1 for z in alle), NULL),
            sum((z.ads_direkt for z in alle), NULL),
            sum((z.ads_geschluesselt for z in alle), NULL),
        )


def db2_je_produkt(periode: Periode, kanal: Kanal | None = None) -> Db2Ergebnis:
    """Übergangsrechnung bis T-117: DB1 je Artikel (Erlöse − variable Kosten), Ads = 0."""
    pruefe_periode(periode)
    erloese: dict[int, Decimal] = {}
    kosten: dict[int, Decimal] = {}
    artikel: dict[int, tuple[str, str]] = {}
    zeilen = _zeilen(periode)
    if kanal is not None:
        zeilen = zeilen.filter(kanal=kanal)
    for z in zeilen:
        if z.artikel is None:
            continue
        a = z.artikel
        artikel[a.pk] = (a.artikelnummer, a.bezeichnung)
        erloese.setdefault(a.pk, NULL)
        kosten.setdefault(a.pk, NULL)
        if z.kostenart is None:
            erloese[a.pk] += _netto(z)
        elif ist_variabel(z.kostenart):
            kosten[a.pk] += _netto(z)
    ergebnis = [
        Db2Zeile(
            pk_,
            artikel[pk_][0],
            artikel[pk_][1],
            runde(erloese[pk_]),
            runde(db(erloese[pk_], kosten[pk_])),
        )
        for pk_ in erloese
    ]
    firma = Db2Zeile(None, "", "Firmenebene (nicht zugeordnet)", NULL, NULL)
    return Db2Ergebnis(sorted(ergebnis, key=lambda z: z.artikelnummer), firma, False)


def top_und_flop(
    ergebnis: Db2Ergebnis, anzahl: int = 5
) -> tuple[list[Db2Zeile], list[Db2Zeile]]:
    """Beste und schlechteste Produkte nach DB2; ein Produkt steht nie in beiden Listen."""
    absteigend = sorted(ergebnis.zeilen, key=lambda z: (-z.db2, z.artikelnummer))
    top = absteigend[:anzahl]
    namen = {z.artikel_id for z in top}
    flop = [z for z in reversed(absteigend) if z.artikel_id not in namen][:anzahl]
    return top, flop


def ads_aber_negativ(ergebnis: Db2Ergebnis) -> list[Db2Zeile]:
    """Produkte, die Werbung bekommen haben und danach im Minus liegen, größter Verlust zuerst."""
    return sorted(
        (z for z in ergebnis.zeilen if z.ads > 0 and z.db2 < 0),
        key=lambda z: (z.db2, z.artikelnummer),
    )
