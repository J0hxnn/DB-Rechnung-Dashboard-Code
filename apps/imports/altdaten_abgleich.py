"""Abgleich der geladenen Altdaten gegen die Excel (T-058, T-105).

Die Excel-Arbeitsmappe rechnet im Blatt „Vorgänge“ je Zeile selbst: B2C/B2B, MP (Marktplatz), Monat,
Jahr, SUMME (Einzelpreis × Liefermenge, brutto), MENGE_Liefer. „Überblick“ und „PIVOT“ zählen nur
die B2C-Kanäle (MP: AY, Shopify, AVO, LIM, OTT, GAL, BOL; PIVOT mit Filter B2C und „Ist Gesperrt“
leer). Verglichen wird je Kalendermonat und Kanal:

  Umsatz brutto  Excel Σ SUMME            gegen Plattform Σ Betrag der Vorgänge
  Liefermenge    Excel Σ MENGE_Liefer      gegen Plattform Σ Menge der Vorgänge (ohne Artikel 1000)
  Zeilen         Anzahl Vorgangszeilen     gegen Anzahl Datenzeilen (ohne Retouren)

Der Monat ist der Monat des Lieferdatums, wie ihn die Plattform bucht. Die Spalte „Monat“ der Excel
weicht bei wenigen Zeilen davon ab (Tag und Monat vertauscht?); diese Zeilen werden einzeln gezählt
und als Erklärung ausgewiesen, nicht stillschweigend ausgeglichen. Zusätzlich: die Retouren je Monat
(Blatt „Retouren“) und eine Gegenprobe von „Überblick“ (Σ DB € je Marktplatz) gegen die Spalte „DB €“.
Es wird nur gelesen; nichts wird geschrieben.
"""

import datetime as dt
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from .formate import FormatFehler, parse_datum
from .lesen import lese_xlsx
from .spalten import normalisiere

NULL = Decimal(0)
CENT = Decimal("0.01")
KANAL_NACH_MP = {
    "AVO": "Avocado Store",
    "Shopify": "Shopify",
    "AY": "About You",
    "LIM": "Limango",
    "OTT": "Otto",
    "GAL": "Galeria",
    "BOL": "Bol",
}
ARTIKEL_VERSAND = "1000"
Zelle = tuple[int, int, str]  # (Jahr, Monat, Kanal)


@dataclass
class Summen:
    umsatz: Decimal = NULL
    menge: Decimal = NULL
    zeilen: int = 0

    def addiere(self, umsatz: Decimal, menge: Decimal) -> None:
        self.umsatz += umsatz
        self.menge += menge
        self.zeilen += 1


@dataclass(frozen=True)
class ExcelZeile:
    kanal: str  # Kanalname der Plattform (aus MP)
    tag: dt.date | None
    excel_monat: (
        tuple[int, int] | None
    )  # (Jahr, Monat) laut Spalten Jahr und Monat der Excel
    summe: Decimal
    liefermenge: Decimal
    artikel: str
    db: Decimal


def _dec(wert: object) -> Decimal:
    if wert is None or wert == "":
        return NULL
    if isinstance(wert, bool):
        return NULL
    if isinstance(wert, int | float):
        return Decimal(repr(wert))
    try:
        return Decimal(str(wert).replace(",", "."))
    except ArithmeticError:
        return NULL


def _tag(wert: object) -> dt.date | None:
    if wert is None or wert == "":
        return None
    if isinstance(wert, dt.datetime):
        return wert.date()
    if isinstance(wert, dt.date):
        return wert
    try:
        return parse_datum(wert).wert
    except FormatFehler:
        return None


def _text(wert: object) -> str:
    if wert is None:
        return ""
    if isinstance(wert, float) and wert.is_integer():
        return str(int(wert))
    return str(wert).strip()


