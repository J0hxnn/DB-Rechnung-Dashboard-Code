import secrets

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import Kontostatus

VERBOTEN = {"admin", "administrator", "root", "user", "test", "demo", "guest"}


class Command(BaseCommand):
    help = (
        "Legt Konten mit zufälligem Startpasswort an. Das Passwort wird einmal ausgegeben "
        "und muss beim ersten Login geändert werden."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "benutzernamen", nargs="+", help="Nicht öffentliche Benutzernamen"
        )

    def handle(self, *args, **opts):
        user_model = get_user_model()
        namen = opts["benutzernamen"]
        for name in namen:
            if name.lower() in VERBOTEN:
                raise CommandError(f"Standardname nicht erlaubt: {name}")
            if user_model.objects.filter(username=name).exists():
                raise CommandError(f"Konto existiert bereits: {name}")
        if len(set(namen)) != len(namen):
            raise CommandError("Benutzernamen müssen verschieden sein")
        for name in namen:
            passwort = secrets.token_urlsafe(18)  # 24 Zeichen, zufällig
            nutzer = user_model.objects.create_user(username=name, password=passwort)
            Kontostatus.objects.create(benutzer=nutzer, muss_passwort_aendern=True)
            self.stdout.write(f"{name}\t{passwort}")
        self.stderr.write(
            "Startpasswörter nur jetzt sichtbar; beim ersten Login ändern."
        )
