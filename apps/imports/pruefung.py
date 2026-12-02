"""Prüfung je Zeile mit verständlichen Meldungen (T-063), reine Logik.

Eingabe ist die Tabelle (erste Zeile = Spaltenköpfe, wie aus CSV/xlsx gelesen),
die Zuordnung {Zielfeld: Spaltenname} und der Stammdatenbestand. Jede Meldung
nennt Zeile, Spalte, Wert und Ursache auf Deutsch. Zeilennummern entsprechen
der Quelldatei (Kopfzeile = Zeile 1).
"""

from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from io import BytesIO

from openpyxl import Workbook

from .formate import FormatFehler, parse_betrag, parse_datum

FEHLER, WARNUNG = "fehler", "warnung"
PFLICHTFELDER = ("belegzeit", "betrag")
STAMMDATENFELDER = {"artikel": "Artikel", "kanal": "Kanal", "kostenart": "Kostenart"}
DUBLETTEN_SCHLUESSEL = (
    "bestellnummer",
    "position",
    "artikel",
    "kostenart",
    "belegzeit",
    "betrag",
)


@dataclass(frozen=True)
class Meldung:
    zeile: int | None  # None = betrifft die ganze Datei
    spalte: str
    wert: str
    ursache: str
    schwere: str  # FEHLER | WARNUNG
    kategorie: str  # struktur|pflichtfeld|typ|stammdaten|dublette|leerzeile
    anlegbar: str | None = None  # z. B. "artikel": „jetzt anlegen“ möglich

    @property
    def text(self):
        ort = "Datei" if self.zeile is None else f"Zeile {self.zeile}"
        wert = f", Wert „{self.wert}“" if self.wert != "" else ""
        return f"{ort}, Spalte „{self.spalte}“{wert}: {self.ursache}"


@dataclass
class Pruefergebnis:
    zeilen: list = field(default_factory=list)  # [{zeile, status, werte, meldungen}]
    meldungen: list = field(default_factory=list)
    anzulegen: dict = field(default_factory=dict)  # {"artikel": {"A-1", ...}}

    def anzahl(self, status):
        return sum(1 for z in self.zeilen if z["status"] == status)

    @property
    def blockiert(self):
        """Fehler (Pflichtfeld, Typ, Stammdaten, Struktur) blockieren die Übernahme."""
        return any(m.schwere == FEHLER for m in self.meldungen)

    def gruppen(self):
        """Fehler gruppiert und gezählt: [((kategorie, spalte, ursache), anzahl), ...]."""
        zaehler = Counter(
            (m.kategorie, m.spalte, m.ursache.split(":")[0]) for m in self.meldungen
        )
        return zaehler.most_common()


def _text(wert):
    return "" if wert is None else str(wert).strip()


def betrag_aus_zelle(roh):
    """Float-Zellen aus openpyxl: Decimal(str(wert)); Text über parse_betrag."""
    if isinstance(roh, float):
        try:
            return Decimal(str(roh)), ()
        except InvalidOperation:
            raise FormatFehler("kein gültiger Betrag") from None
    g = parse_betrag(roh)
    return g.wert, g.warnungen


