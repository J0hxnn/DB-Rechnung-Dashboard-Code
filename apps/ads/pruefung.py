"""Prüfung je Zeile für Ads-Berichte (T-110), reine Logik ohne Datenbank.

Pflichtspalten sind Datum, Plattform, Kampagne und Kosten; Konto, Item-/Produkt-ID, Klicks,
Impressionen und Conversion-Wert sind optional. Die Kosten gehören netto in die Auswertung
(USt auf Ads ist Vorsteuer): Der Nutzer legt beim Import fest, ob die Datei netto oder brutto
rechnet; bei brutto rechnet calc.netto mit dem angegebenen Steuersatz auf netto um.
Meldungen auf Deutsch mit Zeile, Spalte, Wert und Ursache wie bei den Bestellimporten.
"""

import datetime as dt
import re
from decimal import Decimal

from apps.imports.formate import FormatFehler, parse_datum
from apps.imports.pruefung import (
    FEHLER,
    WARNUNG,
    Meldung,
    Pruefergebnis,
    betrag_aus_zelle,
)
from calc.netto import Basis, Umsatz, nettoerloes
from calc.rundung import runde

from .spalten import PFLICHTFELDER

SCHLUESSEL_FELDER = ("datum", "plattform", "konto", "kampagne", "item_id")
NULL = Decimal(0)


def _text(wert) -> str:
    if wert is None:
        return ""
    if isinstance(wert, float) and wert == int(wert):
        return str(int(wert))  # Excel liefert IDs gern als 12345.0
    return str(wert).strip()


def _skus(roh) -> list[str]:
    """Kommagetrennte SKU-Liste einer Zelle: bereinigt, ohne Doppelte, Reihenfolge bleibt."""
    gesehen: dict[str, None] = {}
    for teil in _text(roh).replace(";", ",").split(","):
        if teil.strip():
            gesehen.setdefault(teil.strip(), None)
    return list(gesehen)


def _ganzzahl(roh) -> int:
    """Klicks/Impressionen: ganze Zahl >= 0, auch „1.234“ (deutsch) oder 1234.0 aus Excel."""
    if isinstance(roh, bool):
        raise FormatFehler("keine ganze Zahl")
    if isinstance(roh, int):
        zahl = Decimal(roh)
    elif isinstance(roh, float):
        zahl = Decimal(str(roh))
    else:
        text = str(roh).strip().replace(" ", "")
        if "," in text:
            text = text.replace(".", "").replace(",", ".")
        elif text.count(".") >= 1 and all(len(t) == 3 for t in text.split(".")[1:]):
            text = text.replace(".", "")
        try:
            zahl = Decimal(text)
        except Exception:  # noqa: BLE001 - jede unlesbare Eingabe ist derselbe Fehler
            raise FormatFehler(f"„{roh}“ ist keine ganze Zahl") from None
    if zahl != zahl.to_integral_value():
        raise FormatFehler(f"„{roh}“ ist keine ganze Zahl")
    if zahl < 0:
        raise FormatFehler(f"„{roh}“ ist negativ")
    return int(zahl)


_MONAT = re.compile(r"^(\d{4})-(\d{1,2})$|^(\d{1,2})[/.](\d{4})$")


def monat_als_datum(roh) -> dt.date | None:
    """„2026-03“, „03/2026“ oder „03.2026“ (Monatsangabe des Standard-Eingangsformats) -> 1. des Monats.

    Alles andere (auch ein volles Datum) gibt None zurück und geht durch die normale Datumsprüfung."""
    m = _MONAT.match(_text(roh))
    if not m:
        return None
    jahr, monat = (int(m[1]), int(m[2])) if m[1] else (int(m[4]), int(m[3]))
    return dt.date(jahr, monat, 1) if 1 <= monat <= 12 else None


