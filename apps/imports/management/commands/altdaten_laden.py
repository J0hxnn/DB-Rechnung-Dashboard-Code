"""Altdaten aus den Excel-Arbeitsmappen laden (T-105): python manage.py altdaten_laden DATEI [DATEI ...]

Liest die Blätter „Vorgänge“ und „Retouren“, vereinigt mehrere Dateien ohne Doppelungen (die später
genannte Datei gilt bei gleichem Schlüssel) und lädt je Kalendermonat einen Import über die normale
Strecke. Ohne --ausfuehren ist es ein Trockenlauf: nur der Bericht, nichts wird geschrieben.
"""

from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.imports import altdaten


class Command(BaseCommand):
    help = "Lädt WaWi-Altdaten (Vorgänge, Retouren) je Monat; ohne --ausfuehren nur ein Bericht."

    def add_arguments(self, parser):
        parser.add_argument("dateien", nargs="+", help="Excel-Dateien, ältere zuerst")
        parser.add_argument(
            "--ausfuehren",
            action="store_true",
            help="wirklich laden (sonst Trockenlauf)",
        )
        parser.add_argument(
            "--ersetzen",
            action="store_true",
            help="vorhandene Daten des Monats ersetzen",
        )
        parser.add_argument(
            "--kanaele-anlegen",
            action="store_true",
            help="unbekannte Kanalkennungen (z. B. B2B_NO) als eigene Kanäle anlegen",
        )
        parser.add_argument(
            "--nutzer", help="Benutzername, der im Import-Protokoll steht"
        )

    def handle(self, *args, **opts):
        pfade = [Path(p).expanduser() for p in opts["dateien"]]
        for p in pfade:
            if not p.is_file():
                raise CommandError(f"Datei nicht gefunden: {p}")
        nutzer = None
        if opts["nutzer"]:
            nutzer = get_user_model().objects.filter(username=opts["nutzer"]).first()
            if nutzer is None:
                raise CommandError(f"Benutzer „{opts['nutzer']}“ gibt es nicht.")
        statistik = altdaten.Statistik()
        try:
            dateien = [
                altdaten.lese_datei(p, i, statistik) for i, p in enumerate(pfade)
            ]
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        monate = altdaten.nach_monaten(
            altdaten.vereinige(dateien, statistik), statistik
        )
        ergebnisse, angelegt = altdaten.lade(
            monate,
            ausfuehren=opts["ausfuehren"],
            ersetzen=opts["ersetzen"],
            kanaele_anlegen=opts["kanaele_anlegen"],
            nutzer=nutzer,
            quelle="Altdaten " + " + ".join(p.name for p in pfade),
        )
        self.stdout.write(altdaten.bericht(statistik, monate, ergebnisse))
        unbekannt = altdaten.unbekannte_kanaele(monate)
        if unbekannt:
            self.stdout.write(
                "\nUnbekannte Kanalkennungen: "
                + ", ".join(f"{k} ({n} Zeilen)" for k, n in sorted(unbekannt.items()))
            )
        if not opts["ausfuehren"]:
            self.stdout.write(
                "\nTrockenlauf: nichts geschrieben. Mit --ausfuehren laden."
            )
            return
        self.stdout.write(
            f"\nNeu angelegt: {angelegt.get('artikel', 0)} Artikel, {angelegt.get('kanaele', 0)} Kanäle."
        )
        fehlgeschlagen = [
            e for e in ergebnisse if e.status in ("fehler", "uebersprungen")
        ]
        if fehlgeschlagen:
            raise CommandError(
                f"{len(fehlgeschlagen)} Monat(e) nicht geladen, siehe Bericht."
            )
