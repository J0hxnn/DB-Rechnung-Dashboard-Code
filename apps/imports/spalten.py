"""Spaltenzuordnung mit Vorlagen je Quelle (T-062), reine Logik ohne Datenbank.

`schlage_zuordnung_vor` rät anhand der Spaltennamen (Synonyme, Groß/Klein,
Umlaute und Sonderzeichen egal). Die Zuordnung ist ein einfaches Dict
{Zielfeld: Spaltenname} und damit änderbar. Eine `Vorlage` merkt sich die
Spaltenkopf-Signatur einer Quelle; ein zweiter Upload derselben Struktur
wird damit ohne erneute Zuordnung erkannt.
"""

import re
import unicodedata
from dataclasses import dataclass

ZIELFELDER = (
    "bestellnummer",
    "position",
    "belegzeit",
    "kanal",
    "artikel",
    "kostenart",
    "betrag",
    "basis",
    "steuersatz",
    "menge",
)

_SYNONYME = {
    "bestellnummer": (
        "bestellnummer",
        "bestellnr",
        "bestellung",
        "belegnummer",
        "belegnr",
        "auftragsnummer",
        "ordernumber",
        "orderid",
        "order",
    ),
    "position": ("position", "pos", "positionsnummer", "posnr"),
    "belegzeit": (
        "belegzeit",
        "belegdatum",
        "datum",
        "bestelldatum",
        "rechnungsdatum",
        "zeitpunkt",
        "date",
        "orderdate",
    ),
    "kanal": ("kanal", "verkaufskanal", "shop", "marktplatz", "channel"),
    "artikel": (
        "artikel",
        "artikelnummer",
        "artikelnr",
        "sku",
        "produkt",
        "produktnummer",
        "item",
    ),
    "kostenart": (
        "kostenart",
        "kostenkategorie",
        "gebuehrenart",
        "kategorie",
        "kosten",
    ),
    "betrag": (
        "betrag",
        "umsatz",
        "nettoumsatz",
        "nettobetrag",
        "summe",
        "wert",
        "amount",
        "gesamt",
        "preis",
    ),
    "basis": ("basis", "netto/brutto", "nettobrutto", "betragsart"),
    "steuersatz": (
        "steuersatz",
        "mwst",
        "mwstsatz",
        "ust",
        "ustsatz",
        "steuer",
        "vat",
        "taxrate",
    ),
    "menge": ("menge", "anzahl", "stueck", "stk", "quantity", "qty"),
}


def normalisiere(name):
    """'Größe (in cm)' -> 'groesseincm': klein, ohne Umlaute/Sonderzeichen."""
    text = str(name).strip().lower()
    for alt, neu in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(alt, neu)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(z for z in text if not unicodedata.combining(z))
    return re.sub(r"[^a-z0-9/]", "", text)


def schlage_zuordnung_vor(spaltennamen, felder=None, synonyme=None):
    """Liefert {Zielfeld: Spaltenname}. Jede Spalte wird höchstens einmal vergeben.

    `felder`/`synonyme` wählen das Profil (Standard: Bestellungen und Kosten; Ads: apps/ads).
    """
    felder = ZIELFELDER if felder is None else felder
    synonyme = _SYNONYME if synonyme is None else synonyme
    norm = {name: normalisiere(name) for name in spaltennamen}
    zuordnung, belegt = {}, set()
    # Erst exakte Synonym-Treffer, in Reihenfolge der Synonymliste (spezifisch zuerst).
    for feld in felder:
        for syn in synonyme[feld]:
            treffer = next(
                (n for n, k in norm.items() if k == syn and n not in belegt), None
            )
            if treffer is not None:
                zuordnung[feld] = treffer
                belegt.add(treffer)
                break
    return zuordnung


def unzugeordnete_spalten(spaltennamen, zuordnung):
    belegt = set(zuordnung.values())
    return [n for n in spaltennamen if n not in belegt]


def signatur(spaltennamen):
    """Reihenfolge- und schreibweisenunabhängige Kennung einer Spaltenstruktur."""
    return frozenset(normalisiere(n) for n in spaltennamen if str(n).strip())


@dataclass(frozen=True)
class Vorlage:
    quelle: str  # z. B. "Avocado Store"
    spalten: frozenset  # Signatur der Spaltenköpfe
    zuordnung: tuple  # ((Zielfeld, Spaltenname), ...), hashbar
    basis: str = ""  # "netto" | "brutto" | "" (aus Spalte)

    @classmethod
    def erstelle(cls, quelle, spaltennamen, zuordnung, basis=""):
        return cls(
            quelle, signatur(spaltennamen), tuple(sorted(zuordnung.items())), basis
        )

    def zuordnung_dict(self):
        return dict(self.zuordnung)


def erkenne_vorlage(spaltennamen, vorlagen, quelle=None):
    """Passende Vorlage für diese Spaltenköpfe, sonst None.

    Passt, wenn die Signatur identisch ist (gleiche Spalten, beliebige Reihenfolge).
    Mit `quelle` werden nur Vorlagen dieser Quelle betrachtet.
    """
    sig = signatur(spaltennamen)
    for v in vorlagen:
        if (quelle is None or v.quelle == quelle) and v.spalten == sig:
            return v
    return None


def uebertrage_zuordnung(vorlage, spaltennamen):
    """Vorlagen-Zuordnung auf die aktuellen Spaltenköpfe übertragen (Schreibweise darf abweichen)."""
    norm_zu_name = {normalisiere(n): n for n in spaltennamen}
    ergebnis = {}
    for feld, alt in vorlage.zuordnung:
        name = norm_zu_name.get(normalisiere(alt))
        if name is not None:
            ergebnis[feld] = name
    return ergebnis
