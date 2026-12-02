"""Import-Vorlage Otto Product Ads (T-125).

Der Export („…_artikel.csv“) ist eine Semikolon-CSV: Zeile 1 ist ein Kommentar („…maximal 30.000
Zeilen“), dann eine Leerzeile, dann der Kopf. Je Zeile steht eine Kampagne und eine Artikelnummer;
in der Spalte SKU stehen mehrere Varianten-SKUs kommagetrennt in einer Zelle. Beträge sind Text
(„11,04 €“) und werden vom Import als Decimal gelesen. Es gibt kein Tagesdatum: Der Kalendermonat
kommt aus dem Formular (T-128).

Übersetzung ins generische Format:
    Kampagnentyp & -name -> kampagne     Artikelnummer -> item_id (Marktplatz-ID)
    SKU -> sku_liste (wird als ItemSkus gespeichert)   Ausgaben -> kosten
    Impressionen, Klicks -> impressionen, klicks
    Umsatz -> plattform_umsatz und ROAS (z. B. „1621,98 %“) -> plattform_roas als Faktor (16,2198);
    beides nur Information (T-119), es wird nie verrechnet.
Zeilen ohne Ausgaben (leer oder 0) werden ignoriert und gezählt; Artikelnummern, die mit
verschiedenen Kampagnen mehrfach vorkommen, sind keine Dubletten. Hat der Export mindestens
30.000 Zeilen, kommt die Warnung „Export evtl. abgeschnitten“.
"""

from datetime import date
from decimal import Decimal

from apps.imports.formate import FormatFehler, parse_betrag
from apps.imports.spalten import normalisiere

from . import Tabelle, Vorlage

PLATTFORM = "Otto"
MAX_ZEILEN = 30000  # Obergrenze des Exports laut Kommentarzeile
KOPF = [
    "datum",
    "plattform",
    "konto",
    "kampagne",
    "item_id",
    "sku_liste",
    "klicks",
    "impressionen",
    "plattform_umsatz",
    "plattform_roas",
    "kosten",
]
_QUELLSPALTEN = {
    "kampagne": "kampagnentypname",
    "item_id": "artikelnummer",
    "sku_liste": "sku",
    "kosten": "ausgaben",
    "klicks": "klicks",
    "impressionen": "impressionen",
    "plattform_umsatz": "umsatz",
    "plattform_roas": "roas",
}
_KENNSPALTEN = {"kampagnentypname", "artikelnummer", "ausgaben"}
_SUCHE_BIS_ZEILE = 20


def _zelle(wert: object) -> str:
    return "" if wert is None else str(wert).strip()


def _kopfzeile(tabelle: Tabelle) -> tuple[int, dict[str, int]] | None:
    """(Index der Kopfzeile, {Quellname normalisiert: Spaltenindex}) oder None."""
    for i, zeile in enumerate(tabelle[:_SUCHE_BIS_ZEILE]):
        namen = {normalisiere(z): j for j, z in enumerate(zeile) if _zelle(z)}
        if _KENNSPALTEN <= namen.keys():
            return i, namen
    return None


def erkenne(tabelle: Tabelle) -> bool:
    return _kopfzeile(tabelle) is not None


def _kosten_vorhanden(text: str) -> bool:
    """Ausgaben gefüllt und nicht 0 (unlesbare Werte zählen als gefüllt: die Prüfung meldet sie)."""
    if not text:
        return False
    try:
        return parse_betrag(text).wert != 0
    except FormatFehler:
        return True


def _roas_faktor(text: str) -> str:
    """„1621,98 %“ -> „16.2198“ (Faktor Umsatz ÷ Ausgaben, vier Nachkommastellen); sonst unverändert."""
    if not text.endswith("%"):
        return text
    try:
        prozent = parse_betrag(text.removesuffix("%").strip()).wert
    except FormatFehler:
        return text
    return str((prozent / 100).quantize(Decimal("0.0001")))


def normalisiere_otto(tabelle: Tabelle, datum: date) -> tuple[Tabelle, dict]:
    gefunden = _kopfzeile(tabelle)
    if gefunden is None:
        raise ValueError("Kein Otto-Product-Ads-Kopf gefunden.")
    kopf_index, spalten = gefunden

    def hole(zeile: list[object], feld: str) -> str:
        j = spalten.get(_QUELLSPALTEN[feld])
        return _zelle(zeile[j]) if j is not None and j < len(zeile) else ""

    ergebnis: Tabelle = [list(KOPF)]
    nummern = [kopf_index + 1]
    leer = ohne_kosten = daten = 0
    for i, zeile in enumerate(tabelle[kopf_index + 1 :], start=kopf_index + 1):
        if all(_zelle(z) == "" for z in zeile):
            leer += 1
            continue
        daten += 1
        if not _kosten_vorhanden(hole(zeile, "kosten")):
            ohne_kosten += 1
            continue
        ergebnis.append(
            [
                datum.isoformat(),
                PLATTFORM,
                "",
                hole(zeile, "kampagne"),
                hole(zeile, "item_id"),
                hole(zeile, "sku_liste"),
                hole(zeile, "klicks"),
                hole(zeile, "impressionen"),
                hole(zeile, "plattform_umsatz"),
                _roas_faktor(hole(zeile, "plattform_roas")),
                hole(zeile, "kosten"),
            ]
        )
        nummern.append(i + 1)
    warnungen = []
    if daten >= MAX_ZEILEN:
        warnungen.append(
            f"Export evtl. abgeschnitten: Die Datei hat {daten} Zeilen, der Otto-Export liefert "
            f"höchstens {MAX_ZEILEN}. Bitte den Zeitraum teilen und prüfen, ob alles dabei ist."
        )
    return ergebnis, {
        "zeilen_leer": leer,
        "zeilen_ohne_kosten": ohne_kosten,
        "zeilennummern": nummern,
        "warnungen": warnungen,
        "info": {"zeilen_gesamt": daten, "zeilen_mit_ausgaben": daten - ohne_kosten},
    }


VORLAGE = Vorlage(
    schluessel="otto_product_ads",
    name="Otto Product Ads",
    label="Otto Product Ads (Artikel-Export)",
    erkenne=erkenne,
    normalisiere=normalisiere_otto,
)