def pruefe_tabelle(
    tabelle,
    zuordnung,
    stammdaten=None,
    pflichtfelder=PFLICHTFELDER,
    standard_basis=None,
):
    """Prüft die Tabelle. `stammdaten`: {"artikel": {...}, "kanal": {...}, "kostenart": {...}}.

    `standard_basis` ("netto"/"brutto") kommt aus der Vorlage der Quelle. Die Basis
    steht in der Spalte „Basis“ oder in der Vorlage; fehlt beides, ist das ein
    blockierender Fehler (kein stiller Standard).

    Ist für ein Stammdatenfeld kein Bestand übergeben, wird es nicht geprüft.
    """
    stammdaten = stammdaten or {}
    erg = Pruefergebnis()
    if not tabelle:
        erg.meldungen.append(
            Meldung(None, "", "", "Die Datei enthält keine Zeilen.", FEHLER, "struktur")
        )
        return erg
    kopf = [_text(k) for k in tabelle[0]]

    for feld in pflichtfelder:
        spalte = zuordnung.get(feld)
        if spalte is None or spalte not in kopf:
            erg.meldungen.append(
                Meldung(
                    None,
                    feld if spalte is None else spalte,
                    "",
                    f"Pflichtspalte für „{feld}“ fehlt in der Datei.",
                    FEHLER,
                    "struktur",
                )
            )
    basis_spalte = zuordnung.get("basis")
    if (basis_spalte is None or basis_spalte not in kopf) and standard_basis not in (
        "netto",
        "brutto",
    ):
        erg.meldungen.append(
            Meldung(
                None,
                "basis",
                "",
                "Die Basis (netto/brutto) fehlt: weder Spalte „Basis“ noch Vorlage der Quelle legen sie fest.",
                FEHLER,
                "struktur",
            )
        )
    if erg.blockiert:
        return erg
    index = {
        feld: kopf.index(spalte) for feld, spalte in zuordnung.items() if spalte in kopf
    }

    gesehen = {}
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
        werte, meld = {}, []

        def hole(feld, zellen=zellen):
            i = index.get(feld)
            return None if i is None else zellen[i]

        def melde(
            feld, wert, ursache, schwere, kategorie, anlegbar=None, meld=meld, nr=nr
        ):
            meld.append(
                Meldung(
                    nr,
                    zuordnung.get(feld, feld),
                    _text(wert),
                    ursache,
                    schwere,
                    kategorie,
                    anlegbar,
                )
            )

        for feld in index:
            wert = hole(feld)
            if feld == "basis" and _text(wert) == "" and standard_basis:
                continue  # Basis kommt aus der Vorlage
            if (feld in pflichtfelder or feld == "basis") and _text(wert) == "":
                melde(feld, wert, "Pflichtfeld ist leer.", FEHLER, "pflichtfeld")
                continue
            if _text(wert) == "":
                continue
            try:
                if feld in ("betrag", "menge"):
                    werte[feld], warn = betrag_aus_zelle(wert)
                    for w in warn:
                        melde(feld, wert, w, WARNUNG, "typ")
                elif feld == "belegzeit":
                    g = parse_datum(wert)
                    werte[feld] = g.wert
                    for w in g.warnungen:
                        melde(feld, wert, w, WARNUNG, "typ")
                elif feld == "steuersatz":
                    satz, warn = betrag_aus_zelle(_text(wert).removesuffix("%"))
                    werte[feld] = (
                        satz / 100 if (satz > 1 or "%" in _text(wert)) else satz
                    )
                    for w in warn:
                        melde(feld, wert, w, WARNUNG, "typ")
                elif feld == "basis":
                    basis = _text(wert).lower()
                    if basis not in ("netto", "brutto"):
                        raise FormatFehler("erlaubt sind „netto“ und „brutto“")
                    werte[feld] = basis
                else:
                    werte[feld] = _text(wert)
            except FormatFehler as exc:
                erwartet = (
                    "eine Zahl"
                    if feld in ("betrag", "menge", "steuersatz")
                    else "netto oder brutto"
                    if feld == "basis"
                    else "ein Datum"
                )
                melde(
                    feld,
                    wert,
                    f"Erwartet wird {erwartet}: {exc}",
                    FEHLER,
                    "typ",
                )

        for feld, bezeichnung in STAMMDATENFELDER.items():
            bestand = stammdaten.get(feld)
            wert = werte.get(feld)
            if bestand is not None and wert and wert not in bestand:
                melde(
                    feld,
                    wert,
                    f"{bezeichnung} ist unbekannt; jetzt anlegen möglich.",
                    FEHLER,
                    "stammdaten",
                    anlegbar=feld,
                )
                erg.anzulegen.setdefault(feld, set()).add(wert)

        if not any(m.schwere == FEHLER for m in meld):
            schluessel = tuple(werte.get(f) for f in DUBLETTEN_SCHLUESSEL)
            if any(s is not None for s in schluessel[:4]):
                if schluessel in gesehen:
                    melde(
                        "bestellnummer",
                        werte.get("bestellnummer", ""),
                        f"Doppelt: gleicher Datensatz wie in Zeile {gesehen[schluessel]}.",
                        WARNUNG,
                        "dublette",
                    )
                else:
                    gesehen[schluessel] = nr

        if (
            standard_basis
            and "basis" not in werte
            and not any(m.schwere == FEHLER for m in meld)
        ):
            werte["basis"] = standard_basis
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


_FORMEL_ANFANG = ("=", "+", "-", "@", "\t", "\r", "\n", "＝", "＋", "－", "＠")


def _zelle(wert):
    """Text, der wie eine Formel beginnt, bekommt einen Apostroph davor (Formel-Einschleusung).

    Werte stammen aus Importdateien und sind nicht vertrauenswürdig: Excel würde sie sonst
    beim Öffnen der Fehlerliste als Formel ausführen. Zahlen und None bleiben unverändert.
    """
    if isinstance(wert, str) and wert.startswith(_FORMEL_ANFANG):
        return "'" + wert
    return wert


def fehlerliste_xlsx(ergebnis):
    """Fehlerliste als Excel-Datei (Bytes): Blatt „Meldungen“ und „Zusammenfassung“."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Meldungen"
    ws.append(["Zeile", "Spalte", "Wert", "Schwere", "Kategorie", "Meldung"])
    for m in ergebnis.meldungen:
        ws.append(
            [
                _zelle(w)
                for w in (m.zeile, m.spalte, m.wert, m.schwere, m.kategorie, m.text)
            ]
        )
    zs = wb.create_sheet("Zusammenfassung")
    zs.append(["Kategorie", "Spalte", "Ursache", "Anzahl"])
    for (kategorie, spalte, ursache), anzahl in ergebnis.gruppen():
        zs.append([_zelle(w) for w in (kategorie, spalte, ursache, anzahl)])
    puffer = BytesIO()
    wb.save(puffer)
    return puffer.getvalue()
