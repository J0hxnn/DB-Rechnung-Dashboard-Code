"""Geladene Altdaten gegen die Excel abgleichen (T-058): python manage.py altdaten_abgleich DATEI

DATEI ist die aktuellste Excel-Arbeitsmappe (die, die alle Monate enthält). Verglichen wird je
Kalendermonat und Kanal Umsatz brutto, Liefermenge und Zeilenzahl der Vorgänge, dazu Retouren je
Monat und eine Gegenprobe von „Überblick“. Es wird nur gelesen. Bei einer unerklärten Abweichung in
Umsatz, Menge oder Zeilen endet der Befehl mit einem Fehler; erklärte stehen im Bericht.
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.imports import altdaten
from apps.imports import altdaten_abgleich as ab


class Command(BaseCommand):
    help = "Vergleicht die geladenen Altdaten je Monat und Kanal mit den Rechenwerten der Excel."

    def add_arguments(self, parser):
        parser.add_argument("datei", help="aktuellste Excel-Arbeitsmappe")

    def handle(self, *args, **opts):
        pfad = Path(opts["datei"]).expanduser()
        if not pfad.is_file():
            raise CommandError(f"Datei nicht gefunden: {pfad}")
        try:
            zeilen = ab.lese_excel_vorgaenge(pfad)
            ergebnis = ab.vergleiche(ab.excel_summen(zeilen), ab.plattform_summen())
            ab.monatsabweichungen(zeilen, ergebnis)
            ergebnis.ueberblick = ab.ueberblick_gegenprobe(pfad, zeilen)
            statistik = altdaten.Statistik()
            altdaten.ohne_unbekannte_kanaele(
                altdaten.lese_datei(pfad, 0, statistik), statistik
            )
            retouren = ab.vergleiche_retouren(
                ab.retouren_summen_excel(pfad),
                ab.retouren_summen_plattform(),
                statistik.uebersprungen_retouren_je_monat,
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(ab.bericht(ergebnis, retouren))
        retouren_fehler = [r for r in retouren if r[3] == "ABWEICHUNG"]
        if not ergebnis.ok or retouren_fehler:
            raise CommandError(
                f"{len(ergebnis.unerklaert)} unerklärte Abweichung(en) bei Vorgängen, "
                f"{len(retouren_fehler)} bei Retouren, siehe Bericht."
            )
