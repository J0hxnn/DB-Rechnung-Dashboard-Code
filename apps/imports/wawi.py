"""Import-Vorlage Warenwirtschaft (T-098 Avocado über den WaWi-Export, T-100), reine Logik.

Der WaWi-Export (Excel-Blätter „Vorgänge“ und „Retouren“, Rohspalten A–Q) wird in die Standardtabelle
der Import-Strecke umgeformt (Bestellnummer, Position, Belegzeit, Kanal, Artikel, Betrag, Basis,
Steuersatz, Menge). Danach laufen Vorschau, Prüfung, Dubletten, Übernahme und Rücknahme unverändert.
Die Umformung ist 1:1 zeilentreu, damit Meldungen die Zeile der Quelldatei nennen.

Vorgänge (eine Zeile je Artikelposition eines Belegs):
- Bestellnummer = Auftragsnummer (Schlüssel zur Avocado-Abrechnung), Position = Belegnummer,
  Adressnummer (Kunde) wird nicht übernommen.
- Kanal aus „Art des Vorganges“ (B2C_Avocado, B2C_SHOPIFY, TB_AY_*, TB_OT_*, TB_LM_*, TB_GL_*, TB_BO_*),
  ersatzweise aus „Vorgangsart“. Unbekannte Kennungen bleiben als Text stehen und werden in der
  Prüfung als unbekannter Kanal gemeldet.
- Betrag = Einzelpreis × Liefermenge, **brutto** (wie die Spalte SUMME der Excel), leer = 0; Menge = Liefermenge
  (leer = 0). Steuersatz = WAWI_UST_SATZ (die Excel rechnet mit einem Satz).
- Artikel 1000 (Versand): Betrag = Einzelpreis × Liefermenge (der Versanderlös zählt in jedem Monat im Umsatz
  mit), aber Menge = 0 (der Versand zählt nicht in der Menge, wie die Summe der Spalte MENGE_Liefer der Excel). EK und Hinversand sind für 1000 immer 0
  (vorgaenge_abgleich, stammdaten).
- Die Auftragsnummer kann mehrere, durch Komma getrennte Nummern enthalten (externe und interne Nummer);
  sie wird unverändert gespeichert, die Zuordnung der Retouren teilt sie (apps/imports/wawi_eingaben.py).
Retouren (Blatt „Retouren“: Datum, Auftragsnummer, Belegnummer, Artikelnummer, Menge):
- Zeile mit Menge **negativ** und Betrag 0 (die Retourenmenge ist Eingabe der Excel-Kette in
  calc/vorgang, der Betrag ergibt sich dort aus der Verkaufszeile). Der Kanal bleibt leer und ist der
  Kanal des Imports.

Typen sind gemischt (Text oder Zahl): Datum als Datum, Text oder Excel-Zahl, Mengen und Preise als
„99,99“, Zahl oder leer, Beleg-/Artikelnummern als Text oder Zahl. Datum und Zahlen laufen über
parse_datum und parse_betrag; Gleitkommazellen aus Excel werden über ihre kürzeste Schreibweise gelesen.
"""

from dataclasses import dataclass
from decimal import Decimal

from calc.kanaele import KANAL_NAME

from .formate import FormatFehler, parse_betrag, parse_datum
from .spalten import normalisiere

WAWI_UST_SATZ = Decimal(
    "0.19"
)  # [E] ein Satz wie in der Excel (tbl_Kosten), später je Artikel
KOPF_STANDARD = [
    "Bestellnummer",
    "Position",
    "Belegzeit",
    "Kanal",
    "Artikel",
    "Betrag",
    "Basis",
    "Steuersatz",
    "Menge",
]
KANAL_NACH_KENNUNG = (  # Präfix der Kennung (Großschreibung egal) -> Kanalname
    # Die Namen kommen aus calc/kanaele.py (die eine feste Zuordnung zu den Excel-Kürzeln);
    # nie hier neu schreiben, sonst passen Import und Ads-Kanalbindung nicht mehr zusammen.
    ("B2C_AVOCADO", KANAL_NAME["AVO"]),
    ("B2C_SHOPIFY", KANAL_NAME["Shopify"]),
    ("TB_AY_", KANAL_NAME["AY"]),
    ("TB_OT_", KANAL_NAME["OTT"]),
    ("TB_LM_", KANAL_NAME["LIM"]),
    ("TB_GL_", KANAL_NAME["GAL"]),
    ("TB_BO_", KANAL_NAME["BOL"]),
)
VORGAENGE, RETOUREN = "vorgaenge", "retouren"
ARTIKEL_VERSAND = "1000"
_PFLICHT = {"belegnummer", "auftragsnummer", "artikelnummer", "menge"}


@dataclass(frozen=True)
class WawiTabelle:
    art: str  # VORGAENGE oder RETOUREN
    tabelle: list[list[object]]  # Standardtabelle, erste Zeile = KOPF_STANDARD


def erkenne_wawi(kopf: list[object]) -> str | None:
    """VORGAENGE, RETOUREN oder None, nur anhand der Spaltenköpfe."""
    namen = {normalisiere(k) for k in kopf if str(k).strip()}
    if not _PFLICHT <= namen:
        return None
    if "lieferdatum" in namen and "liefermenge" in namen:
        return VORGAENGE
    if "datum" in namen and "lieferdatum" not in namen:
        return RETOUREN
    return None


