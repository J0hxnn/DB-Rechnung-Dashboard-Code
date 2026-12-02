"""Erlös- und Kostenbestandteile einer Bestellung (T-054, Gerüst).

Alle Beträge netto und als Decimal. Die Reihenfolge, wie in der DB-Rechnung:

  Warenerlös
  − Rabatt                      → Erlös nach Rabatt (Erlösminderung vor DB I)
  + vom Kunden gezahlter Versand
  − Erstattungen (Retoure)      → Erlös
  − Wareneinsatz (abzgl. rückgebuchter Ware)
  − tatsächliche Versandkosten
  − Provision, Zahlungsgebühr, Bearbeitungskosten
  = DB auf Bestellstufe

Regeln
- Eine Retoure mindert den Erlös. Versandkosten, Zahlungsgebühr, Provision und
  Bearbeitungskosten der Ursprungsbestellung bleiben bestehen; die Gebühren
  werden deshalb vom Erlös *vor* der Retoure bemessen.
- Vom Kunden gezahlter Versand steht im Erlös, die tatsächlichen
  Versandkosten stehen als Kosten, beide getrennt sichtbar (`versand_saldo`).
- Gebühren: Ist-Wert aus der Abrechnung (T-099) hat Vorrang, sonst gilt die
  hinterlegte Regel (Satz mal Bemessung plus Pauschale).

Hinweis: Die Excel-Kette je Vorgangszeile steht in `calc/vorgang.py` (T-001, T-058); dort
sind die Fragen unten für die Excel entschieden (Provision vom Erlös nach Retoure, Ware geht
komplett in den Wareneinsatz zurück, Hinversand bleibt). Dieses Modul bleibt das allgemeine
Bestellmodell mit Ist-Werten für Gebühren.

Offen ([E], mit der Excel zu entscheiden und zu dokumentieren): Bemessung der
Provision (hier Erlös nach Rabatt inklusive Versand), ob zurückgesandte Ware
in den Wareneinsatz zurückgebucht wird (`wareneinsatz_retour`) und wie die
Excel Retouren bisher behandelt hat.
"""

from dataclasses import dataclass
from decimal import Decimal

from calc.rundung import runde
from calc.rundungsregeln import regel

NULL = Decimal("0.00")


def _betrag(wert: object, name: str) -> Decimal:
    if isinstance(wert, bool) or not isinstance(wert, Decimal):
        raise TypeError(f"{name}: Decimal erwartet, nicht {type(wert).__name__}")
    if wert < 0:
        raise ValueError(f"{name} darf nicht negativ sein: {wert}")
    return wert


@dataclass(frozen=True)
class Gebuehr:
    """Provision oder Zahlungsgebühr: Ist-Wert (Vorrang) oder Regel (Satz, Pauschale)."""

    satz: Decimal = Decimal(0)
    pauschale: Decimal = Decimal(0)
    ist: Decimal | None = None

    def __post_init__(self) -> None:
        _betrag(self.satz, "satz")
        _betrag(self.pauschale, "pauschale")
        if self.ist is not None:
            _betrag(self.ist, "ist")


def gebuehr_betrag(
    gebuehr: Gebuehr, bemessung: Decimal, groesse: str = "gebuehr_provision"
) -> Decimal:
    """Gebühr einer Bestellung: Ist-Wert, sonst Satz mal Bemessung plus Pauschale."""
    stellen = regel(groesse).stellen
    if gebuehr.ist is not None:
        return runde(gebuehr.ist, stellen)
    return runde(gebuehr.satz * bemessung + gebuehr.pauschale, stellen)


@dataclass(frozen=True)
class Bestellung:
    warenerloes: Decimal
    wareneinsatz: Decimal
    versand_erloes: Decimal = NULL
    versandkosten: Decimal = NULL
    rabatt: Decimal = NULL
    erstattung_ware: Decimal = NULL
    erstattung_versand: Decimal = NULL
    wareneinsatz_retour: Decimal = NULL
    bearbeitungskosten: Decimal = NULL
    provision: Gebuehr = Gebuehr()
    zahlungsgebuehr: Gebuehr = Gebuehr()

    def __post_init__(self) -> None:
        for name in (
            "warenerloes",
            "wareneinsatz",
            "versand_erloes",
            "versandkosten",
            "rabatt",
            "erstattung_ware",
            "erstattung_versand",
            "wareneinsatz_retour",
            "bearbeitungskosten",
        ):
            _betrag(getattr(self, name), name)
        if self.rabatt > self.warenerloes:
            raise ValueError("Rabatt übersteigt den Warenerlös")
        if self.erstattung_ware > self.warenerloes - self.rabatt:
            raise ValueError("Warenerstattung übersteigt den Warenerlös nach Rabatt")
        if self.erstattung_versand > self.versand_erloes:
            raise ValueError("Versanderstattung übersteigt den gezahlten Versand")
        if self.wareneinsatz_retour > self.wareneinsatz:
            raise ValueError("Rückbuchung übersteigt den Wareneinsatz")


@dataclass(frozen=True)
class Ergebnis:
    warenerloes: Decimal
    rabatt: Decimal
    erloes_nach_rabatt: Decimal
    versand_erloes: Decimal
    retoure: Decimal
    erloes: Decimal
    wareneinsatz: Decimal
    versandkosten: Decimal
    provision: Decimal
    zahlungsgebuehr: Decimal
    bearbeitungskosten: Decimal
    db: Decimal

    @property
    def versand_saldo(self) -> Decimal:
        """Vom Kunden gezahlter Versand minus tatsächliche Versandkosten."""
        return self.versand_erloes - self.versandkosten


def berechne(b: Bestellung) -> Ergebnis:
    erloes_nach_rabatt = b.warenerloes - b.rabatt
    erloes_vor_retoure = erloes_nach_rabatt + b.versand_erloes
    retoure = b.erstattung_ware + b.erstattung_versand
    erloes = erloes_vor_retoure - retoure
    provision = gebuehr_betrag(b.provision, erloes_vor_retoure, "gebuehr_provision")
    zahlung = gebuehr_betrag(b.zahlungsgebuehr, erloes_vor_retoure, "gebuehr_zahlung")
    wareneinsatz = b.wareneinsatz - b.wareneinsatz_retour
    db = (
        erloes
        - wareneinsatz
        - b.versandkosten
        - provision
        - zahlung
        - b.bearbeitungskosten
    )
    return Ergebnis(
        warenerloes=b.warenerloes,
        rabatt=b.rabatt,
        erloes_nach_rabatt=erloes_nach_rabatt,
        versand_erloes=b.versand_erloes,
        retoure=retoure,
        erloes=erloes,
        wareneinsatz=wareneinsatz,
        versandkosten=b.versandkosten,
        provision=provision,
        zahlungsgebuehr=zahlung,
        bearbeitungskosten=b.bearbeitungskosten,
        db=db,
    )
