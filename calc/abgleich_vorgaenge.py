"""Excel-Abgleich der Vorgangskette (T-058, T-003).

Ein Referenzmonat ist ein Ordner mit drei CSV-Dateien (UTF-8, Trennzeichen ``;``,
Dezimalpunkt, erste Zeile = Kopf). Echte Monate liegen nicht im Repo, sondern lokal unter
``data/referenz/<monat>/`` und werden über die Umgebungsvariable ``REFERENZ_DIR`` gelesen.

- ``parameter.csv``: ``art;schluessel;wert`` mit den Kostensätzen: ``ust`` (Anteil),
  ``bearbeitung`` (je retourniertem Artikel), ``provision`` (je Kanal, Anteil),
  ``rueckversand`` (je Land; der Schlüssel ``Sonstige`` gilt für unbekannte Länder).
- ``vorgaenge.csv``: je Vorgangszeile ``excel_zeile;beleg;kanal;artikelnummer;land;
  summe_brutto;menge_liefer;retoure_roh;ek_stueck;sls_je_artikel`` (leer = fehlt) und
  optional die Excel-Werte der Zeile ``erwartet_<feld>`` für ``netto_behalten``, ``provision``,
  ``ek_behalten``, ``sls_hinversand``, ``retourenkosten``, ``db``.
- ``erwartet.csv``: ``ebene;schluessel;feld;wert`` mit den Summen aus der Excel auf den Cent;
  ``ebene`` ist ``gesamt`` (schluessel leer), ``kanal``, ``land`` oder ``artikel``.

Gerechnet wird mit ``calc.vorgang`` (ungerundet). Zeilen werden gegen die Excel-Gleitkommawerte
verglichen (Toleranz nur für Gleitkommaspuren, 1e-6), Summen erst nach dem Runden auf den Cent
centgenau (Toleranz 0,00 €). Der Bericht nennt Zelle (Excel-Zeile bzw. Ebene/Schlüssel/Feld),
Excel-Wert, Plattform-Wert und Differenz.
"""

import csv
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from calc.abgleich import Abgleich, Abweichung, ReferenzFehler
from calc.rundung import runde
from calc.vorgang import Parameter, Vorgang, rechne_vorgaenge

FELDER = (
    "netto_behalten",
    "provision",
    "ek_behalten",
    "sls_hinversand",
    "retourenkosten",
    "db",
)
EBENEN = ("gesamt", "kanal", "land", "artikel")
ZEILEN_TOLERANZ = Decimal("0.000001")  # nur Gleitkommaspuren der Excel
SUMMEN_TOLERANZ = Decimal(
    "0.000001"
)  # Rundungsgrenzfälle: ungerundet gleich bis auf Gleitkomma
NULL = Decimal(0)


@dataclass
class VorgangsAbgleich(Abgleich):
    """Abgleich mit zusätzlich ausgewiesenen Rundungsgrenzfällen (T-051).

    Ein Rundungsgrenzfall ist eine Summe, die ungerundet bis auf Gleitkommaspuren der Excel
    übereinstimmt, deren gerundeter Cent aber abweicht, weil der Wert genau auf der Cent-Hälfte
    liegt (Excel: Gleitkomma knapp darunter, Plattform: Decimal exakt darauf). Sie zählen nicht
    als Abweichung, werden aber einzeln im Bericht genannt.
    """

    grenzfaelle: list[Abweichung] = field(default_factory=list)

    def bericht(self) -> str:
        text = super().bericht()
        if self.grenzfaelle:
            kopf = f"{len(self.grenzfaelle)} Rundungsgrenzfall/-fälle (Excel-Gleitkomma, Cent-Hälfte):"
            text += (
                "\n"
                + kopf
                + "\n"
                + "\n".join("  " + g.zeile() for g in self.grenzfaelle)
            )
        return text


def _lies(ordner: Path, name: str, spalten: Iterable[str]) -> list[dict[str, str]]:
    pfad = ordner / name
    if not pfad.is_file():
        raise ReferenzFehler(f"{pfad} fehlt")
    with pfad.open(encoding="utf-8", newline="") as f:
        leser = csv.DictReader(f, delimiter=";")
        fehlend = [s for s in spalten if s not in (leser.fieldnames or [])]
        if fehlend:
            raise ReferenzFehler(f"{name}: Spalte(n) fehlen: {', '.join(fehlend)}")
        return list(leser)


def _dec(text: str, ort: str) -> Decimal:
    try:
        return Decimal(text.strip())
    except InvalidOperation:
        raise ReferenzFehler(f"{ort}: „{text}“ ist keine Zahl") from None


