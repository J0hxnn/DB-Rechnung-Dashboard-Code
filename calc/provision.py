"""Provisionsabrechnung (Avocado Store, Stripe) lesen und prüfen (T-099), rein, nur Decimal.

Die Abrechnung ist ein Blatt mit Titel (Zeitraum), drei Abschnitten, je Abschnitt Kopfzeile,
Bestellzeilen und „Zwischensumme:“, dann „Gesamt:“, „Abgezogene Provision auf …“ und
„Rechnungsbetrag:“. Abschnitte bestimmt die Überschrift, nicht der Status einer Zeile:

- „Versendete Artikel“: berechnete Provision (positiv),
- „Rückabgewickelte Artikel“: Erstattung für Retouren und Stornos (negativ, also negative Kosten),
- „Nicht verfügbare Artikel (Händlerstorno)“: wird übernommen, wie die Abrechnung es ausweist
  (positive Provision; ob das gewollt ist, klärt Johann, die Prüfung weist darauf hin).

Beträge der Datei sind Brutto: `Provision € (inkl. USt)` = Warenwert × Provision % × (1 + USt %),
je Zeile auf den Cent. Als Kosten zählt nur die Nettogebühr (die USt auf die Gebühr ist Vorsteuer):
Je Zeile wird ungerundet Brutto / (1 + USt) gerechnet, erst die Summe wird auf den Cent gerundet
(Leitlinie „ungerundet rechnen, erst die Summe runden“). Die Spalte „Kunde“ (Personennamen) wird
nicht gelesen und nicht gespeichert.
"""

import datetime as dt
import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from calc.rundung import runde

NULL = Decimal(0)

ABSCHNITTE = {
    "versendete artikel": "versendet",
    "rückabgewickelte artikel": "rueckabgewickelt",
    "nicht verfügbare artikel (händlerstorno)": "nicht_verfuegbar",
}
TITEL = {
    "versendet": "Versendete Artikel",
    "rueckabgewickelt": "Rückabgewickelte Artikel",
    "nicht_verfuegbar": "Nicht verfügbare Artikel (Händlerstorno)",
}
PFLICHT_ANZEIGE = (
    "Gebucht",
    "Provisionsabrechnung",
    "Bestellnummer",
    "Transaktionstyp",
    "Status",
    "Warenwert",
    "Provision %",
    "USt %",
    "Provision € (inkl. USt)",
)
PFLICHT = tuple(n.casefold() for n in PFLICHT_ANZEIGE)
OPTIONAL = (
    "abrechnungsdatum",
    "auszahlungsbeleg",
    "auszahlungsdatum",
    "lieferland",
    "beschreibung",
    "gtin",
)  # "kunde" wird bewusst nie gelesen
MONATE = {
    "januar": 1,
    "februar": 2,
    "märz": 3,
    "maerz": 3,
    "april": 4,
    "mai": 5,
    "juni": 6,
    "juli": 7,
    "august": 8,
    "september": 9,
    "oktober": 10,
    "november": 11,
    "dezember": 12,
}
_ZEITRAUM = re.compile(
    r"vom\s+(\d{1,2})\.\s*(?:([A-Za-zäöüÄÖÜ]+)\s+)?bis\s+(\d{1,2})\.\s*([A-Za-zäöüÄÖÜ]+)\s+(\d{4})"
)


class AbrechnungsFehler(ValueError):
    """Die Datei ist keine lesbare Provisionsabrechnung (Meldung auf Deutsch)."""


@dataclass(frozen=True)
class Meldung:
    schwere: str  # fehler | warnung | hinweis
    text: str
    zeile: int | None = None


