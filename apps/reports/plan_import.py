"""Plandaten per Upload einlesen (T-075), über die gesicherte Dateiannahme des Imports (T-059/T-060).

Eine Zeile je Periode und Kennzahl. Spalten (Schreibweise egal): Periode (JJJJ-MM, MM/JJJJ,
MM.JJJJ oder ein Datum), Kennzahl (Schlüssel oder Name aus reports.kennzahlen.KENNZAHLEN), Plan.
Quoten (Art Prozent) stehen im Upload in Prozent (60 = 60 %) und werden als Anteil gespeichert.

Alles oder nichts: Enthält die Datei einen Fehler, wird nichts übernommen und jeder Fehler
mit Zeilennummer gemeldet.
"""

import calendar
import datetime as dt
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from django.db import transaction

from apps.imports.formate import FormatFehler, lese_csv_text
from apps.imports.kodierung import dekodiere
from apps.imports.lesen import DateiNichtLesbar, lese_xlsx
from apps.imports.models import Periode
from apps.imports.pruefung import betrag_aus_zelle
from apps.imports.spalten import normalisiere
from calc.rundung import runde

from .kennzahlen import KENNZAHLEN, PROZENT
from .models import PlanWert

MAX_ZEILEN = 5000
SPALTEN = {
    "periode": ("periode", "monat", "zeitraum"),
    "kennzahl": ("kennzahl", "kpi"),
    "plan": ("plan", "planwert", "betrag", "wert", "soll"),
}


@dataclass(frozen=True)
class PlanZeile:
    zeile: int
    jahr: int
    monat: int
    kennzahl: str
    betrag: Decimal


@dataclass(frozen=True)
class Fehler:
    zeile: int  # 0 = Datei als Ganzes
    text: str


@dataclass(frozen=True)
class Uebernahme:
    neu: int
    geaendert: int
    unveraendert: int


def _kennzahl_nach_name():
    tabelle = {}
    for k in KENNZAHLEN:
        tabelle[normalisiere(k.schluessel)] = k
        tabelle[normalisiere(k.name)] = k
    return tabelle


def _periode(roh):
    if isinstance(roh, dt.date | dt.datetime):
        return roh.year, roh.month
    text = str(roh or "").strip()
    for muster, jahr, monat in (
        (r"^(\d{4})-(\d{1,2})(?:-\d{1,2})?$", 1, 2),
        (r"^(\d{1,2})[/.](\d{4})$", 2, 1),
    ):
        m = re.match(muster, text)
        if m:
            j, mo = int(m.group(jahr)), int(m.group(monat))
            if 2000 <= j <= 2100 and 1 <= mo <= 12:
                return j, mo
    raise ValueError(f"„{text}“ ist keine Periode (erwartet JJJJ-MM).")


def _tabelle(datei, name):
    if Path(name).suffix.lower() == ".xlsx":
        datei.seek(0)
        return [list(z) for z in lese_xlsx(datei)]
    datei.seek(0)
    text, _ = dekodiere(datei.read())
    return lese_csv_text(text)


def lese_plan(datei, name) -> tuple[list[PlanZeile], list[Fehler]]:
    """Liest und prüft die Tabelle, schreibt nichts. Die Dateiprüfung (pruefe_upload) macht das Formular."""
    try:
        tabelle = _tabelle(datei, name)
    except (DateiNichtLesbar, UnicodeDecodeError) as ursache:
        return [], [Fehler(0, str(ursache) or "Die Datei lässt sich nicht einlesen.")]
    if not tabelle:
        return [], [Fehler(0, "Die Datei enthält keine Zeilen.")]
    kopf = [normalisiere(c) for c in tabelle[0]]
    spalte = {}
    for feld, namen in SPALTEN.items():
        treffer = [i for i, k in enumerate(kopf) if k in namen]
        if not treffer:
            return [], [
                Fehler(
                    1,
                    f"Spalte „{feld.capitalize()}“ fehlt (erlaubt: {', '.join(namen)}).",
                )
            ]
        spalte[feld] = treffer[0]
    if len(tabelle) - 1 > MAX_ZEILEN:
        return [], [Fehler(0, f"Mehr als {MAX_ZEILEN} Zeilen.")]

    kennzahlen = _kennzahl_nach_name()
    zeilen: list[PlanZeile] = []
    fehler: list[Fehler] = []
    gesehen: dict[tuple[int, int, str], int] = {}
    for nr, zeile in enumerate(tabelle[1:], start=2):
        werte = [
            zeile[spalte[f]] if spalte[f] < len(zeile) else None
            for f in ("periode", "kennzahl", "plan")
        ]
        if all(w is None or str(w).strip() == "" for w in werte):
            continue
        try:
            jahr, monat = _periode(werte[0])
            kz = kennzahlen.get(normalisiere(werte[1]))
            if kz is None:
                raise ValueError(f"Unbekannte Kennzahl „{werte[1]}“.")
            try:
                roh = werte[2]
                if kz.art == PROZENT and isinstance(roh, str):
                    roh = roh.replace("%", "")  # „60 %“ ist erlaubt
                betrag, _ = betrag_aus_zelle(roh)
            except FormatFehler as f:
                raise ValueError(str(f)) from None
            betrag = runde(betrag / 100 if kz.art == PROZENT else betrag, 4)
        except ValueError as f:
            fehler.append(Fehler(nr, str(f)))
            continue
        schluessel = (jahr, monat, kz.schluessel)
        if schluessel in gesehen:
            fehler.append(
                Fehler(
                    nr,
                    f"Doppelt: {jahr}-{monat:02d} {kz.name} steht schon in Zeile {gesehen[schluessel]}.",
                )
            )
            continue
        gesehen[schluessel] = nr
        zeilen.append(PlanZeile(nr, jahr, monat, kz.schluessel, betrag))
    if not zeilen and not fehler:
        fehler.append(Fehler(0, "Die Datei enthält keine Plandaten."))
    return zeilen, fehler


def _periode_holen(jahr, monat):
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


def uebernimm_plan(zeilen: list[PlanZeile], nutzer) -> Uebernahme:
    """Schreibt alle Zeilen in einer Transaktion (alles oder nichts)."""
    neu = geaendert = gleich = 0
    with transaction.atomic():
        for z in zeilen:
            periode = _periode_holen(z.jahr, z.monat)
            vorhanden = PlanWert.objects.filter(
                periode=periode, kennzahl=z.kennzahl
            ).first()
            if vorhanden is None:
                PlanWert.objects.create(
                    periode=periode,
                    kennzahl=z.kennzahl,
                    betrag=z.betrag,
                    geaendert_von=nutzer,
                )
                neu += 1
            elif vorhanden.betrag == z.betrag:
                gleich += 1
            else:
                vorhanden.betrag = z.betrag
                vorhanden.geaendert_von = nutzer
                vorhanden.save()
                geaendert += 1
    return Uebernahme(neu, geaendert, gleich)
