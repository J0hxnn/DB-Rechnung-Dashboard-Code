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

from collections.abc import Iterable
from dataclasses import dataclass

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