def lese_excel_vorgaenge(pfad: Path) -> list[ExcelZeile]:
    """B2C-Zeilen (MP in den sieben Kanälen) des Blatts „Vorgänge“ mit den Rechenwerten der Excel."""
    tabelle = lese_xlsx(pfad, "Vorgänge")
    ix: dict[str, int] = {}
    for i, k in enumerate(tabelle[0]):
        ix.setdefault(normalisiere(k), i)
    pflicht = {"mp", "summe", "liefermenge", "lieferdatum", "artikelnummer"}
    if not pflicht <= ix.keys():
        raise ValueError(
            f"{Path(pfad).name}: Spalten fehlen: {', '.join(sorted(pflicht - ix.keys()))}"
        )

    def hole(z: tuple, name: str) -> object:
        i = ix.get(name)
        return z[i] if i is not None and i < len(z) else None

    zeilen = []
    for z in tabelle[1:]:
        kanal = KANAL_NACH_MP.get(_text(hole(z, "mp")))
        if kanal is None:
            continue  # B2B, VO und Zeilen ohne MP zählt die Excel in Überblick und PIVOT nicht
        jahr, monat = hole(z, "jahr"), hole(z, "monat")
        try:
            excel_monat = (int(jahr), int(monat))  # type: ignore[call-overload]
        except TypeError, ValueError:
            excel_monat = None
        zeilen.append(
            ExcelZeile(
                kanal,
                _tag(hole(z, "lieferdatum")),
                excel_monat,
                _dec(hole(z, "summe")),
                _dec(hole(z, "liefermenge")),
                _text(hole(z, "artikelnummer")),
                _dec(hole(z, "db")),
            )
        )
    return zeilen


def excel_summen(zeilen: list[ExcelZeile]) -> dict[Zelle, Summen]:
    """Σ je (Jahr, Monat des Lieferdatums, Kanal); Artikel 1000 (Versand) zählt wie in der Excel nicht in die Menge."""
    ergebnis: dict[Zelle, Summen] = defaultdict(Summen)
    for z in zeilen:
        if z.tag is None:
            continue
        menge = NULL if z.artikel == ARTIKEL_VERSAND else z.liefermenge
        ergebnis[(z.tag.year, z.tag.month, z.kanal)].addiere(z.summe, menge)
    return dict(ergebnis)


def plattform_summen() -> dict[Zelle, Summen]:
    """Σ je (Jahr, Monat der Belegzeit, Kanal) aus den übernommenen Datenzeilen ohne Retouren."""
    from django.utils import timezone

    from .models import Datenzeile, Import

    ergebnis: dict[Zelle, Summen] = defaultdict(Summen)
    zeilen = (
        Datenzeile.objects.filter(import_lauf__status=Import.Status.UEBERNOMMEN)
        .exclude(position__startswith="RET")
        .select_related("kanal")
        .only("belegzeit", "betrag", "menge", "kanal__name")
    )
    for z in zeilen.iterator(chunk_size=5000):
        tag = timezone.localtime(z.belegzeit).date()
        ergebnis[(tag.year, tag.month, z.kanal.name)].addiere(z.betrag, z.menge or NULL)
    return dict(ergebnis)


@dataclass(frozen=True)
class Abweichung:
    zelle: Zelle
    feld: str  # umsatz | menge | zeilen
    excel: Decimal
    plattform: Decimal

    @property
    def differenz(self) -> Decimal:
        return self.plattform - self.excel


@dataclass
class AbgleichErgebnis:
    verglichen: int = 0  # verglichene Zahlen (Zellen × Felder)
    abweichungen: list[Abweichung] = field(default_factory=list)
    monatsabweichung_zeilen: int = (
        0  # Zeilen, deren Excel-Monat vom Lieferdatum abweicht
    )
    monatsabweichung_umsatz: Decimal = NULL
    monatsabweichung_je_paar: Counter = field(
        default_factory=Counter
    )  # (Lieferdatum-Monat, Excel-Monat) -> Zeilen
    zellen: list[tuple[Zelle, Summen, Summen]] = field(
        default_factory=list
    )  # (Zelle, Excel, Plattform)
    ueberblick: dict[str, tuple[Decimal, Decimal]] = field(
        default_factory=dict
    )  # Kanal -> (Überblick, Σ DB €)

    @property
    def ok(self) -> bool:
        return not self.abweichungen