def kanal_aus_kennung(text: object) -> str | None:
    kennung = str(text or "").strip().upper()
    for praefix, name in KANAL_NACH_KENNUNG:
        if kennung.startswith(praefix):
            return name
    return None


def _text(wert: object) -> str:
    """Beleg-/Artikelnummern: Zahl oder Text -> Text ohne „.0“ und ohne Leerraum."""
    if wert is None:
        return ""
    if isinstance(wert, float) and wert.is_integer():
        return str(int(wert))
    return str(wert).strip()


def _dezimal(wert: object) -> Decimal | None:
    """Zahl aus Text, int oder float (Excel). None = leer; wirft FormatFehler bei Unlesbarem."""
    if wert is None or (isinstance(wert, str) and not wert.strip()):
        return None
    if isinstance(wert, float):
        return Decimal(repr(wert))
    return parse_betrag(wert).wert


def _zahl_text(wert: Decimal) -> str:
    return format(wert, "f")


def _betrag_text(wert: Decimal) -> str:
    """Betrag mit mindestens zwei Nachkommastellen, ohne Rundung."""
    zwei = wert.quantize(Decimal("0.01"))
    return format(zwei if zwei == wert else wert, "f")


def _spalten(kopf: list[object]) -> dict[str, int]:
    index: dict[str, int] = {}
    for i, k in enumerate(kopf):
        index.setdefault(normalisiere(k), i)
    return index


def _zeile_vorgang(
    z: list[object], ix: dict[str, int], art_spalte: str | None
) -> list[object]:
    def hole(name: str) -> object:
        i = ix.get(name)
        return None if i is None else z[i] if i < len(z) else None

    kanal = None
    for quelle in (art_spalte, "vorgangsart"):
        kanal = kanal_aus_kennung(hole(quelle)) if quelle else None
        if kanal:
            break
    if (
        kanal is None
    ):  # unbekannte Kennung: Text stehen lassen, die Prüfung meldet den Kanal
        kanal = _text(hole(art_spalte) if art_spalte else None) or _text(
            hole("vorgangsart")
        )
    try:
        beleg = parse_datum(hole("lieferdatum")).wert.isoformat()
    except FormatFehler:
        beleg = _text(hole("lieferdatum"))  # die Prüfung meldet das Datum zeilengenau
    try:
        menge = _dezimal(hole("liefermenge")) or Decimal(0)
        preis = _dezimal(hole("einzelpreis")) or Decimal(0)
        betrag = _betrag_text(preis * menge)
        # Der Versand (Artikel 1000) zählt im Umsatz, nicht in der Menge (Spalte MENGE_Liefer der Excel).
        mengetext = (
            "0"
            if _text(hole("artikelnummer")) == ARTIKEL_VERSAND
            else _zahl_text(menge)
        )
    except FormatFehler:
        betrag = (
            _text(hole("einzelpreis")) or "?"
        )  # Prüfung meldet „kein gültiger Betrag“
        mengetext = _text(hole("liefermenge"))
    artikel = _text(hole("artikelnummer"))
    return [
        _text(hole("auftragsnummer")),
        _text(hole("belegnummer")),
        beleg,
        kanal,
        artikel,
        betrag,
        "brutto",
        str(WAWI_UST_SATZ),
        mengetext,
    ]


def _zeile_retoure(z: list[object], ix: dict[str, int]) -> list[object]:
    def hole(name: str) -> object:
        i = ix.get(name)
        return None if i is None else z[i] if i < len(z) else None

    try:
        datum = parse_datum(hole("datum")).wert.isoformat()
    except FormatFehler:
        datum = _text(hole("datum"))
    try:
        menge = _dezimal(hole("menge"))
        mengetext = _zahl_text(-abs(menge)) if menge else "0"
    except FormatFehler:
        mengetext = _text(hole("menge"))
    return [
        _text(hole("auftragsnummer")),
        _text(hole("belegnummer")),
        datum,
        "",
        _text(hole("artikelnummer")),
        "0.00",
        "brutto",
        str(WAWI_UST_SATZ),
        mengetext,
    ]


def zu_standardtabelle(tabelle: list[list[object]]) -> WawiTabelle | None:
    """Formt einen WaWi-Export in die Standardtabelle um; None, wenn es keiner ist."""
    if not tabelle:
        return None
    art = erkenne_wawi(tabelle[0])
    if art is None:
        return None
    ix = _spalten(tabelle[0])
    art_spalte = next((n for n in ix if n.startswith("artdesvorganges")), None)
    neu: list[list[object]] = [list(KOPF_STANDARD)]
    for roh in tabelle[1:]:
        z = list(roh)
        if all(_text(c) == "" for c in z):
            neu.append(
                [""] * len(KOPF_STANDARD)
            )  # Leerzeile bleibt Leerzeile (gleiche Zeilennummer)
            continue
        neu.append(
            _zeile_vorgang(z, ix, art_spalte)
            if art == VORGAENGE
            else _zeile_retoure(z, ix)
        )
    return WawiTabelle(art, neu)
