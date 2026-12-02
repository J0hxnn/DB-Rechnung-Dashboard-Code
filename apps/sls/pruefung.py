"""Prüfung je Zeile für SLS-Rechnungen (T-133), reine Logik ohne Datenbank.

Pflichtspalten: Historydatum, Belegnummer, Auftragsnummer (Schlüssel zu den Vorgängen),
Länderbezeichnung, Anz. Art., Gesamt. Optional: Versandart, Gewicht, Paketnummer, Pick, Pack, Pack weitere Art., Versandpreis
(fehlende Beträge zählen 0). Meldungen auf Deutsch mit Zeile, Spalte, Wert und Ursache wie bei
den anderen Importen. Gesamt aus der Datei zählt; weicht es von der Summe der Teilbeträge ab,
gibt es eine Warnung (in der Excel gilt Gesamt = Pick + Pack + Pack weitere + Versandpreis).
"""

import datetime as dt
from decimal import Decimal

from apps.imports.formate import FormatFehler, parse_datum
from apps.imports.pruefung import (
    FEHLER,
    WARNUNG,
    Meldung,
    Pruefergebnis,
    betrag_aus_zelle,
)

from .spalten import BETRAGSFELDER, PFLICHTFELDER

NULL = Decimal(0)
TOLERANZ = Decimal("0.005")


def _text(wert) -> str:
    if wert is None:
        return ""
    if isinstance(wert, float) and wert == int(wert):
        return str(int(wert))
    return str(wert).strip()


def _ganzzahl(roh) -> int:
    if isinstance(roh, bool):
        raise FormatFehler("keine ganze Zahl")
    try:
        zahl = Decimal(str(roh).strip().replace(",", "."))
    except Exception:  # noqa: BLE001 - jede unlesbare Eingabe ist derselbe Fehler
        raise FormatFehler(f"„{roh}“ ist keine ganze Zahl") from None
    if zahl != zahl.to_integral_value():
        raise FormatFehler(f"„{roh}“ ist keine ganze Zahl")
    return int(zahl)