def vergleiche(
    excel: dict[Zelle, Summen], plattform: dict[Zelle, Summen]
) -> AbgleichErgebnis:
    """Vergleicht jede Zelle (Monat × Kanal): Umsatz auf den Cent gerundet, Menge und Zeilen exakt."""
    erg = AbgleichErgebnis()
    for zelle in sorted(set(excel) | set(plattform)):
        e, p = excel.get(zelle, Summen()), plattform.get(zelle, Summen())
        erg.zellen.append((zelle, e, p))
        for feld, x, y in (
            ("umsatz", e.umsatz.quantize(CENT), p.umsatz.quantize(CENT)),
            ("menge", e.menge, p.menge),
            ("zeilen", Decimal(e.zeilen), Decimal(p.zeilen)),
        ):
            erg.verglichen += 1
            if x != y:
                erg.abweichungen.append(Abweichung(zelle, feld, x, y))
    return erg


def monatsabweichungen(zeilen: list[ExcelZeile], erg: AbgleichErgebnis) -> None:
    """Zeilen, bei denen die Excel-Spalten Jahr/Monat nicht zum Lieferdatum passen (Erklärungsbedarf)."""
    for z in zeilen:
        if z.tag is None or z.excel_monat is None:
            continue
        if z.excel_monat != (z.tag.year, z.tag.month):
            erg.monatsabweichung_zeilen += 1
            erg.monatsabweichung_umsatz += z.summe
            erg.monatsabweichung_je_paar[
                ((z.tag.year, z.tag.month), z.excel_monat)
            ] += 1


def retouren_summen_excel(pfad: Path) -> dict[tuple[int, int], tuple[int, Decimal]]:
    """Blatt „Retouren“: je (Jahr, Monat) Zeilen und Σ Menge."""
    tabelle = lese_xlsx(pfad, "Retouren")
    ix: dict[str, int] = {}
    for i, k in enumerate(tabelle[0]):
        ix.setdefault(normalisiere(k), i)
    ergebnis: dict[tuple[int, int], list] = defaultdict(lambda: [0, NULL])
    for z in tabelle[1:]:
        tag = _tag(z[ix["datum"]]) if "datum" in ix and ix["datum"] < len(z) else None
        if tag is None:
            continue
        menge = _dec(z[ix["menge"]]) if "menge" in ix and ix["menge"] < len(z) else NULL
        ergebnis[(tag.year, tag.month)][0] += 1
        ergebnis[(tag.year, tag.month)][1] += abs(menge)
    return {k: (v[0], v[1]) for k, v in ergebnis.items()}


def retouren_summen_plattform() -> dict[tuple[int, int], tuple[int, Decimal]]:
    from django.utils import timezone

    from .models import Datenzeile, Import

    ergebnis: dict[tuple[int, int], list] = defaultdict(lambda: [0, NULL])
    for z in Datenzeile.objects.filter(
        import_lauf__status=Import.Status.UEBERNOMMEN, position__startswith="RET"
    ).only("belegzeit", "menge"):
        tag = timezone.localtime(z.belegzeit).date()
        ergebnis[(tag.year, tag.month)][0] += 1
        ergebnis[(tag.year, tag.month)][1] += abs(z.menge or NULL)
    return {k: (v[0], v[1]) for k, v in ergebnis.items()}


def ueberblick_gegenprobe(
    pfad: Path, zeilen: list[ExcelZeile]
) -> dict[str, tuple[Decimal, Decimal]]:
    """Überblick (Σ DB € je Marktplatz, Zeilen 3–9, gespeicherte Werte) gegen Σ der Spalte „DB €“."""
    tabelle = lese_xlsx(pfad, "Überblick")
    mp_nach_kanal = {mp: k for mp, k in KANAL_NACH_MP.items()}
    # Zeile 1 enthält die Länder (Spalten C ..), Spalte B den Marktplatz (AY, Shopify, ...)
    ergebnis: dict[str, tuple[Decimal, Decimal]] = {}
    for z in tabelle[2:9]:
        mp = _text(z[1]) if len(z) > 1 else ""
        if mp not in mp_nach_kanal:
            continue
        kanal = mp_nach_kanal[mp]
        ueber = sum((_dec(w) for w in z[2:] if isinstance(w, int | float)), NULL)
        eigene = sum((x.db for x in zeilen if x.kanal == kanal), NULL)
        ergebnis[kanal] = (ueber, eigene)
    return ergebnis


