"""Periode abschließen (T-069): manage.py periode_abschliessen JJJJ-MM [--nutzer NAME]."""

from typing import Any

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.imports.abschluss import AbschlussFehler, abschliessen
from apps.imports.models import Periode
from calc.stufen import StufenFehler


class Command(BaseCommand):
    help = "Schließt eine Periode ab und speichert den Stand."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("periode", help="JJJJ-MM")
        parser.add_argument(
            "--nutzer", default="", help="Benutzername für das Protokoll"
        )

    def handle(self, *args: Any, **opts: Any) -> None:
        try:
            jahr, monat = (int(t) for t in opts["periode"].split("-"))
            periode = Periode.objects.get(jahr=jahr, monat=monat)
        except ValueError, Periode.DoesNotExist:
            raise CommandError("Periode nicht gefunden (Format JJJJ-MM)") from None
        nutzer = get_user_model().objects.filter(username=opts["nutzer"]).first()
        try:
            abschliessen(periode, nutzer)
        except (AbschlussFehler, StufenFehler) as fehler:
            raise CommandError(str(fehler)) from None
        self.stdout.write(f"Periode {periode} abgeschlossen.")