def pruefe_sls_tabelle(tabelle, zuordnung) -> Pruefergebnis:
    erg = Pruefergebnis()
    if not tabelle:
        erg.meldungen.append(
            Meldung(None, "", "", "Die Datei enthält keine Zeilen.", FEHLER, "struktur")
        )
        return erg
    kopf = [str(k).strip() for k in tabelle[0]]
    for feld in PFLICHTFELDER:
        spalte = zuordnung.get(feld)
        if spalte is None or spalte not in kopf:
            erg.meldungen.append(
                Meldung(
                    None,
                    spalte or feld,
                    "",
                    f"Pflichtspalte für „{feld}“ fehlt in der Datei.",
                    FEHLER,
                    "struktur",
                )
            )
    if erg.blockiert:
        return erg
    index = {f: kopf.index(sp) for f, sp in zuordnung.items() if sp in kopf}
    gesehen: dict[tuple[str, str], int] = {}

    for nr, roh in enumerate(tabelle[1:], start=2):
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

        for feld in ("belegnummer", "auftragsnummer", "land"):
            wert = _text(hole(feld))
            if wert == "":
                melde(feld, "", "Pflichtfeld ist leer.", FEHLER, "pflichtfeld")
            else:
                werte[feld] = wert
        for feld in ("versandart", "paketnummer"):
            werte[feld] = _text(hole(feld))

        roh_datum = hole("historydatum")
        if _text(roh_datum) == "":
            melde("historydatum", "", "Pflichtfeld ist leer.", FEHLER, "pflichtfeld")
        else:
            try:
                g = parse_datum(roh_datum)
                werte["historydatum"] = g.wert
                for w in g.warnungen:
                    melde("historydatum", roh_datum, w, WARNUNG, "typ")
            except FormatFehler as exc:
                melde(
                    "historydatum",
                    roh_datum,
                    f"Erwartet wird ein Datum: {exc}",
                    FEHLER,
                    "typ",
                )

        roh_anz = hole("anzahl_artikel")
        if _text(roh_anz) == "":
            melde("anzahl_artikel", "", "Pflichtfeld ist leer.", FEHLER, "pflichtfeld")
        else:
            try:
                anzahl = _ganzzahl(roh_anz)
                if anzahl < 1:
                    melde(
                        "anzahl_artikel",
                        roh_anz,
                        "Die Anzahl Artikel muss mindestens 1 sein (Versandkosten je Artikel).",
                        FEHLER,
                        "typ",
                    )
                else:
                    werte["anzahl_artikel"] = anzahl
            except FormatFehler as exc:
                melde(
                    "anzahl_artikel",
                    roh_anz,
                    f"Erwartet wird eine ganze Zahl: {exc}",
                    FEHLER,
                    "typ",
                )

        roh_gewicht = hole("gewicht")
        if _text(roh_gewicht) != "":
            try:
                werte["gewicht"], _ = betrag_aus_zelle(roh_gewicht)
            except FormatFehler as exc:
                melde(
                    "gewicht",
                    roh_gewicht,
                    f"Erwartet wird eine Zahl: {exc}",
                    FEHLER,
                    "typ",
                )

        teile = NULL
        teile_vorhanden = False
        for feld in (*BETRAGSFELDER, "gesamt"):
            roh_betrag = hole(feld)
            if _text(roh_betrag) == "":
                if feld == "gesamt":
                    melde(feld, "", "Pflichtfeld ist leer.", FEHLER, "pflichtfeld")
                else:
                    werte[feld] = NULL
                continue
            try:
                betrag, warn = betrag_aus_zelle(roh_betrag)
            except FormatFehler as exc:
                melde(
                    feld, roh_betrag, f"Erwartet wird eine Zahl: {exc}", FEHLER, "typ"
                )
                continue
            for w in warn:
                melde(feld, roh_betrag, w, WARNUNG, "typ")
            if betrag < 0:
                melde(
                    feld,
                    roh_betrag,
                    "Negativer Betrag (Gutschrift oder Korrektur?); bitte prüfen.",
                    WARNUNG,
                    "typ",
                )
            werte[feld] = betrag
            if feld != "gesamt":
                teile += betrag
                teile_vorhanden = True
        gesamt = werte.get("gesamt")
        if (
            isinstance(gesamt, Decimal)
            and teile_vorhanden
            and abs(gesamt - teile) > TOLERANZ
        ):
            melde(
                "gesamt",
                gesamt,
                f"Gesamt {gesamt} weicht von Pick + Pack + Pack weitere + Versandpreis ({teile}) ab; "
                "Gesamt aus der Datei zählt.",
                WARNUNG,
                "abstimmung",
            )

        if not any(m.schwere == FEHLER for m in meld):
            schluessel = (str(werte["belegnummer"]), str(werte.get("paketnummer", "")))
            if schluessel in gesehen:
                schwer = FEHLER if schluessel[1] else WARNUNG
                melde(
                    "belegnummer",
                    werte["belegnummer"],
                    f"Doppelt: gleiche Belegnummer{' und Paketnummer' if schluessel[1] else ''} "
                    f"wie in Zeile {gesehen[schluessel]}.",
                    schwer,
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


def kontrollsummen_sls(werte_liste) -> dict[str, str | int]:
    """Kontrollsummen (Beträge als Strings): Gesamt, Versandpreis, Pick, Pack, Artikel, Zeitraum."""

    def summe(feld):
        return str(sum((w[feld] for w in werte_liste), NULL))

    return {
        "summe_gesamt": summe("gesamt"),
        "summe_versandpreis": summe("versandpreis"),
        "summe_pick": summe("pick"),
        "summe_pack": summe("pack"),
        "summe_pack_weitere": summe("pack_weitere"),
        "summe_artikel": sum(w["anzahl_artikel"] for w in werte_liste),
        "zeilen_gueltig": len(werte_liste),
        "erster_tag": str(min((w["historydatum"] for w in werte_liste), default="")),
        "letzter_tag": str(max((w["historydatum"] for w in werte_liste), default="")),
    }


def datum_aus_text(wert) -> dt.date:
    return wert if isinstance(wert, dt.date) else dt.date.fromisoformat(str(wert))
