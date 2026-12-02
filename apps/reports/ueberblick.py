"""Überblick Kanal × Land wie das Excel-Blatt „Überblick“ (T-070).

Fünf Blöcke untereinander, je Kanal eine Zeile, je Land eine Spalte, rechts die Zeilensumme, unten
die Summenzeile (Aufbau und Formeln wie in der Excel):
  1. Summe DB            = Σ DB der Zeilen von Kanal und Land (DB = Erlöse − variable Kosten)
  2. Anzahl Belege       = Anzahl verschiedener Belege (Erlöszeilen)
  3. DB je Beleg         = Summe DB / Anzahl Belege            (Excel: Block „Bestellung“)
  4. Anzahl Artikelzeilen = Erlöszeilen mit Artikel, ohne Artikel 1000 (Versand)
  5. DB je Artikelzeile  = Summe DB / Anzahl Artikelzeilen      (Excel: Block „Artikel“)
Summen und Zeilensummen der Verhältnisse sind Summe DB durch Summe der Anzahl, nicht Summen von
Verhältnissen. Das Land eines Belegs kommt aus den SLS-Rechnungen (Vorgangs-Belegnummer = SLS-
Auftragsnummer, erster Treffer, apps/sls/verknuepfung.py); ohne Treffer gilt „unbekannt“. Die
Länder stehen nach Anzahl Belege absteigend (wie in der Excel die größten links). Alles Decimal;
gerundet wird beim Ausweis (calc.rundung.runde).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from apps.imports.models import Periode
from apps.imports.stufen import pruefe_periode
from apps.sls.verknuepfung import sls_je_beleg
from calc import formeln
from calc.formeln import NV
from calc.rundung import runde

from .auswertung import BELEG_FELD, NULL, VERSAND_ARTIKELNUMMER, _netto, ist_variabel
from .tabelle import _zeilen

UNBEKANNT = "unbekannt"
# Reihenfolge der Kanäle in den Blöcken (Namen wie in den Stammdaten); nicht genannte folgen
# alphabetisch. Die Excel nutzt AY, Shopify, AVO, LIM, OTT, GAL, BOL.
KANAL_REIHENFOLGE: tuple[str, ...] = ()
# (Schlüssel, Titel, Art): Art „geld“ oder „anzahl“
BLOECKE: tuple[tuple[str, str, str], ...] = (
    ("db", "Summe DB", "geld"),
    ("belege", "Anzahl Belege", "anzahl"),
    ("db_je_beleg", "DB je Beleg", "geld"),
    ("artikelzeilen", "Anzahl Artikelzeilen (ohne Artikel 1000)", "anzahl"),
    ("db_je_artikelzeile", "DB je Artikelzeile", "geld"),
)

Wert = (
    Decimal | None
)  # None = nicht verfügbar (Anzahl 0), Anzeige leer wie IFERROR in der Excel


@dataclass(frozen=True)
class BlockZeile:
    kanal: str
    werte: list[Wert]  # je Land
    summe: Wert  # rechts


@dataclass(frozen=True)
class Block:
    schluessel: str
    titel: str
    art: str
    zeilen: list[BlockZeile]
    summenzeile: BlockZeile  # Kanal-Spalte „Summe“


@dataclass(frozen=True)
class Ueberblick:
    laender: list[str]
    bloecke: list[Block]
    perioden: list[Periode]

    def block(self, schluessel: str) -> Block:
        return next(b for b in self.bloecke if b.schluessel == schluessel)


def _verhaeltnis(db: Decimal, anzahl: Decimal) -> Wert:
    ergebnis = formeln.durchschnitt(db, anzahl)
    return None if ergebnis is NV else runde(ergebnis)  # type: ignore[arg-type]


def baue_ueberblick(
    perioden: Sequence[Periode], kanal_id: int | None = None, artikel: str = ""
) -> Ueberblick:
    """Wirft StufenFehler, wenn eine Kostenart keine Stufe hat (wie alle Auswertungen)."""
    for periode in perioden:
        pruefe_periode(periode)
    zeilen = list(_zeilen(perioden, kanal_id, artikel))
    alle_belege = {getattr(z, BELEG_FELD) for z in zeilen} - {""}
    land_je_beleg = {b: info.land for b, info in sls_je_beleg(alle_belege).items()}

    db: dict[tuple[str, str], Decimal] = {}
    belege: dict[tuple[str, str], set[str]] = {}
    artikelzeilen: dict[tuple[str, str], int] = {}
    for z in zeilen:
        beleg = getattr(z, BELEG_FELD)
        land = land_je_beleg.get(beleg, UNBEKANNT) if beleg else UNBEKANNT
        zelle = (z.kanal.name, land)
        db.setdefault(zelle, NULL)
        belege.setdefault(zelle, set())
        artikelzeilen.setdefault(zelle, 0)
        if z.kostenart is None:
            db[zelle] += _netto(z)
            if beleg:
                belege[zelle].add(beleg)
            if (
                z.artikel is not None
                and z.artikel.artikelnummer != VERSAND_ARTIKELNUMMER
            ):
                artikelzeilen[zelle] += 1
        elif ist_variabel(z.kostenart):
            db[zelle] -= _netto(z)

    kanaele_vorhanden = {k for k, _ in db}
    kanaele = [k for k in KANAL_REIHENFOLGE if k in kanaele_vorhanden] + sorted(
        kanaele_vorhanden - set(KANAL_REIHENFOLGE)
    )
    land_belege: dict[str, int] = {}
    for (_, land), menge in belege.items():
        land_belege[land] = land_belege.get(land, 0) + len(menge)
    laender = sorted(
        {land for _, land in db}, key=lambda land: (-land_belege.get(land, 0), land)
    )

    def summe_je(wert: dict, kanal: str | None, land: str | None) -> Decimal:
        return sum(
            (
                Decimal(len(v) if isinstance(v, set) else v)
                for (k, la), v in wert.items()
                if (kanal is None or k == kanal) and (land is None or la == land)
            ),
            NULL,
        )

    bloecke: list[Block] = []
    for schluessel, titel, art in BLOECKE:

        def zelle_wert(
            kanal: str | None, land: str | None, schluessel: str = schluessel
        ) -> Wert:
            d = summe_je(db, kanal, land)
            b = summe_je(belege, kanal, land)
            a = summe_je(artikelzeilen, kanal, land)
            if schluessel == "db":
                return runde(d)
            if schluessel == "belege":
                return b
            if schluessel == "artikelzeilen":
                return a
            return _verhaeltnis(d, b if schluessel == "db_je_beleg" else a)

        zeilen_block = [
            BlockZeile(k, [zelle_wert(k, la) for la in laender], zelle_wert(k, None))
            for k in kanaele
        ]
        summenzeile = BlockZeile(
            "Summe", [zelle_wert(None, la) for la in laender], zelle_wert(None, None)
        )
        bloecke.append(Block(schluessel, titel, art, zeilen_block, summenzeile))
    return Ueberblick(laender, bloecke, list(perioden))
