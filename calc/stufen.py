"""Jede Kostenart genau einer DB-Stufe zuordnen (T-048).

Prüffrage für die Zuordnung: „Fällt die Kostenart weg, wenn das
Bezugsobjekt wegfällt?“ Fällt sie mit dem Artikel weg, gehört sie in eine
Stufe auf Artikelebene; fällt sie erst mit der Bestellung, dem Kanal, dem
Bereich oder der Firma weg, in die entsprechend höhere Stufe. Die Antwort
steht als Begründung an der Kostenart.

Eine Periode ist nur berechenbar, wenn jede verwendete Kostenart genau eine
Stufe und eine Begründung hat. Sonst wirft `pruefe_zuordnungen` einen
`StufenFehler` mit einer Meldung, die alle betroffenen Kostenarten nennt.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

PRUEFFRAGE = "Fällt die Kostenart weg, wenn das Bezugsobjekt wegfällt?"


@dataclass(frozen=True)
class Zuordnung:
    kostenart: str
    stufe: str | None
    begruendung: str = ""


class StufenFehler(ValueError):
    """Die Stufenzuordnung ist unvollständig; die Berechnung ist blockiert."""

    def __init__(
        self,
        ohne_stufe: list[str],
        ohne_begruendung: list[str],
        mehrfach: list[str],
        kontext: str = "",
    ):
        self.ohne_stufe = ohne_stufe
        self.ohne_begruendung = ohne_begruendung
        self.mehrfach = mehrfach
        teile = []
        if ohne_stufe:
            teile.append("Kostenart(en) ohne DB-Stufe: " + ", ".join(ohne_stufe))
        if mehrfach:
            teile.append(
                "Kostenart(en) mit mehr als einer Stufe: " + ", ".join(mehrfach)
            )
        if ohne_begruendung:
            teile.append(
                f"Kostenart(en) ohne Begründung ({PRUEFFRAGE}): "
                + ", ".join(ohne_begruendung)
            )
        wo = f" der Periode {kontext}" if kontext else ""
        super().__init__(f"Berechnung{wo} blockiert. " + "; ".join(teile) + ".")


def pruefe_zuordnungen(zuordnungen: Iterable[Zuordnung], kontext: str = "") -> None:
    """Wirft StufenFehler, wenn eine Kostenart keine oder mehrere Stufen oder keine Begründung hat."""
    stufen: dict[str, set[str]] = {}
    ohne_stufe: set[str] = set()
    ohne_begruendung: set[str] = set()
    for z in zuordnungen:
        stufe = (z.stufe or "").strip()
        if not stufe:
            ohne_stufe.add(z.kostenart)
            continue
        stufen.setdefault(z.kostenart, set()).add(stufe)
        if not z.begruendung.strip():
            ohne_begruendung.add(z.kostenart)
    mehrfach = {k for k, s in stufen.items() if len(s) > 1}
    if ohne_stufe or ohne_begruendung or mehrfach:
        raise StufenFehler(
            sorted(ohne_stufe), sorted(ohne_begruendung), sorted(mehrfach), kontext
        )


@dataclass(frozen=True)
class StufenErgebnis:
    """Eine Stufe der Kaskade: ihre Kosten und der DB nach Abzug dieser Stufe."""

    stufe: str
    kosten: Decimal
    db: Decimal


def kostenarten_je_stufe(
    zuordnungen: Iterable[Zuordnung], reihenfolge: Sequence[str]
) -> dict[str, list[str]]:
    """Welche Kostenarten zieht jede Stufe ab? Stufen in der konfigurierten Reihenfolge."""
    ergebnis: dict[str, list[str]] = {stufe: [] for stufe in reihenfolge}
    unbekannt: set[str] = set()
    ohne_stufe: set[str] = set()
    for z in zuordnungen:
        stufe = (z.stufe or "").strip()
        if not stufe:
            ohne_stufe.add(z.kostenart)
        elif stufe not in ergebnis:
            unbekannt.add(z.kostenart)
        else:
            ergebnis[stufe].append(z.kostenart)
    if ohne_stufe or unbekannt:
        raise StufenFehler(sorted(ohne_stufe | unbekannt), [], [])
    return {stufe: sorted(set(namen)) for stufe, namen in ergebnis.items()}


def db_je_stufe(
    erloese: Decimal,
    kosten: Mapping[str, Decimal],
    zuordnung: Mapping[str, str],
    reihenfolge: Sequence[str],
) -> list[StufenErgebnis]:
    """Mehrstufige DB-Rechnung: je Stufe die Kosten ihrer Kostenarten abziehen.

    `kosten` je Kostenart, `zuordnung` Kostenart -> Stufenname, `reihenfolge`
    die konfigurierten Stufen. Eine Kostenart ohne oder mit unbekannter Stufe
    blockiert die Rechnung (StufenFehler).
    """
    stufensumme = {stufe: Decimal(0) for stufe in reihenfolge}
    fehlend = sorted(
        art
        for art in kosten
        if zuordnung.get(art) is None or zuordnung[art] not in stufensumme
    )
    if fehlend:
        raise StufenFehler(fehlend, [], [])
    for art, betrag in kosten.items():
        stufensumme[zuordnung[art]] += betrag
    ergebnis = []
    stand = erloese
    for stufe in reihenfolge:
        stand = stand - stufensumme[stufe]
        ergebnis.append(StufenErgebnis(stufe, stufensumme[stufe], stand))
    return ergebnis