@dataclass(frozen=True)
class Provisionszeile:
    zeile: int  # Zeile in der Datei (1-basiert)
    abschnitt: str
    gebucht: dt.date
    abrechnungsnummer: str
    abrechnungsdatum: dt.date | None
    auszahlungsbeleg: str
    auszahlungsdatum: dt.date | None
    bestellnummer: str
    lieferland: str
    transaktionstyp: str
    status: str
    beschreibung: str
    gtin: str
    warenwert: Decimal
    provision_satz: Decimal
    ust_satz: Decimal
    provision_brutto: Decimal

    @property
    def provision_netto(self) -> Decimal:
        """Nettogebühr dieser Zeile, ungerundet (negativ bei Erstattungen)."""
        return self.provision_brutto / (1 + self.ust_satz)


def _netto_gerundet(zeilen: Sequence[Provisionszeile]) -> Decimal:
    """Summe je USt-Satz: Brutto / (1 + Satz), je Satz auf den Cent gerundet."""
    je_satz: dict[Decimal, Decimal] = defaultdict(lambda: NULL)
    for z in zeilen:
        je_satz[z.ust_satz] += z.provision_brutto
    return sum((runde(b / (1 + satz)) for satz, b in je_satz.items()), NULL)


@dataclass(frozen=True)
class Abrechnung:
    nummer: str
    zeitraum_von: dt.date
    zeitraum_bis: dt.date
    zeilen: tuple[Provisionszeile, ...]
    zwischensummen: dict[str, tuple[Decimal, Decimal]] = field(default_factory=dict)
    gesamt_warenwert: Decimal | None = None
    gesamt_provision: Decimal | None = None
    abgezogene_provision: Decimal | None = None
    rechnungsbetrag: Decimal | None = None

    @property
    def brutto_summe(self) -> Decimal:
        return sum((z.provision_brutto for z in self.zeilen), NULL)

    @property
    def netto_gesamt(self) -> Decimal:
        """Nettogebühr des Zeitraums (Kosten), auf den Cent gerundet."""
        return _netto_gerundet(self.zeilen)

    @property
    def ust_gesamt(self) -> Decimal:
        """USt auf die Gebühr (Vorsteuer, keine Kosten)."""
        return self.brutto_summe - self.netto_gesamt

    @property
    def netto_je_abschnitt(self) -> dict[str, Decimal]:
        return {
            a: _netto_gerundet([z for z in self.zeilen if z.abschnitt == a])
            for a in sorted({z.abschnitt for z in self.zeilen})
        }

    @property
    def netto_je_bestellung(self) -> dict[str, Decimal]:
        """Ungerundete Nettogebühr je Bestellnummer (alle Zeilen, Erstattungen mindern)."""
        je: dict[str, Decimal] = defaultdict(lambda: NULL)
        for z in self.zeilen:
            je[z.bestellnummer] += z.provision_netto
        return dict(sorted(je.items()))


def _text(wert: Any) -> str:
    if wert is None:
        return ""
    if isinstance(wert, Decimal) and wert == wert.to_integral_value():
        return str(int(wert))  # Nummern, die Excel als Zahl liefert (z. B. GTIN)
    return str(wert).strip()


def _leer(zeile: Sequence[Any]) -> bool:
    return all(_text(z) == "" for z in zeile)


def _name(zelle: Any) -> str:
    return " ".join(_text(zelle).split()).casefold()


def _dezimal(wert: Any, nr: int, was: str) -> Decimal:
    if isinstance(wert, bool):
        raise AbrechnungsFehler(f"Zeile {nr}: {was} „{wert}“ ist keine Zahl.")
    if isinstance(wert, Decimal):
        return wert
    if isinstance(wert, int):
        return Decimal(wert)
    if not isinstance(wert, str):
        raise AbrechnungsFehler(f"Zeile {nr}: {was} „{wert}“ ist keine Zahl.")
    text = _text(wert).replace(" ", " ").replace(" ", "").removesuffix("€")
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        return Decimal(text)
    except InvalidOperation:
        raise AbrechnungsFehler(
            f"Zeile {nr}: {was} „{_text(wert)}“ ist keine Zahl."
        ) from None


