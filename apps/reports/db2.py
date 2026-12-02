"""DB1/DB2 je Produkt: Brücke Datenbank -> Rechenkern (T-117, T-118).

`db2_je_produkt` liefert je Artikel Nettoumsatz, DB1 und die Ads-Beträge. Die Ads rechnet
calc/ads_verteilung.py (direkt je Produkt, geschlüsselt nach Verteilschlüssel je Kostentopf,
Rest auf die Firmenebene); alles Weitere (DB2, Margen, TACoS, POAS, ROAS) rechnet
calc/produktkennzahlen.py. Ohne Ads-Kosten in der Periode ist `ads_verfuegbar` False und alle Ads
sind 0. Mit Kanalfilter erscheinen nur Ads aus Kostentöpfen dieses Kanals, direkte und
Gruppen-Ads sind nicht kanalbezogen und stehen nur in der Gesamtsicht. Felder werden nur additiv
ergänzt; `schluessel` ist ein Text (die genutzten Schlüssel, getrennt durch Komma).
"""

from dataclasses import dataclass
from decimal import Decimal

from apps.ads.rechnung import AdsDaten, ausgaben_der_periode
from apps.ads.schluessel import schluessel_je_topf
from apps.imports.models import Artikel, Kanal, Periode
from apps.imports.stufen import pruefe_periode
from calc import produktkennzahlen as pk
from calc.ads_verteilung import (
    Ausgabe,
    Db2Abstimmung,
    Schluessel,
    Verkauf,
    pruefe_db2,
    verteile_ads,
)
from calc.formeln import Ergebnis, db
from calc.rundung import runde

from .auswertung import NULL, _netto, _zeilen, ist_variabel

VERSAND_ARTIKELNUMMER = "1000"  # Artikel 1000 ist Versand, kein Produkt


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
    # Von der Plattform gemeldet (Otto „Umsatz“/„ROAS“, AY „Ad GMV“/„ROAS (€)“): nur Information
    # neben den eigenen Kennzahlen, fließt in keine Rechnung ein (T-119).
    plattform_umsatz: Decimal | None = None
    plattform_roas: Decimal | None = None

    @property
    def ist_versand(self) -> bool:
        """Artikel 1000 ist Versand und kein Produkt: ausgewiesen, aber nicht in Top/Flop."""
        return self.artikelnummer == VERSAND_ARTIKELNUMMER

    @property
    def name(self) -> str:
        if self.ist_versand:
            return f"Versand (Artikel {self.artikelnummer})"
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
    def verschleiert(self) -> bool:
        """Mindestens ein Kostentopf nutzt DB1 als Verteilschlüssel: verschleiert Verluste (T-113)."""
        return "DB1" in [t.strip() for t in self.schluessel.split(",")]

    @property
    def negativ(self) -> bool:
        return self.db2 < 0


@dataclass(frozen=True)
class Db2Ergebnis:
    zeilen: list[Db2Zeile]
    firmenebene: Db2Zeile
    ads_verfuegbar: bool
    warnungen: tuple[str, ...] = ()  # z. B. Schlüssel DB1 „verschleiert Verluste“
    abstimmung: Db2Abstimmung | None = None  # Σ DB2 + Firmenebene = gesamt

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


def _hinweise_rueckfall(ads: AdsDaten) -> tuple[str, ...]:
    """Hinweise zum Rückfall (T-130): Ads ohne Mapping bleiben im Upload-Kanal, nach Umsatz geschlüsselt."""
    hinweise: list[str] = []
    if ads.ohne_mapping > 0:
        hinweise.append(
            f"Werbekosten ohne Produktzuordnung ({ads.ohne_mapping:.2f} EUR) bleiben im Kanal des "
            "Uploads und sind nach Nettoumsatz geschlüsselt (ohne Mapping)"
        )
    hinweise.extend(ads.hinweise)
    return tuple(hinweise)


