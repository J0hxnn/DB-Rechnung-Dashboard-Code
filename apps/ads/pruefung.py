"""Prüfung je Zeile für Ads-Berichte (T-110), reine Logik ohne Datenbank.

Pflichtspalten sind Datum, Plattform, Kampagne und Kosten; Konto, Item-/Produkt-ID, Klicks,
Impressionen und Conversion-Wert sind optional. Die Kosten gehören netto in die Auswertung
(USt auf Ads ist Vorsteuer): Der Nutzer legt beim Import fest, ob die Datei netto oder brutto
rechnet; bei brutto rechnet calc.netto mit dem angegebenen Steuersatz auf netto um.
Meldungen auf Deutsch mit Zeile, Spalte, Wert und Ursache wie bei den Bestellimporten.
"""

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


def pruefe_ads_tabelle(
    tabelle,
    zuordnung,
    kosten_basis=None,
    steuersatz: Decimal | None = None,
    item_zuordnungen=None,
    monat=None,
    dateiwarnungen=(),
    zeilennummern=None,
) -> Pruefergebnis:
    """Prüft die Tabelle.

    `item_zuordnungen`: {(Plattform, Item-ID): SKU} (T-111). Ist es angegeben, bekommt eine
    Item-ID ohne Zuordnung eine Warnung („jetzt zuordnen“), blockiert aber nichts: die Kosten
    bleiben in der Kontrollsumme, die Übernahme bucht sie als „nicht zugeordnet“ (Abstimmung,
    Monatsabschluss); ohne Angabe wird nicht geprüft.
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
        for feld in ("konto", "item_id"):
            werte[feld] = _text(hole(feld))
        skus = _skus(hole("skus"))
        if skus:
            werte["skus"] = ", ".join(skus)

        datum_roh = hole("datum")
        if _text(datum_roh) == "":
            melde("datum", "", "Pflichtfeld ist leer.", FEHLER, "pflichtfeld")
        else:
            try:
                g = parse_datum(datum_roh)
                werte["datum"] = g.wert
                for w in g.warnungen:
                    melde("datum", datum_roh, w, WARNUNG, "typ")
                if monat is not None and (g.wert.year, g.wert.month) != (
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

        cv = hole("conversion_wert")
        if _text(cv) != "":
            try:
                wert, warn = betrag_aus_zelle(cv)
                werte["conversion_wert"] = wert
                for w in warn:
                    melde("conversion_wert", cv, w, WARNUNG, "typ")
            except FormatFehler as exc:
                melde(
                    "conversion_wert",
                    cv,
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
        if item_zuordnungen is not None and item and werte.get("plattform"):
            sku = item_zuordnungen.get((werte["plattform"], item))
            if sku is None and werte.get("skus"):
                pass  # Item-ID gilt über die SKU-Liste der Datei als zugeordnet (Verteilung: T-127)
            elif sku is None:
                melde(
                    "item_id",
                    item,
                    "Item-/Produkt-ID ist keiner SKU zugeordnet; jetzt zuordnen möglich. "
                    "Bis dahin wird die Zeile als „nicht zugeordnet“ gebucht.",
                    WARNUNG,
                    "stammdaten",
                )
            else:
                werte["artikel"] = sku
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