def _erste_zahlzelle(zeile: Sequence[Any], nr: int) -> Any:
    """Der Betrag einer Textzeile steht rechts vom Text (in der Datei in der Provisionsspalte)."""
    for zelle in zeile[1:]:
        if _text(zelle) != "":
            return zelle
    raise AbrechnungsFehler(
        f"Zeile {nr}: Es steht kein Betrag neben „{_text(zeile[0])}“."
    )


def _datum(wert: Any, nr: int, was: str, pflicht: bool = True) -> dt.date | None:
    if isinstance(wert, dt.datetime):
        return wert.date()
    if isinstance(wert, dt.date):
        return wert
    text = _text(wert)
    if text == "":
        if pflicht:
            raise AbrechnungsFehler(f"Zeile {nr}: {was} fehlt.")
        return None
    for muster in ("%d.%m.%Y", "%Y-%m-%d", "%d.%m.%y"):
        try:
            return dt.datetime.strptime(text, muster).date()
        except ValueError:
            continue
    raise AbrechnungsFehler(f"Zeile {nr}: {was} „{text}“ ist kein Datum.")


def _zeitraum(titel: str) -> tuple[dt.date, dt.date] | None:
    m = _ZEITRAUM.search(titel)
    if not m:
        return None
    tag1, monat1, tag2, monat2, jahr = m.groups()
    try:
        bis_monat = MONATE[monat2.casefold()]
        von_monat = MONATE[monat1.casefold()] if monat1 else bis_monat
        return dt.date(int(jahr), von_monat, int(tag1)), dt.date(
            int(jahr), bis_monat, int(tag2)
        )
    except KeyError, ValueError:
        return None


