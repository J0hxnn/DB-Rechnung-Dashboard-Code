"""Vorlage About You Sponsored Products (T-126).

Export „ay_sp_products-overviewaggregated“: ein Blatt, Kopf in Zeile 1, eine Zeile je Product ID,
über den Zeitraum aggregiert (kein Datum). Gelesen wird je Product ID:
- `Ad Spend` als Kosten (Pflicht), `Ad Clicks Total` als Klicks, `Ad Impressions (Onsite)` als
  Impressionen,
- `Ad GMV` als `plattform_umsatz` und `ROAS (€)` als `plattform_roas` (Faktor, 4 Nachkommastellen):
  vom Marktplatz gemeldete Info, nie verrechnet (`conversion_wert` bleibt leer),
- beide zusätzlich als Anzeige je Zeile in `info["zeilen_info"]`.
Ignoriert und gezählt werden Leerzeilen (keine Kennzahlen, nur beschreibende Spalten wie Product
ID oder Brand gefüllt) und Zeilen ohne Spend (Kennzahlen vorhanden, aber Spend leer oder 0).
Die Kontrollsumme der Datei ist die exakte Summe aller Ad-Spend-Werte (`summe_spend_datei`).
Die Plattform ist fest „About You“, die Kampagne „About You Sponsored Products“, ein Konto gibt es nicht.
Ob die Kosten netto oder brutto sind, steht in der Datei nicht (T-129): Das legt der Import fest.
"""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from . import Vorlage

ZIELSPALTEN = (
    "datum",
    "plattform",
    "konto",
    "kampagne",
    "item_id",
    "sku",
    "sku_liste",
    "klicks",
    "impressionen",
    "conversion_wert",
    "plattform_umsatz",
    "plattform_roas",
    "kosten",
)
SCHLUESSEL = "about_you_sp"
PLATTFORM = "About You"
KAMPAGNE = "About You Sponsored Products"

PRODUCT_ID = "Product ID"
SPEND = "Ad Spend"
KLICKS = "Ad Clicks Total"
IMPRESSIONEN = "Ad Impressions (Onsite)"
AD_GMV = "Ad GMV"
ROAS_EUR = "ROAS (€)"
# Beschreibende Spalten: Eine Zeile, in der nur diese gefüllt sind, hat keine Werbedaten (leer).
BESCHREIBEND = {
    _n for _n in (PRODUCT_ID, "Brand", "Product Group", "Product Category", "Gender")
}


class VorlagenFehler(ValueError):
    """Die Datei passt nicht zur Vorlage (z. B. Pflichtspalte fehlt)."""


def _name(zelle: Any) -> str:
    return " ".join(str(zelle).split()).casefold()


def _spalten(kopf: Sequence[Any]) -> dict[str, int]:
    """Spaltenname (normalisiert) -> Index."""
    return {_name(k): i for i, k in enumerate(kopf)}


def _erkenne(tabelle: list[list[Any]]) -> bool:
    if not tabelle:
        return False
    s = _spalten(tabelle[0])
    return (
        _name(PRODUCT_ID) in s
        and _name(SPEND) in s
        and (_name(IMPRESSIONEN) in s or _name(KLICKS) in s)
    )


def _leer(wert: Any) -> bool:
    return wert is None or (isinstance(wert, str) and wert.strip() == "")


def _zahl(wert: Any) -> Decimal | None:
    """Zahl als Decimal (Gleitkomma über repr, kein Binärrest); None, wenn keine Zahl."""
    if isinstance(wert, bool) or _leer(wert):
        return None
    if isinstance(wert, int):
        return Decimal(wert)
    if isinstance(wert, float):
        return Decimal(repr(wert))
    return None


def _text(zahl: Decimal | None) -> str:
    return "" if zahl is None else str(zahl)


def _roas_faktor(wert: Any) -> Any:
    """ROAS (€) als Faktor mit Punkt und 4 Nachkommastellen (z. B. 6.4000); Unlesbares bleibt Text."""
    if _leer(wert):
        return ""
    zahl = _zahl(wert)
    if zahl is None:
        return wert
    return str(zahl.quantize(Decimal("0.0001")))


def _id_text(wert: Any) -> str:
    if _leer(wert):
        return ""
    if isinstance(wert, float) and wert.is_integer():
        return str(int(wert))
    return str(wert).strip()


