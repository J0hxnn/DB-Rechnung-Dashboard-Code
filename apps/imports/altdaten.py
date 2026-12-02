"""Altdaten laden (T-105): die WaWi-Blätter „Vorgänge“ und „Retouren“ aus den Excel-Arbeitsmappen.

Ablauf (Logik hier, Befehl in management/commands/altdaten_laden.py):
1. Jede Arbeitsmappe wird gelesen; die beiden Blätter laufen durch die WaWi-Vorlage
   (apps/imports/wawi.py) zur Standardtabelle (Zeile für Zeile, 9 Spalten).
2. Mehrere Dateien werden ohne Doppelungen vereinigt: Schlüssel einer Zeile ist (Art, Bestellnummer,
   Position, Artikel). Kommt ein Schlüssel in mehreren Dateien vor, gilt die SPÄTERE Datei (der neuere
   Stand der WaWi); innerhalb einer Datei bleiben alle Zeilen (mehrere Positionen sind keine Dubletten).
   Gleiche Zeilen in beiden Dateien zählen als „in beiden“, geänderte als „abweichend“.
3. Wie die Excel zählt die Plattform nur die B2C-Kanäle (Überblick: AY, Shopify, AVO, LIM, OTT, GAL,
   BOL; PIVOT: Filter B2C): Vorgänge mit unbekannter Kanalkennung (B2B_NO, B2B_SHOPIFY, B2B_VO) und
   die zugehörigen Retouren werden nicht geladen, aber im Bericht gezählt. Es entstehen keine
   B2B-Kanäle.
4. Die Zeilen werden nach Monat der Belegzeit (Vorgänge: Lieferdatum, Retouren: Datum) geteilt; eine
   Zeile ohne lesbares Datum wird nicht geladen, aber gezählt und gemeldet.
5. Je Monat entsteht EIN Import (Vorgänge und Retouren zusammen) über die normale Strecke (Vorschau,
   Prüfung, Protokoll, Dubletten per Datei-Hash, Übernahme, Rücknahme). Dieselbe Eingabe ergibt
   dieselbe Monatsdatei und damit denselben Hash: ein zweiter Lauf lädt nichts doppelt.
EK, Artikelstamm und SLS-Rechnungen stehen in anderen Blättern der Arbeitsmappe und kommen als
zweiter Schritt (B33, B34), nicht hier.
"""

import calendar
import csv
import datetime as dt
import io
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from .formate import FormatFehler, parse_betrag
from .lesen import lese_xlsx
from .spalten import normalisiere
from .wawi import KOPF_STANDARD, RETOUREN, VORGAENGE, zu_standardtabelle

BLAETTER = {"vorgaenge": VORGAENGE, "retouren": RETOUREN}
IDX_BESTELLNUMMER, IDX_POSITION, IDX_BELEGZEIT, IDX_KANAL = 0, 1, 2, 3
IDX_ARTIKEL, IDX_BETRAG, IDX_MENGE = 4, 5, 8


@dataclass(frozen=True)
class Eintrag:
    """Eine Zeile der Standardtabelle mit Herkunft."""

    art: str  # VORGAENGE oder RETOUREN
    zeile: tuple[str, ...]  # 9 Spalten, KOPF_STANDARD
    datei: int  # Index der Datei in der Reihenfolge der Eingabe
    quelle: int  # Zeilennummer im Excel-Blatt (1-basiert, Kopf = 1)

    @property
    def schluessel(self) -> tuple[str, str, str, str]:
        z = self.zeile
        return (self.art, z[IDX_BESTELLNUMMER], z[IDX_POSITION], z[IDX_ARTIKEL])

    @property
    def tag(self) -> dt.date | None:
        try:
            return dt.date.fromisoformat(self.zeile[IDX_BELEGZEIT])
        except ValueError:
            return None