def lese_provisionsabrechnung(tabelle: Sequence[Sequence[Any]]) -> Abrechnung:
    """Liest die Abrechnung aus der Tabelle (Zeilen als Listen); wirft AbrechnungsFehler."""
    if not tabelle:
        raise AbrechnungsFehler("Die Datei enthält keine Zeilen.")
    zeitraum = None
    abschnitt: str | None = None
    spalten: dict[str, int] | None = None
    zeilen: list[Provisionszeile] = []
    zwischen: dict[str, tuple[Decimal, Decimal]] = {}
    gesamt: tuple[Decimal, Decimal] | None = None
    abgezogen: Decimal | None = None
    rechnung: Decimal | None = None
    nummern: set[str] = set()

    for nr, roh in enumerate(tabelle, start=1):
        z = list(roh) + [None] * max(0, 16 - len(roh))
        if _leer(z):
            continue
        erste = _text(z[0])
        norm = _name(z[0])
        rest_leer = all(_text(c) == "" for c in z[1:])
        if norm.startswith("provisionsabrechnung") and rest_leer:
            zeitraum = _zeitraum(erste)
            continue
        if norm == "gebucht":
            index = {_name(c): i for i, c in enumerate(z) if _text(c) != ""}
            fehlend = [a for a in PFLICHT_ANZEIGE if a.casefold() not in index]
            if fehlend:
                raise AbrechnungsFehler(
                    f"Zeile {nr}: Spalte „{fehlend[0]}“ fehlt in der Kopfzeile."
                )
            spalten = index
            continue
        if norm in ABSCHNITTE and rest_leer:
            abschnitt = ABSCHNITTE[norm]
            continue
        if (
            rest_leer
            and "artikel" in norm
            and not norm.startswith(("zwischensumme", "gesamt"))
        ):
            raise AbrechnungsFehler(f"Zeile {nr}: Unbekannter Abschnitt „{erste}“.")
        w_i = spalten["warenwert"] if spalten else 12
        p_i = spalten["provision € (inkl. ust)"] if spalten else 15
        if norm.startswith("zwischensumme"):
            if abschnitt is None:
                raise AbrechnungsFehler(
                    f"Zeile {nr}: Zwischensumme außerhalb eines Abschnitts."
                )
            zwischen[abschnitt] = (
                _dezimal(z[w_i], nr, "Zwischensumme Warenwert"),
                _dezimal(z[p_i], nr, "Zwischensumme Provision"),
            )
            continue
        if norm.startswith("gesamt"):
            gesamt = (
                _dezimal(z[w_i], nr, "Gesamt Warenwert"),
                _dezimal(z[p_i], nr, "Gesamt Provision"),
            )
            continue
        if norm.startswith("abgezogene provision"):
            abgezogen = _dezimal(_erste_zahlzelle(z, nr), nr, "Abgezogene Provision")
            continue
        if norm.startswith("rechnungsbetrag"):
            rechnung = _dezimal(_erste_zahlzelle(z, nr), nr, "Rechnungsbetrag")
            continue
        if spalten is None or abschnitt is None:
            continue  # Text vor dem ersten Abschnitt (z. B. Hinweise)

        def feld(name: str, spalten: dict[str, int] = spalten, z: list[Any] = z) -> Any:
            i = spalten.get(name)
            return z[i] if i is not None and i < len(z) else None

        bestell = _text(feld("bestellnummer"))
        if bestell == "":
            raise AbrechnungsFehler(
                f"Zeile {nr}: Unerwartete Zeile ohne Bestellnummer im Abschnitt."
            )
        satz = _dezimal(feld("provision %"), nr, "Provision %")
        ust = _dezimal(feld("ust %"), nr, "USt %")
        if not (NULL <= satz <= 1) or not (NULL <= ust <= 1):
            raise AbrechnungsFehler(
                f"Zeile {nr}: Provision % und USt % müssen Anteile zwischen 0 und 1 sein (gelesen {satz} und {ust})."
            )
        nummer = _text(feld("provisionsabrechnung"))
        nummern.add(nummer)
        zeilen.append(
            Provisionszeile(
                zeile=nr,
                abschnitt=abschnitt,
                gebucht=_datum(feld("gebucht"), nr, "Gebucht"),  # type: ignore[arg-type]
                abrechnungsnummer=nummer,
                abrechnungsdatum=_datum(
                    feld("abrechnungsdatum"), nr, "Abrechnungsdatum", False
                ),
                auszahlungsbeleg=_text(feld("auszahlungsbeleg")),
                auszahlungsdatum=_datum(
                    feld("auszahlungsdatum"), nr, "Auszahlungsdatum", False
                ),
                bestellnummer=bestell,
                lieferland=_text(feld("lieferland")),
                transaktionstyp=_text(feld("transaktionstyp")),
                status=_text(feld("status")),
                beschreibung=_text(feld("beschreibung")),
                gtin=_text(feld("gtin")),
                warenwert=_dezimal(feld("warenwert"), nr, "Warenwert"),
                provision_satz=satz,
                ust_satz=ust,
                provision_brutto=_dezimal(
                    feld("provision € (inkl. ust)"), nr, "Provision"
                ),
            )
        )

    if abschnitt is None or not zeilen:
        raise AbrechnungsFehler("Die Datei enthält keinen Abschnitt mit Bestellzeilen.")
    if zeitraum is None:
        raise AbrechnungsFehler(
            "Der Zeitraum der Abrechnung ist im Titel nicht lesbar."
        )
    if len(nummern) != 1:
        raise AbrechnungsFehler(
            "Die Datei enthält mehrere Abrechnungsnummern: "
            + ", ".join(sorted(nummern))
            + "."
        )
    return Abrechnung(
        nummer=next(iter(nummern)),
        zeitraum_von=zeitraum[0],
        zeitraum_bis=zeitraum[1],
        zeilen=tuple(zeilen),
        zwischensummen=zwischen,
        gesamt_warenwert=gesamt[0] if gesamt else None,
        gesamt_provision=gesamt[1] if gesamt else None,
        abgezogene_provision=abgezogen,
        rechnungsbetrag=rechnung,
    )


def _eur(x: Decimal) -> str:
    return f"{x:.2f}".replace(".", ",")