def _normalisiere(
    tabelle: list[list[Any]], datum: date
) -> tuple[list[list[Any]], dict[str, Any]]:
    if not tabelle:
        raise VorlagenFehler("Die Datei enthält keine Zeilen.")
    kopf = list(tabelle[0])
    s = _spalten(kopf)
    for pflicht in (PRODUCT_ID, SPEND):
        if _name(pflicht) not in s:
            raise VorlagenFehler(f"Pflichtspalte „{pflicht}“ fehlt in der Datei.")
    i_pid, i_spend = s[_name(PRODUCT_ID)], s[_name(SPEND)]
    i_klicks = s.get(_name(KLICKS))
    i_impr = s.get(_name(IMPRESSIONEN))
    i_gmv = s.get(_name(AD_GMV))
    i_roas = s.get(_name(ROAS_EUR))

    def hole(zeile: list[Any], i: int | None) -> Any:
        return zeile[i] if i is not None and i < len(zeile) else None

    beschreibend = {_name(n) for n in BESCHREIBEND}
    kennzahlen = {i for i, k in enumerate(kopf) if _name(k) not in beschreibend}
    leerzeile: list[Any] = [""] * len(ZIELSPALTEN)
    ausgabe: list[list[Any]] = [list(ZIELSPALTEN)]
    leer = ohne_spend = mit_spend = ohne_id = 0
    summe = Decimal(0)
    zeilen_info: dict[str, dict[str, str]] = {}
    for nr, roh in enumerate(tabelle[1:], start=2):
        zeile = list(roh)
        if all(_leer(z) for i, z in enumerate(zeile) if i in kennzahlen):
            leer += 1
            ausgabe.append(list(leerzeile))
            continue
        spend_roh = hole(zeile, i_spend)
        zahl = _zahl(spend_roh)
        if _leer(spend_roh) or (zahl is not None and zahl == 0):
            ohne_spend += 1
            ausgabe.append(list(leerzeile))
            continue
        mit_spend += 1
        if zahl is not None:
            summe += zahl
        pid = _id_text(hole(zeile, i_pid))
        if pid == "":
            ohne_id += 1
        klicks, impr, gmv = (
            hole(zeile, i_klicks),
            hole(zeile, i_impr),
            hole(zeile, i_gmv),
        )
        ausgabe.append(
            [
                datum.isoformat(),
                PLATTFORM,
                "",
                KAMPAGNE,
                pid,
                "",  # sku: der Export enthält keine SKU
                "",  # sku_liste: keine Liste je Product ID
                "" if _leer(klicks) else klicks,
                "" if _leer(impr) else impr,
                "",  # conversion_wert: der Export enthält keinen eigenen Conversion-Wert
                "" if _leer(gmv) else gmv,  # plattform_umsatz (Info)
                _roas_faktor(hole(zeile, i_roas)),  # plattform_roas (Info)
                spend_roh,  # unverändert: nicht lesbare Werte meldet die Prüfung des Imports
            ]
        )
        zeilen_info[str(nr)] = {
            "ad_gmv": _text(_zahl(gmv)),
            "roas_eur": _text(_zahl(hole(zeile, i_roas))),
        }
    info = {
        "zeilen_leer": leer,
        "zeilen_ohne_kosten": ohne_spend,
        # Nur Anzeige (Beträge als Text, damit die Angaben ins JSON des Imports passen):
        "info": {
            "zeilen_gesamt": len(tabelle) - 1,
            "zeilen_mit_spend": mit_spend,
            "zeilen_ohne_produkt_id": ohne_id,
            "summe_spend_datei": str(summe),
            "zeilen_info": zeilen_info,  # je Dateizeile: Ad GMV und ROAS (€) als Info (T-119)
        },
        # Es werden keine Zeilen entfernt: Zeile n der Datei ist Zeile n der Tabelle.
        "zeilennummern": list(range(1, len(tabelle) + 1)),
    }
    return ausgabe, info


VORLAGE = Vorlage(
    schluessel=SCHLUESSEL,
    name="About You Sponsored Products",
    label="About You Sponsored Products (Produktübersicht, aggregiert)",
    erkenne=_erkenne,
    normalisiere=_normalisiere,
)
