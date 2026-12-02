"""Periode wiederöffnen (T-069): manage.py periode_wiederoeffnen JJJJ-MM --grund "..." --nutzer NAME."""

from typing import Any

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.imports.abschluss import AbschlussFehler, wiederoeffnen
from apps.imports.models import Periode


class Command(BaseCommand):
    help = "Öffnet eine abgeschlossene Periode wieder (Begründung Pflicht, wird protokolliert)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("periode", help="JJJJ-MM")
        parser.add_argument("--grund", required=True)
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
            wiederoeffnen(periode, nutzer, opts["grund"])
        except AbschlussFehler as fehler:
            raise CommandError(str(fehler)) from None
        self.stdout.write(f"Periode {periode} wiedergeöffnet.")