def _parameter(ordner: Path) -> Parameter:
    ust: Decimal | None = None
    bearbeitung: Decimal | None = None
    provision: dict[str, Decimal] = {}
    rueckversand: dict[str, Decimal] = {}
    ohne_rueckversand: set[str] = set()
    for nr, z in enumerate(
        _lies(ordner, "parameter.csv", ("art", "schluessel", "wert")), start=2
    ):
        ort = f"parameter.csv Zeile {nr}"
        wert = _dec(z["wert"], ort)
        art, schluessel = z["art"].strip(), z["schluessel"].strip()
        if art == "ust":
            ust = wert
        elif art == "bearbeitung":
            bearbeitung = wert
        elif art == "provision":
            provision[schluessel] = wert
        elif art == "rueckversand":
            rueckversand[schluessel] = wert
        elif art == "ohne_rueckversand":
            ohne_rueckversand.add(schluessel)
        else:
            raise ReferenzFehler(f"{ort}: Art „{art}“ unbekannt")
    if ust is None or bearbeitung is None:
        raise ReferenzFehler("parameter.csv: ust und bearbeitung sind Pflicht")
    if "Sonstige" not in rueckversand:
        raise ReferenzFehler(
            "parameter.csv: rueckversand für „Sonstige“ (unbekanntes Land) fehlt"
        )
    return Parameter(
        ust,
        provision,
        bearbeitung,
        rueckversand,
        standardland="Sonstige",
        ohne_rueckversand=frozenset(ohne_rueckversand),
    )


def _vorgaenge(
    ordner: Path,
) -> tuple[list[dict[str, str]], list[Vorgang], bool]:
    basis = (
        "excel_zeile",
        "beleg",
        "kanal",
        "artikelnummer",
        "land",
        "summe_brutto",
        "menge_liefer",
        "retoure_roh",
        "ek_stueck",
        "sls_je_artikel",
    )
    zeilen = _lies(ordner, "vorgaenge.csv", basis)
    mit_erwartung = (
        all(f"erwartet_{f}" in zeilen[0] for f in FELDER) if zeilen else False
    )
    vorgaenge = []
    for nr, z in enumerate(zeilen, start=2):
        ort = f"vorgaenge.csv Zeile {nr}"
        sls = z["sls_je_artikel"].strip()
        vorgaenge.append(
            Vorgang(
                beleg=z["beleg"],
                kanal=z["kanal"],
                artikelnummer=z["artikelnummer"],
                summe_brutto=_dec(z["summe_brutto"], ort),
                menge_liefer=_dec(z["menge_liefer"], ort),
                retoure_roh=_dec(z["retoure_roh"], ort),
                ek_stueck=_dec(z["ek_stueck"], ort),
                sls_je_artikel=_dec(sls, ort) if sls else None,
                land=z["land"],
            )
        )
    return zeilen, vorgaenge, mit_erwartung


def vergleiche_vorgaenge(ordner: Path) -> VorgangsAbgleich:
    """Rechnet einen Referenzmonat nach und vergleicht Zeilen und Summen mit der Excel."""
    parameter = _parameter(ordner)
    zeilen, vorgaenge, mit_erwartung = _vorgaenge(ordner)
    try:
        ergebnisse = rechne_vorgaenge(vorgaenge, parameter)
    except ValueError as fehler:
        raise ReferenzFehler(f"Rechnung nicht möglich: {fehler}") from fehler
    abgleich = VorgangsAbgleich(monat=ordner.name)

    if mit_erwartung:
        for z, e in zip(zeilen, ergebnisse, strict=True):
            for feld in FELDER:
                erwartet = _dec(
                    z[f"erwartet_{feld}"], f"vorgaenge.csv Zeile {z['excel_zeile']}"
                )
                berechnet: Decimal = getattr(e, feld)
                abgleich.verglichen += 1
                differenz = berechnet - erwartet
                if abs(differenz) > ZEILEN_TOLERANZ:
                    abgleich.abweichungen.append(
                        Abweichung(
                            f"Vorgänge Excel-Zeile {z['excel_zeile']}/{feld}",
                            erwartet,
                            berechnet,
                            differenz,
                        )
                    )

    summen: dict[tuple[str, str, str], Decimal] = defaultdict(lambda: NULL)
    for v, e in zip(vorgaenge, ergebnisse, strict=True):
        schluessel = {
            "gesamt": "",
            "kanal": v.kanal,
            "land": v.land,
            "artikel": v.artikelnummer,
        }
        for ebene in EBENEN:
            for feld in FELDER:
                summen[(ebene, schluessel[ebene], feld)] += getattr(e, feld)

    for nr, z in enumerate(
        _lies(ordner, "erwartet.csv", ("ebene", "schluessel", "feld", "wert")), start=2
    ):
        ort = f"erwartet.csv Zeile {nr}"
        if z["ebene"] not in EBENEN or z["feld"] not in FELDER:
            raise ReferenzFehler(
                f"{ort}: Ebene „{z['ebene']}“ oder Feld „{z['feld']}“ unbekannt"
            )
        erwartet = runde(_dec(z["wert"], ort))
        schluessel_wert = z["schluessel"].strip()
        kennung = (z["ebene"], schluessel_wert, z["feld"])
        berechnet_roh = summen.get(kennung)
        abgleich.verglichen += 1
        zelle = f"{z['ebene']}/{schluessel_wert}/{z['feld']}"
        if berechnet_roh is None:
            abgleich.abweichungen.append(Abweichung(zelle, erwartet, None, None))
            continue
        berechnet = runde(berechnet_roh)
        if berechnet != erwartet:
            abweichung = Abweichung(zelle, erwartet, berechnet, berechnet - erwartet)
            roh = (z.get("roh") or "").strip()
            if roh and abs(berechnet_roh - _dec(roh, ort)) <= SUMMEN_TOLERANZ:
                abgleich.grenzfaelle.append(abweichung)
            else:
                abgleich.abweichungen.append(abweichung)
    return abgleich
