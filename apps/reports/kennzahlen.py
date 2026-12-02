"""KPI-Startseite: Kennzahlenliste als Konfiguration (T-073).

Welche Kennzahlen gezeigt werden, entscheidet die Excel [E]. Die Liste KENNZAHLEN ist die einzige
Stelle, die dafür angefasst werden muss: Eintrag ergänzen, streichen oder umsortieren. Gerechnet wird
nur über calc.formeln.
"""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from apps.imports.models import Periode
from calc import formeln
from calc.formeln import NV, Ergebnis
from calc.rundung import runde

from .auswertung import Summen, summen
from .models import PlanWert

GELD = "geld"
PROZENT = "prozent"
ANZAHL = "anzahl"


@dataclass(frozen=True)
class Kennzahl:
    schluessel: str
    name: str
    art: str  # GELD, PROZENT oder ANZAHL
    berechne: Callable[[Summen], Ergebnis]
    hervorgehoben: bool = False  # genau eine pro Fläche


def _db(s: Summen) -> Decimal:
    return formeln.db(s.erloese, s.variable_kosten)


def _quote(s: Summen) -> Ergebnis:
    return formeln.db_quote(_db(s), s.erloese)


def _break_even(s: Summen) -> Ergebnis:
    return formeln.breakeven_umsatz(s.fixkosten, _quote(s))


# Endgültige Liste nach der Excel (docs/rechenlogik.md, Abschnitt 7 „Überblick“, höchstens 8): die
# Auswertung der Excel zeigt je Monat DB, Anzahl Belege, DB je Beleg, Anzahl Artikelzeilen (ohne
# Artikel 1000) und DB je Artikelzeile; dazu Nettoumsatz, DB-Quote und Betriebsergebnis. Zum Ändern
# genügt es, diese Liste (oder ZUSATZ_KENNZAHLEN) anzufassen.
KENNZAHLEN: tuple[Kennzahl, ...] = (
    Kennzahl("umsatz", "Nettoumsatz", GELD, lambda s: s.erloese),
    Kennzahl("db", "Deckungsbeitrag", GELD, _db, hervorgehoben=True),
    Kennzahl("db_quote", "DB-Quote", PROZENT, _quote),
    Kennzahl("belege", "Belege", ANZAHL, lambda s: Decimal(s.belege)),
    Kennzahl(
        "db_je_beleg",
        "DB je Beleg",
        GELD,
        lambda s: formeln.durchschnitt(_db(s), Decimal(s.belege)),
    ),
    Kennzahl(
        "artikelzeilen", "Artikelzeilen", ANZAHL, lambda s: Decimal(s.artikelzeilen)
    ),
    Kennzahl(
        "db_je_artikelzeile",
        "DB je Artikelzeile",
        GELD,
        lambda s: formeln.durchschnitt(_db(s), Decimal(s.artikelzeilen)),
    ),
    Kennzahl(
        "betriebsergebnis",
        "Betriebsergebnis",
        GELD,
        lambda s: formeln.betriebsergebnis(_db(s), s.fixkosten),
    ),
)

# Nicht in der Excel, aber berechenbar: bei Bedarf in KENNZAHLEN aufnehmen (Plan-Upload kennt nur
# Kennzahlen aus KENNZAHLEN). Retourenquote fehlt, bis die Retourendaten als Quelle feststehen [E].
ZUSATZ_KENNZAHLEN: tuple[Kennzahl, ...] = (
    Kennzahl("break_even", "Break-even-Umsatz", GELD, _break_even),
    Kennzahl(
        "sicherheitsspanne",
        "Sicherheitsspanne",
        PROZENT,
        lambda s: formeln.sicherheitsspanne(s.erloese, _break_even(s)),
    ),
)


@dataclass(frozen=True)
class Wert:
    """Ein Wert, nur zur Anzeige gerundet; NV bleibt NV."""

    wert: Ergebnis
    art: str

    @property
    def verfuegbar(self) -> bool:
        return self.wert is not NV


@dataclass(frozen=True)
class Abweichung:
    absolut: Ergebnis
    relativ: Ergebnis  # NV bei Bezugswert 0 (nur absolut anzeigen)


def vergleich(aktuell: Ergebnis, bezug: Ergebnis) -> Abweichung:
    if not isinstance(aktuell, Decimal) or not isinstance(bezug, Decimal):
        return Abweichung(NV, NV)
    absolut = aktuell - bezug
    return Abweichung(absolut, NV if bezug == 0 else absolut / abs(bezug))


@dataclass(frozen=True)
class KennzahlAnzeige:
    kennzahl: Kennzahl
    aktuell: Ergebnis
    vormonat: Ergebnis | None  # None: keine Daten für die Periode
    vorjahr: Ergebnis | None
    gegen_vormonat: Abweichung | None
    gegen_vorjahr: Abweichung | None
    plan: Ergebnis | None = None  # None: kein Plan hinterlegt
    gegen_plan: Abweichung | None = None  # Ist − Plan, relativ nur bei Plan ≠ 0


def vorperiode(periode: Periode, monate: int) -> Periode | None:
    index = periode.jahr * 12 + periode.monat - 1 - monate
    return Periode.objects.filter(jahr=index // 12, monat=index % 12 + 1).first()


def werte_der_periode(periode: Periode | None) -> dict[str, Ergebnis] | None:
    if periode is None:
        return None
    s = summen(periode)
    return {k.schluessel: k.berechne(s) for k in KENNZAHLEN}


def kennzahlen_der_periode(periode: Periode) -> list[KennzahlAnzeige]:
    jetzt = werte_der_periode(periode)
    vm = werte_der_periode(vorperiode(periode, 1))
    vj = werte_der_periode(vorperiode(periode, 12))
    assert jetzt is not None
    plaene = {p.kennzahl: p.betrag for p in PlanWert.objects.filter(periode=periode)}
    out = []
    for k in KENNZAHLEN:
        a = jetzt[k.schluessel]
        out.append(
            KennzahlAnzeige(
                k,
                a,
                vm[k.schluessel] if vm else None,
                vj[k.schluessel] if vj else None,
                vergleich(a, vm[k.schluessel]) if vm else None,
                vergleich(a, vj[k.schluessel]) if vj else None,
                plaene.get(k.schluessel),
                vergleich(a, plaene[k.schluessel]) if k.schluessel in plaene else None,
            )
        )
    return out


def anzeige_prozent(wert: Decimal) -> Decimal:
    """Anteil → Prozent mit zwei Nachkommastellen (nur für die Anzeige)."""
    return runde(wert * 100, 2)
