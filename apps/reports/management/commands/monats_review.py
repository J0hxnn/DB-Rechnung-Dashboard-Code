"""Monats-Review erstellen (T-078): manage.py monats_review [--periode JJJJ-MM] [--neu].

Ohne --periode: die zuletzt abgeschlossene Periode. Läuft nur einmal je Periode (ein
vorhandenes Review bleibt unverändert, --neu überschreibt). Für den systemd-Timer gedacht.
"""

from typing import Any

from django.core.management.base import BaseCommand, CommandError

from apps.imports.abschluss import ist_offen
from apps.imports.models import Periode
from apps.reports.monatsreview import erstelle_review, letzte_abgeschlossene
from calc.stufen import StufenFehler


class Command(BaseCommand):
    help = "Erstellt das Monats-Review der zuletzt abgeschlossenen Periode (einmal je Periode)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--periode", help="JJJJ-MM statt der zuletzt abgeschlossenen"
        )
        parser.add_argument(
            "--neu", action="store_true", help="vorhandenes Review überschreiben"
        )

    def handle(self, *args: Any, **opts: Any) -> None:
        if opts["periode"]:
            try:
                jahr, monat = (int(t) for t in opts["periode"].split("-"))
                periode = Periode.objects.get(jahr=jahr, monat=monat)
            except ValueError, Periode.DoesNotExist:
                raise CommandError("Periode nicht gefunden (Format JJJJ-MM)") from None
            if ist_offen(periode):
                raise CommandError(f"Periode {periode} ist nicht abgeschlossen")
        else:
            letzte = letzte_abgeschlossene()
            if letzte is None:
                self.stdout.write("Keine abgeschlossene Periode; nichts zu tun.")
                return
            periode = letzte
        try:
            _, erstellt = erstelle_review(periode, neu=opts["neu"])
        except (ValueError, StufenFehler) as fehler:
            raise CommandError(str(fehler)) from None
        self.stdout.write(
            f"Monats-Review {periode} erstellt."
            if erstellt
            else f"Monats-Review {periode} gibt es schon; unverändert."
        )