def db2_je_produkt(
    periode: Periode,
    kanal: Kanal | None = None,
    vorgabe: Schluessel | None = None,
) -> Db2Ergebnis:
    """DB1 je Artikel (Erlöse − variable Kosten) und Ads je Produkt, DB2 aus calc/.

    Mit `vorgabe` (T-124, Schlüsselvergleich) gilt dieser Verteilschlüssel für alle Kostentöpfe
    statt der konfigurierten; sonst die je Topf gültigen Schlüssel."""
    pruefe_periode(periode)
    erloese: dict[tuple[int, str], Decimal] = {}
    kosten: dict[tuple[int, str], Decimal] = {}
    menge: dict[tuple[int, str], Decimal] = {}
    artikel: dict[int, Artikel] = {}
    zeilen = _zeilen(periode)
    if kanal is not None:
        zeilen = zeilen.filter(kanal=kanal)
    for z in zeilen.select_related("artikel__gruppe"):
        if z.artikel is None:
            continue
        a = z.artikel
        artikel[a.pk] = a
        schluessel = (a.pk, z.kanal.name)
        erloese.setdefault(schluessel, NULL)
        kosten.setdefault(schluessel, NULL)
        menge.setdefault(schluessel, NULL)
        if z.kostenart is None:
            erloese[schluessel] += _netto(z)
            menge[schluessel] += z.menge or NULL
        elif ist_variabel(z.kostenart):
            kosten[schluessel] += _netto(z)

    gruppenname: dict[int, str | None] = {
        k: (a.gruppe.name if a.gruppe is not None else None) for k, a in artikel.items()
    }
    verkaeufe = [
        Verkauf(
            str(pk_),
            kanalname,
            gruppenname[pk_],
            erloese[(pk_, kanalname)],
            menge[(pk_, kanalname)],
            db(erloese[(pk_, kanalname)], kosten[(pk_, kanalname)]),
        )
        for (pk_, kanalname) in erloese
    ]
    ads = ausgaben_der_periode(periode)
    ausgaben: list[Ausgabe] = ads.ausgaben
    if kanal is not None:  # nur Kostentöpfe dieses Kanals sind kanalbezogen
        ausgaben = [
            a
            for a in ausgaben
            if a.topf and a.topf.art == "kanal" and a.topf.name == kanal.name
        ]
    versand = {
        str(a.pk) for a in artikel.values() if a.artikelnummer == VERSAND_ARTIKELNUMMER
    }
    if vorgabe is None:
        schluessel_map = schluessel_je_topf(periode.ende)
    else:
        schluessel_map = {a.topf: vorgabe for a in ausgaben if a.topf is not None}
    verteilung = verteile_ads(verkaeufe, ausgaben, schluessel_map, ohne_ads=versand)

    fehlende = [int(k) for k in verteilung.artikel if int(k) not in artikel]
    for a in Artikel.objects.filter(pk__in=fehlende):
        artikel[a.pk] = a
    ergebnis = [
        Db2Zeile(
            int(k),
            artikel[int(k)].artikelnummer,
            artikel[int(k)].bezeichnung,
            runde(v.nettoumsatz),
            runde(v.db1),
            v.ads_direkt,
            v.ads_geschluesselt,
            ", ".join(v.schluessel),
            ads.conversion.get(k),
            ads.plattform[k].umsatz if k in ads.plattform else None,
            ads.plattform[k].roas if k in ads.plattform else None,
        )
        for k, v in verteilung.artikel.items()
    ]
    firma = Db2Zeile(
        None,
        "",
        "Firmenebene (nicht zugeordnet)",
        NULL,
        NULL,
        verteilung.firmenebene_ads,
        NULL,
    )
    return Db2Ergebnis(
        sorted(ergebnis, key=lambda z: z.artikelnummer),
        firma,
        ads.vorhanden,
        (*verteilung.warnungen, *_hinweise_rueckfall(ads)),
        pruefe_db2(verteilung, ausgaben),
    )


def top_und_flop(
    ergebnis: Db2Ergebnis, anzahl: int = 5
) -> tuple[list[Db2Zeile], list[Db2Zeile]]:
    """Beste und schlechteste Produkte nach DB2; ein Produkt steht nie in beiden Listen, Versand zählt nicht."""
    produkte = [z for z in ergebnis.zeilen if not z.ist_versand]
    absteigend = sorted(produkte, key=lambda z: (-z.db2, z.artikelnummer))
    top = absteigend[:anzahl]
    namen = {z.artikel_id for z in top}
    flop = [z for z in reversed(absteigend) if z.artikel_id not in namen][:anzahl]
    return top, flop


def ads_aber_negativ(ergebnis: Db2Ergebnis) -> list[Db2Zeile]:
    """Produkte, die Werbung bekommen haben und danach im Minus liegen, größter Verlust zuerst."""
    return sorted(
        (z for z in ergebnis.zeilen if z.ads > 0 and z.db2 < 0 and not z.ist_versand),
        key=lambda z: (z.db2, z.artikelnummer),
    )