def pruefe_ads_tabelle(
    tabelle,
    zuordnung,
    kosten_basis=None,
    steuersatz: Decimal | None = None,
    item_zuordnungen=None,
    skus=None,
    monat=None,
    dateiwarnungen=(),
    zeilennummern=None,
) -> Pruefergebnis:
    """Prüft die Tabelle.

    `item_zuordnungen`: {(Plattform, Item-ID): SKU} (T-111). Ist es angegeben, bekommt eine
    Item-ID ohne Zuordnung eine Warnung („jetzt zuordnen“), blockiert aber nichts: die Kosten
    bleiben in der Kontrollsumme, die Übernahme bucht sie als „nicht zugeordnet“ (Abstimmung,
    Monatsabschluss); ohne Angabe wird nicht geprüft.
    `skus`: Menge der bekannten Artikelnummern. Nennt eine Zeile eine SKU, gilt sie als Zuordnung
    der Item-ID (ohne Item-ID: die SKU dient als Item-ID); die Zuordnung wird erst bei der
    Übernahme angelegt (werte["zuordnung_anlegen"]). Eine unbekannte SKU oder ein Widerspruch zu
    einer vorhandenen Zuordnung blockiert die Zeile. Eine Zeile mit `sku_liste` (mehrere SKUs
    einer Plattform-Artikelnummer, z. B. Otto) gilt als zugeordnet; die Verteilung auf die
    Varianten kommt aus den SKU-Listen (T-127).
    `monat` (erster Tag des angegebenen Kalendermonats, T-128): Zeilen mit Datum außerhalb
    bekommen eine Warnung. `dateiwarnungen`: Texte, die als Warnung für die ganze Datei gelten.
    `zeilennummern`: Zeile in der Datei je Zeile der Tabelle (1-basiert), wenn eine Vorlage
    Zeilen entfernt hat; Meldungen nennen dann die Zeile der Datei.
    """
    erg = Pruefergebnis()
    if not tabelle:
        erg.meldungen.append(
            Meldung(None, "", "", "Die Datei enthält keine Zeilen.", FEHLER, "struktur")
        )
        return erg
    kopf = [str(k).strip() for k in tabelle[0]]

    def struktur(spalte, ursache):
        erg.meldungen.append(Meldung(None, spalte, "", ursache, FEHLER, "struktur"))

    for feld in PFLICHTFELDER:
        spalte = zuordnung.get(feld)
        if spalte is None or spalte not in kopf:
            struktur(spalte or feld, f"Pflichtspalte für „{feld}“ fehlt in der Datei.")
    if kosten_basis not in ("netto", "brutto"):
        struktur(
            "kosten",
            "Es ist nicht festgelegt, ob die Kosten netto oder brutto sind.",
        )
    elif kosten_basis == "brutto" and steuersatz is None:
        struktur("kosten", "Für Brutto-Kosten fehlt der Steuersatz.")
    if erg.blockiert:
        return erg
    index = {f: kopf.index(sp) for f, sp in zuordnung.items() if sp in kopf}
    for text in dateiwarnungen:
        erg.meldungen.append(Meldung(None, "", "", text, WARNUNG, "datei"))

    gesehen: dict[tuple, int] = {}
    for i, roh in enumerate(tabelle[1:], start=1):
        nr = zeilennummern[i] if zeilennummern else i + 1
        zellen = list(roh) + [None] * (len(kopf) - len(roh))
        if all(_text(z) == "" for z in zellen):
            erg.meldungen.append(
                Meldung(nr, "", "", "Leerzeile übersprungen.", WARNUNG, "leerzeile")
            )
            erg.zeilen.append(
                {"zeile": nr, "status": "leer", "werte": {}, "meldungen": []}
            )
            continue
        werte: dict[str, object] = {}
        meld: list[Meldung] = []

        def melde(feld, wert, ursache, schwere, kategorie, meld=meld, nr=nr):
            meld.append(
                Meldung(
                    nr,
                    zuordnung.get(feld, feld),
                    _text(wert),
                    ursache,
                    schwere,
                    kategorie,
                )
            )

        def hole(feld, zellen=zellen):
            i = index.get(feld)
            return None if i is None else zellen[i]

        for feld in ("plattform", "kampagne"):
            wert = _text(hole(feld))
            if wert == "":
                melde(feld, "", "Pflichtfeld ist leer.", FEHLER, "pflichtfeld")
            else:
                werte[feld] = wert
        for feld in ("konto", "item_id", "sku"):
            werte[feld] = _text(hole(feld))
        if werte["sku"] and not werte["item_id"]:
            werte["item_id"] = werte[
                "sku"
            ]  # ohne Plattform-ID dient die SKU als Kennung
        sku_liste = _skus(hole("sku_liste"))
        if sku_liste:
            werte["sku_liste"] = ", ".join(sku_liste)

        datum_roh = hole("datum")
        if _text(datum_roh) == "":
            melde("datum", "", "Pflichtfeld ist leer.", FEHLER, "pflichtfeld")
        else:
            try:
                monatsangabe = monat_als_datum(datum_roh)
                if (
                    monatsangabe is not None
                ):  # Monatsangabe: Kostendatum ist der 1. des Monats
                    werte["datum"] = monatsangabe
                    tag = monatsangabe
                else:
                    g = parse_datum(datum_roh)
                    werte["datum"] = g.wert
                    tag = g.wert
                    for w in g.warnungen:
                        melde("datum", datum_roh, w, WARNUNG, "typ")
                if monat is not None and (tag.year, tag.month) != (
                    monat.year,
                    monat.month,
                ):
                    melde(
                        "datum",
                        datum_roh,
                        f"Das Datum liegt nicht im angegebenen Kalendermonat {monat:%Y-%m}.",
                        WARNUNG,
                        "typ",
                    )
            except FormatFehler as exc:
                melde(
                    "datum", datum_roh, f"Erwartet wird ein Datum: {exc}", FEHLER, "typ"
                )

        for feld in ("klicks", "impressionen"):
            roh_wert = hole(feld)
            if _text(roh_wert) == "":
                werte[feld] = 0
                continue
            try:
                werte[feld] = _ganzzahl(roh_wert)
            except FormatFehler as exc:
                melde(
                    feld,
                    roh_wert,
                    f"Erwartet wird eine ganze Zahl: {exc}",
                    FEHLER,
                    "typ",
                )

        for feld in ("conversion_wert", "plattform_umsatz", "plattform_roas"):
            roh_wert = hole(feld)
            if _text(roh_wert) == "":
                continue
            try:
                wert, warn = betrag_aus_zelle(roh_wert)
                werte[feld] = wert
                for w in warn:
                    melde(feld, roh_wert, w, WARNUNG, "typ")
            except FormatFehler as exc:
                melde(
                    feld,
                    roh_wert,
                    f"Erwartet wird eine Zahl: {exc}",
                    FEHLER,
                    "typ",
                )

        kosten_roh = hole("kosten")
        if _text(kosten_roh) == "":
            melde("kosten", "", "Pflichtfeld ist leer.", FEHLER, "pflichtfeld")
        else:
            try:
                betrag, warn = betrag_aus_zelle(kosten_roh)
                for w in warn:
                    melde("kosten", kosten_roh, w, WARNUNG, "typ")
                netto = nettoerloes(
                    Umsatz(
                        betrag,
                        Basis(kosten_basis),
                        steuersatz if kosten_basis == "brutto" else None,
                    )
                )
                if netto != runde(netto):
                    melde(
                        "kosten",
                        kosten_roh,
                        "Mehr als zwei Nachkommastellen: auf Cent gerundet.",
                        WARNUNG,
                        "typ",
                    )
                werte["kosten_datei"] = betrag
                werte["kosten"] = runde(netto)
                if netto < 0:
                    melde(
                        "kosten",
                        kosten_roh,
                        "Negative Kosten (Gutschrift oder Korrektur?); bitte prüfen.",
                        WARNUNG,
                        "typ",
                    )
            except FormatFehler as exc:
                melde(
                    "kosten",
                    kosten_roh,
                    f"Erwartet wird eine Zahl: {exc}",
                    FEHLER,
                    "typ",
                )

        item = werte.get("item_id")
        sku = werte.get("sku")
        sku_ok = bool(sku) and (skus is None or sku in skus)
        if sku and not sku_ok:
            melde(
                "sku",
                sku,
                "SKU ist keinem Artikel der Stammdaten zugeordnet.",
                FEHLER,
                "stammdaten",
            )
        if item_zuordnungen is not None and item and werte.get("plattform"):
            vorhanden = item_zuordnungen.get((werte["plattform"], item))
            if sku_ok:
                if vorhanden is None:
                    werte["artikel"] = sku
                    werte["zuordnung_anlegen"] = True
                elif vorhanden != sku:
                    melde(
                        "sku",
                        sku,
                        f"Widerspruch: {werte['plattform']} {item} ist schon {vorhanden} zugeordnet.",
                        FEHLER,
                        "stammdaten",
                    )
                else:
                    werte["artikel"] = vorhanden
            elif vorhanden is None:
                if not sku and not werte.get("sku_liste"):
                    melde(
                        "item_id",
                        item,
                        "Item-/Produkt-ID ist keiner SKU zugeordnet; jetzt zuordnen möglich. "
                        "Bis dahin wird die Zeile als „nicht zugeordnet“ gebucht.",
                        WARNUNG,
                        "stammdaten",
                    )
            else:
                werte["artikel"] = vorhanden
        if not any(m.schwere == FEHLER for m in meld):
            schluessel = tuple(werte.get(f) for f in SCHLUESSEL_FELDER)
            if schluessel in gesehen:
                melde(
                    "kampagne",
                    werte.get("kampagne", ""),
                    f"Doppelt: gleicher Tag, Plattform, Konto, Kampagne und Item wie in Zeile {gesehen[schluessel]}.",
                    WARNUNG,
                    "dublette",
                )
            else:
                gesehen[schluessel] = nr
        status = (
            FEHLER
            if any(m.schwere == FEHLER for m in meld)
            else WARNUNG
            if meld
            else "ok"
        )
        erg.zeilen.append(
            {"zeile": nr, "status": status, "werte": werte, "meldungen": meld}
        )
        erg.meldungen.extend(meld)
    return erg


def kontrollsummen_ads(werte_liste, info=None) -> dict[str, str | int]:
    """Kontrollsummen (Beträge als Strings): Kosten netto, Kosten laut Datei, Klicks, Impressionen."""
    netto = sum((w["kosten"] for w in werte_liste), NULL)
    datei = sum((w["kosten_datei"] for w in werte_liste), NULL)
    ignoriert = {
        k: int((info or {}).get(k, 0)) for k in ("zeilen_leer", "zeilen_ohne_kosten")
    }
    return ignoriert | {
        "summe_kosten": str(netto),
        "summe_kosten_datei": str(datei),
        "summe_klicks": sum(w["klicks"] for w in werte_liste),
        "summe_impressionen": sum(w["impressionen"] for w in werte_liste),
        "zeilen_gueltig": len(werte_liste),
        "erster_tag": str(min((w["datum"] for w in werte_liste), default="")),
        "letzter_tag": str(max((w["datum"] for w in werte_liste), default="")),
    }