def pruefe_abrechnung(a: Abrechnung) -> list[Meldung]:
    """Kontrollsummen gegen die Datei (centgenau) und Auffälligkeiten."""
    meldungen: list[Meldung] = []

    def fehler(text: str) -> None:
        meldungen.append(Meldung("fehler", text))

    for abschnitt, titel in TITEL.items():
        zeilen = [z for z in a.zeilen if z.abschnitt == abschnitt]
        if not zeilen and abschnitt not in a.zwischensummen:
            continue
        waren = sum((z.warenwert for z in zeilen), NULL)
        prov = runde(sum((z.provision_brutto for z in zeilen), NULL))
        if abschnitt not in a.zwischensummen:
            fehler(f"{titel}: Zwischensumme fehlt in der Datei.")
            continue
        zw_waren, zw_prov = a.zwischensummen[abschnitt]
        if waren != zw_waren:
            fehler(
                f"{titel}: Zwischensumme Warenwert {_eur(zw_waren)} in der Datei, Summe der Zeilen "
                f"{_eur(waren)} (Differenz {_eur(abs(waren - zw_waren))})."
            )
        if prov != zw_prov:
            fehler(
                f"{titel}: Zwischensumme Provision {_eur(zw_prov)} in der Datei, Summe der Zeilen "
                f"{_eur(prov)} (Differenz {_eur(abs(prov - zw_prov))})."
            )
    waren_summe = sum((z.warenwert for z in a.zeilen), NULL)
    prov_summe = runde(a.brutto_summe)
    if a.gesamt_provision is None or a.gesamt_warenwert is None:
        fehler("Gesamt: Die Zeile „Gesamt:“ fehlt in der Datei.")
    else:
        if a.gesamt_warenwert != waren_summe:
            fehler(
                f"Gesamt Warenwert {_eur(a.gesamt_warenwert)} in der Datei, Summe der Zeilen "
                f"{_eur(waren_summe)} (Differenz {_eur(abs(waren_summe - a.gesamt_warenwert))})."
            )
        if a.gesamt_provision != prov_summe:
            fehler(
                f"Gesamt Provision {_eur(a.gesamt_provision)} in der Datei, Summe der Zeilen "
                f"{_eur(prov_summe)} (Differenz {_eur(abs(prov_summe - a.gesamt_provision))})."
            )
    if a.rechnungsbetrag is None:
        fehler("Rechnungsbetrag fehlt in der Datei.")
    elif a.rechnungsbetrag != prov_summe:
        fehler(
            f"Rechnungsbetrag {_eur(a.rechnungsbetrag)} in der Datei, Summe der Provisionszeilen "
            f"{_eur(prov_summe)} (Differenz {_eur(abs(prov_summe - a.rechnungsbetrag))})."
        )
    if a.abgezogene_provision is None:
        fehler("Abgezogene Provision fehlt in der Datei.")
    elif a.rechnungsbetrag is not None and a.abgezogene_provision != a.rechnungsbetrag:
        fehler(
            f"Abgezogene Provision {_eur(a.abgezogene_provision)} weicht vom Rechnungsbetrag "
            f"{_eur(a.rechnungsbetrag)} ab."
        )
    for z in a.zeilen:
        erwartet = runde(z.warenwert * z.provision_satz * (1 + z.ust_satz))
        if erwartet != z.provision_brutto:
            meldungen.append(
                Meldung(
                    "warnung",
                    f"Provision {_eur(z.provision_brutto)} weicht von Warenwert × Provision % × "
                    f"(1 + USt %) = {_eur(erwartet)} ab.",
                    z.zeile,
                )
            )
    storno = sum(
        (z.provision_brutto for z in a.zeilen if z.abschnitt == "nicht_verfuegbar"),
        NULL,
    )
    if storno > 0:
        meldungen.append(
            Meldung(
                "hinweis",
                f"Händlerstorno: Im Abschnitt „{TITEL['nicht_verfuegbar']}“ ist die Provision "
                f"positiv ({_eur(storno)} brutto). Die Abrechnung wird übernommen, wie sie ist; "
                "ob Avocado sie zu Recht berechnet, ist mit Johann zu klären.",
            )
        )
    return meldungen