@dataclass
class Statistik:
    dateien: list[str] = field(default_factory=list)
    zeilen_je_datei: list[Counter] = field(
        default_factory=list
    )  # je Datei: Art -> Zeilen
    in_beiden: int = 0  # Schlüssel mit gleichem Inhalt in mehreren Dateien
    abweichend: int = 0  # Schlüssel mit anderem Inhalt: die spätere Datei gilt
    ohne_datum: Counter = field(
        default_factory=Counter
    )  # Art -> Zeilen ohne lesbares Datum
    leerzeilen: int = 0
    uebersprungen_kanal: Counter = field(
        default_factory=Counter
    )  # Kennung -> Vorgänge (nicht B2C)
    uebersprungen_retouren: int = 0  # Retouren zu übersprungenen Vorgängen
    # (Jahr, Monat des Retourendatums) -> [Zeilen, Σ |Menge|] der übersprungenen Retouren
    uebersprungen_retouren_je_monat: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Monat:
    jahr: int
    monat: int
    zeilen: tuple[Eintrag, ...]

    @property
    def schluessel(self) -> str:
        return f"{self.jahr}-{self.monat:02d}"

    def je_kanal(self) -> dict[str, Counter]:
        """Kanal -> Zähler {art: Zeilen}; Retouren ohne Kanal stehen unter „(Kanal des Imports)“."""
        ergebnis: dict[str, Counter] = defaultdict(Counter)
        for e in self.zeilen:
            ergebnis[e.zeile[IDX_KANAL] or "(Kanal des Imports)"][e.art] += 1
        return dict(ergebnis)

    def summe_brutto(self) -> Decimal:
        """Σ Betrag (brutto, wie die Spalte SUMME der Excel); unlesbare Beträge zählen 0."""
        summe = Decimal(0)
        for e in self.zeilen:
            try:
                summe += parse_betrag(e.zeile[IDX_BETRAG]).wert
            except FormatFehler:
                continue
        return summe


def lese_datei(
    pfad: Path, datei: int = 0, statistik: Statistik | None = None
) -> list[Eintrag]:
    """Liest „Vorgänge“ und „Retouren“ einer Arbeitsmappe als Einträge der Standardtabelle."""
    from openpyxl import load_workbook

    mappe = load_workbook(pfad, read_only=True, data_only=True, keep_vba=False)
    try:
        namen = {normalisiere(n): n for n in mappe.sheetnames}
    finally:
        mappe.close()
    eintraege: list[Eintrag] = []
    zaehler: Counter = Counter()
    for kurz, art in BLAETTER.items():
        if kurz not in namen:
            raise ValueError(f"{Path(pfad).name}: Blatt „{kurz}“ fehlt.")
        roh = [list(z) for z in lese_xlsx(pfad, namen[kurz])]
        wawi = zu_standardtabelle(roh)
        if wawi is None or wawi.art != art:
            raise ValueError(
                f"{Path(pfad).name}: Blatt „{namen[kurz]}“ ist kein WaWi-{art}-Export."
            )
        for i, zeile in enumerate(wawi.tabelle[1:], start=2):
            if all(str(c).strip() == "" for c in zeile):
                if statistik is not None:
                    statistik.leerzeilen += 1
                continue
            eintraege.append(Eintrag(art, tuple(str(c) for c in zeile), datei, i))
            zaehler[art] += 1
    if statistik is not None:
        statistik.dateien.append(Path(pfad).name)
        statistik.zeilen_je_datei.append(zaehler)
    return eintraege


def vereinige(
    dateien: list[list[Eintrag]], statistik: Statistik | None = None
) -> list[Eintrag]:
    """Vereinigt die Einträge mehrerer Dateien ohne Doppelungen; die spätere Datei gewinnt je Schlüssel."""
    aktuell: dict[tuple, tuple[int, list[Eintrag]]] = {}
    for nr, eintraege in enumerate(dateien):
        je_schluessel: dict[tuple, list[Eintrag]] = defaultdict(list)
        for e in eintraege:
            je_schluessel[e.schluessel].append(e)
        for schluessel, neu in je_schluessel.items():
            vorher = aktuell.get(schluessel)
            if vorher is not None and statistik is not None:
                if Counter(e.zeile for e in vorher[1]) == Counter(e.zeile for e in neu):
                    statistik.in_beiden += 1
                else:
                    statistik.abweichend += 1
            aktuell[schluessel] = (nr, neu)
    alle = [e for _, liste in aktuell.values() for e in liste]
    return sorted(alle, key=lambda e: (e.art, e.datei, e.quelle))