def bericht(erg: AbgleichErgebnis, retouren: tuple[dict, dict] | None = None) -> str:
    """Lesbarer Bericht je Monat und Kanal: Excel, Plattform, Differenz."""
    zeilen = ["Abgleich Altdaten gegen die Excel (je Monat und Kanal)"]
    zeilen.append(
        f"  verglichen: {erg.verglichen} Zahlen in {len(erg.zellen)} Zellen, "
        f"{len(erg.abweichungen)} Abweichung(en)"
    )
    zeilen.append("")
    zeilen.append(
        f"{'Monat':8} {'Kanal':14} {'Umsatz Excel':>14} {'Umsatz Plattf.':>14} {'Diff':>9} {'Menge Ex.':>10} {'Menge Pl.':>10} {'Zeilen Ex.':>10} {'Zeilen Pl.':>10}"
    )
    for (jahr, monat, kanal), e, p in erg.zellen:
        diff = p.umsatz.quantize(CENT) - e.umsatz.quantize(CENT)
        zeilen.append(
            f"{jahr}-{monat:02d}  {kanal:14} {format(e.umsatz.quantize(CENT), ',.2f'):>14} "
            f"{format(p.umsatz.quantize(CENT), ',.2f'):>14} {format(diff, ',.2f'):>9} {format(e.menge, 'f'):>10} "
            f"{format(p.menge, 'f'):>10} {e.zeilen:>10} {p.zeilen:>10}"
            + (
                "   <-- Abweichung"
                if any(a.zelle == (jahr, monat, kanal) for a in erg.abweichungen)
                else ""
            )
        )
    if erg.abweichungen:
        zeilen.append("")
        zeilen.append("Abweichungen:")
        for a in erg.abweichungen:
            j, m, k = a.zelle
            zeilen.append(
                f"  {j}-{m:02d} {k} {a.feld}: Excel {a.excel}, Plattform {a.plattform}, Differenz {a.differenz:+}"
            )
    zeilen.append("")
    zeilen.append(
        f"Excel-Spalte „Monat“ passt bei {erg.monatsabweichung_zeilen} Zeilen nicht zum Lieferdatum "
        f"(Σ SUMME {format(erg.monatsabweichung_umsatz, ',.2f')}). Die Plattform bucht nach Lieferdatum."
    )
    for (soll, ist), n in sorted(erg.monatsabweichung_je_paar.items()):
        zeilen.append(
            f"  Lieferdatum {soll[0]}-{soll[1]:02d}, Excel-Monat {ist[0]}-{ist[1]:02d}: {n} Zeilen"
        )
    if erg.ueberblick:
        zeilen.append("")
        zeilen.append(
            "Gegenprobe Überblick (Σ DB € je Marktplatz) gegen Σ Spalte „DB €“ im Blatt Vorgänge"
        )
        for kanal, (ueber, eigene) in sorted(erg.ueberblick.items()):
            zeilen.append(
                f"  {kanal:14} Überblick {format(ueber, ',.2f'):>12}  Σ DB € {format(eigene, ',.2f'):>12}  "
                f"Differenz {format(ueber - eigene, ',.2f')}"
            )
    if retouren is not None:
        excel_r, plattform_r = retouren
        zeilen.append("")
        zeilen.append("Retouren je Monat (Blatt Retouren): Zeilen und Σ Menge")
        for monat in sorted(set(excel_r) | set(plattform_r)):
            e = excel_r.get(monat, (0, NULL))
            p = plattform_r.get(monat, (0, NULL))
            marke = "" if e == p else "   <-- Abweichung"
            zeilen.append(
                f"  {monat[0]}-{monat[1]:02d}  Excel {e[0]:>5} / {format(e[1], 'f'):>6}  Plattform {p[0]:>5} / {format(p[1], 'f'):>6}{marke}"
            )
    return "\n".join(zeilen)