def ohne_unbekannte_kanaele(
    eintraege: list[Eintrag], statistik: Statistik | None = None
) -> list[Eintrag]:
    """Lässt Vorgänge mit unbekannter Kanalkennung (B2B) und ihre Retouren weg, zählt sie aber.

    Eine Retoure gehört zu einem übersprungenen Vorgang, wenn eine ihrer Auftragsnummern dort
    vorkommt und zu keinem geladenen Vorgang. Retouren ohne Treffer (ältere Bestellungen) bleiben.
    """
    from .wawi_eingaben import auftragsnummern

    bekannt = bekannte_kanaele()

    def fremd(e: Eintrag) -> bool:
        return (
            e.art == VORGAENGE
            and bool(e.zeile[IDX_KANAL])
            and e.zeile[IDX_KANAL] not in bekannt
        )

    behalten_nr: set[str] = set()
    uebersprungen_nr: set[str] = set()
    for e in eintraege:
        if e.art == VORGAENGE:
            ziel = uebersprungen_nr if fremd(e) else behalten_nr
            ziel.update(auftragsnummern(e.zeile[IDX_BESTELLNUMMER]))
    ergebnis: list[Eintrag] = []
    for e in eintraege:
        if fremd(e):
            if statistik is not None:
                statistik.uebersprungen_kanal[e.zeile[IDX_KANAL]] += 1
            continue
        if e.art == RETOUREN:
            nummern = set(auftragsnummern(e.zeile[IDX_BESTELLNUMMER]))
            if nummern & uebersprungen_nr and not nummern & behalten_nr:
                if statistik is not None:
                    statistik.uebersprungen_retouren += 1
                    tag = e.tag
                    if tag is not None:
                        eintrag = statistik.uebersprungen_retouren_je_monat.setdefault(
                            (tag.year, tag.month), [0, Decimal(0)]
                        )
                        eintrag[0] += 1
                        try:
                            eintrag[1] += abs(parse_betrag(e.zeile[IDX_MENGE]).wert)
                        except FormatFehler:
                            pass
                continue
        ergebnis.append(e)
    return ergebnis


def nach_monaten(
    eintraege: list[Eintrag], statistik: Statistik | None = None
) -> list[Monat]:
    """Teilt nach Monat der Belegzeit; Zeilen ohne lesbares Datum werden gezählt, nicht geladen."""
    je_monat: dict[tuple[int, int], list[Eintrag]] = defaultdict(list)
    for e in eintraege:
        tag = e.tag
        if tag is None:
            if statistik is not None:
                statistik.ohne_datum[e.art] += 1
            continue
        je_monat[(tag.year, tag.month)].append(e)
    return [Monat(j, m, tuple(z)) for (j, m), z in sorted(je_monat.items())]


def monatsdatei(monat: Monat) -> bytes:
    """Die Zeilen eines Monats als Standard-CSV (UTF-8, Semikolon); gleiche Zeilen = gleiche Bytes."""
    puffer = io.StringIO(newline="")
    schreiber = csv.writer(puffer, delimiter=";", lineterminator="\n")
    schreiber.writerow(KOPF_STANDARD)
    for e in monat.zeilen:
        schreiber.writerow(e.zeile)
    return puffer.getvalue().encode("utf-8")


def monatsname(monat: Monat, praefix: str = "altdaten") -> str:
    return f"{praefix}_{monat.schluessel}.csv"


# ---- Laden in die Plattform ------------------------------------------------------------------

IMPORT_KANAL = (
    "Warenwirtschaft"  # Kanal des Imports; Zeilen mit Kanal tragen ihren eigenen
)


@dataclass
class MonatsErgebnis:
    monat: Monat
    status: str  # trocken | geladen | bereits_geladen | uebersprungen | fehler
    meldung: str = ""
    import_id: int | None = None
    abgestimmt: bool | None = None
    fehlergruppen: list[tuple[str, int]] = field(default_factory=list)


def bekannte_kanaele() -> set[str]:
    """Kanalnamen, die die WaWi-Vorlage aus den Kennungen ableitet."""
    from .wawi import KANAL_NACH_KENNUNG

    return {name for _, name in KANAL_NACH_KENNUNG}


def _periode(jahr: int, monat: int):
    import calendar

    from .models import Periode

    letzter = calendar.monthrange(jahr, monat)[1]
    periode, _ = Periode.objects.get_or_create(
        jahr=jahr,
        monat=monat,
        defaults={
            "beginn": dt.date(jahr, monat, 1),
            "ende": dt.date(jahr, monat, letzter),
        },
    )
    return periode


def lege_stammdaten_an(monate: list[Monat]) -> dict[str, int]:
    """Legt fehlende Artikel (Bezeichnung = Artikelnummer, EK folgt in B33) und Kanäle an."""
    from .models import Artikel, Kanal

    artikel = {
        e.zeile[IDX_ARTIKEL] for m in monate for e in m.zeilen if e.zeile[IDX_ARTIKEL]
    }
    vorhanden = set(
        Artikel.objects.filter(artikelnummer__in=artikel).values_list(
            "artikelnummer", flat=True
        )
    )
    for nummer in sorted(artikel - vorhanden):
        Artikel.objects.create(artikelnummer=nummer, bezeichnung=nummer)
    kanaele = bekannte_kanaele() & {
        e.zeile[IDX_KANAL] for m in monate for e in m.zeilen
    }
    kanaele.add(IMPORT_KANAL)
    neue = 0
    for name in sorted(kanaele):
        _, angelegt = Kanal.objects.get_or_create(name=name)
        neue += angelegt
    return {"artikel": len(artikel - vorhanden), "kanaele": neue}


def _fehlergruppen(imp) -> list[tuple[str, int]]:
    """Fehlermeldungen der Vorschau gruppiert (Spalte, Ursache bis zum Doppelpunkt), häufigste zuerst."""
    zaehler: Counter = Counter()
    for z in imp.vorschau_zeilen.filter(status="fehler"):
        for m in z.meldungen:
            if m.get("schwere") == "fehler":
                zaehler[
                    f"{m.get('spalte', '')}: {str(m.get('ursache', '')).split(':')[0]}"
                ] += 1
    return zaehler.most_common(5)


def lade_monat(
    monat: Monat, *, nutzer=None, ersetzen: bool = False, quelle: str = "Altdaten"
) -> MonatsErgebnis:
    """Lädt einen Monat über die normale Import-Strecke (Vorschau, Prüfung, Übernahme, Abstimmung)."""
    from . import services
    from .models import Import, Kanal

    name = monatsname(monat)
    ergebnis = MonatsErgebnis(monat, "fehler")
    # Frühere, nicht übernommene Vorschauen derselben Monatsdatei räumen wir weg (sonst blockieren sie den Abschluss).
    for alt in Import.objects.filter(datei_name=name, status=Import.Status.VORSCHAU):
        services.verwirf_vorschau(alt)
    try:
        imp = services.starte_import(
            io.BytesIO(monatsdatei(monat)),
            name,
            _periode(monat.jahr, monat.monat),
            Kanal.objects.get(name=IMPORT_KANAL),
            nutzer,
            quelle=quelle,
        )
    except services.ImportFehler as exc:
        ergebnis.meldung = str(exc)
        return ergebnis
    ergebnis.import_id = imp.pk
    if imp.zeilen_fehler:
        ergebnis.meldung = f"{imp.zeilen_fehler} Zeilen mit Fehlern; Vorschau Import {imp.pk} bleibt zur Ansicht."
        ergebnis.fehlergruppen = _fehlergruppen(imp)
        return ergebnis
    if services.doppelte_datei(imp):
        services.verwirf_vorschau(imp)
        ergebnis.status, ergebnis.import_id = "bereits_geladen", None
        ergebnis.meldung = "Diese Monatsdatei wurde schon übernommen."
        return ergebnis
    try:
        services.uebernehme(imp, modus=services.ERSETZEN if ersetzen else None)
    except services.ImportFehler as exc:
        ergebnis.meldung = f"{exc} Vorschau Import {imp.pk} bleibt zur Ansicht."
        return ergebnis
    imp.refresh_from_db()
    abweichungen = services.stimme_ab(imp)
    ergebnis.status = "geladen"
    ergebnis.abgestimmt = not abweichungen
    ergebnis.meldung = "; ".join(abweichungen)
    return ergebnis


def lade(
    monate: list[Monat],
    *,
    ausfuehren: bool,
    ersetzen: bool = False,
    nutzer=None,
    quelle: str = "Altdaten",
) -> tuple[list[MonatsErgebnis], dict[str, int]]:
    """Trockenlauf oder echtes Laden aller Monate (ältester zuerst)."""
    if not ausfuehren:
        return [MonatsErgebnis(m, "trocken") for m in monate], {}
    angelegt = lege_stammdaten_an(monate)
    return [
        lade_monat(m, nutzer=nutzer, ersetzen=ersetzen, quelle=quelle) for m in monate
    ], angelegt


def monatsart(monate: list[Monat]) -> dict[str, str]:
    """Hinweise je Monat: „nur Retouren“ ohne Vorgänge; „Teilmonat bis TT.MM.JJJJ“, wenn die Vorgänge
    des letzten Monats mit Vorgängen vor dem Monatsende enden (die Datei endet mitten im Monat)."""
    hinweise: dict[str, str] = {}
    mit_vorgaengen = [m for m in monate if any(e.art == VORGAENGE for e in m.zeilen)]
    for m in monate:
        if m not in mit_vorgaengen:
            hinweise[m.schluessel] = "nur Retouren"
    if mit_vorgaengen:
        letzter = mit_vorgaengen[-1]
        tag = max(e.tag for e in letzter.zeilen if e.art == VORGAENGE and e.tag)
        ende = dt.date(
            letzter.jahr,
            letzter.monat,
            calendar.monthrange(letzter.jahr, letzter.monat)[1],
        )
        if tag < ende:
            hinweise[letzter.schluessel] = (
                f"Teilmonat bis {tag:%d.%m.%Y}, Monatsende {ende:%d.%m.}"
            )
    return hinweise


def bericht(
    statistik: Statistik,
    monate: list[Monat],
    ergebnisse: list[MonatsErgebnis] | None = None,
) -> str:
    """Lesbarer Bericht: Dateien, Zusammenführung, je Monat Zeilen, Summe und Status, Zeilen je Kanal."""
    zeilen = ["Altdaten: Dateien und Zusammenführung"]
    for name, z in zip(statistik.dateien, statistik.zeilen_je_datei, strict=False):
        zeilen.append(f"  {name}: {z[VORGAENGE]} Vorgänge, {z[RETOUREN]} Retouren")
    zeilen.append(
        f"  gleiche Schlüssel in mehreren Dateien: {statistik.in_beiden} (inhaltsgleich), "
        f"{statistik.abweichend} (abweichend, die spätere Datei gilt)"
    )
    ohne = sum(statistik.ohne_datum.values())
    zeilen.append(f"  Zeilen ohne lesbares Datum (nicht geladen): {ohne}")
    if statistik.uebersprungen_kanal:
        liste = ", ".join(
            f"{k} {n}" for k, n in sorted(statistik.uebersprungen_kanal.items())
        )
        zeilen.append(
            "  nicht B2C, wie in der Excel übersprungen: "
            f"{sum(statistik.uebersprungen_kanal.values())} Vorgänge ({liste}), "
            f"dazu {statistik.uebersprungen_retouren} Retouren"
        )
    zeilen.append("")
    status_von = {e.monat.schluessel: e for e in ergebnisse or []}
    hinweise = monatsart(monate)
    zeilen.append(
        f"{'Monat':8} {'Vorgänge':>9} {'Retouren':>9} {'Σ brutto':>13}  Status"
    )
    summe: Counter[str] = Counter()
    for m in monate:
        je = Counter(e.art for e in m.zeilen)
        summe.update(je)
        e = status_von.get(m.schluessel)
        text = "" if e is None else e.status + (f" ({e.meldung})" if e.meldung else "")
        if m.schluessel in hinweise:
            text = (text + " " if text else "") + f"[{hinweise[m.schluessel]}]"
        zeilen.append(
            f"{m.schluessel:8} {je[VORGAENGE]:>9} {je[RETOUREN]:>9} {format(m.summe_brutto(), ',.2f'):>13}  {text}".rstrip()
        )
        for gruppe, anzahl in e.fehlergruppen if e else []:
            zeilen.append(f"{'':8} Fehler: {gruppe} ({anzahl}×)")
    zeilen.append(f"{'gesamt':8} {summe[VORGAENGE]:>9} {summe[RETOUREN]:>9}")
    zeilen.append("")
    kanaele = sorted({k for m in monate for k in m.je_kanal()})
    zeilen.append("Zeilen je Kanal (Vorgänge + Retouren) und Monat")
    zeilen.append(
        f"{'Kanal':22} "
        + " ".join(f"{m.schluessel[2:]:>7}" for m in monate)
        + f" {'gesamt':>8}"
    )
    for k in kanaele:
        je_monat = [sum(m.je_kanal().get(k, Counter()).values()) for m in monate]
        zeilen.append(
            f"{k:22} " + " ".join(f"{n:>7}" for n in je_monat) + f" {sum(je_monat):>8}"
        )
    return "\n".join(zeilen)
