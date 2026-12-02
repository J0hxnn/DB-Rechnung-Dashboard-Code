"""Legt die Standardstufen DB1 und DB2 (nach Ads) mit ihren Kostenarten an (T-108).

Idempotent: Vorhandenes wird nicht überschrieben. Eine Kostenart ohne Stufe bekommt die
Standardstufe, eine Kostenart mit anderer Stufe oder eine belegte Reihenfolge bricht ab, statt
stillschweigend umzuhängen.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.imports.models import Kostenart, Stufe
from apps.imports.stufen_standard import STANDARD_KOSTENARTEN, STANDARD_STUFEN


class Command(BaseCommand):
    help = "Legt die Standardstufen DB1 und DB2 (nach Ads) samt Kostenarten an (idempotent)."

    @transaction.atomic
    def handle(self, *args, **optionen):
        stufen: dict[str, Stufe] = {}
        for s in STANDARD_STUFEN:
            vorhanden = Stufe.objects.filter(name=s.name).first()
            if vorhanden is None:
                if Stufe.objects.filter(reihenfolge=s.reihenfolge).exists():
                    raise CommandError(
                        f"Stufe „{s.name}“: Reihenfolge {s.reihenfolge} ist bereits belegt."
                    )
                vorhanden = Stufe.objects.create(
                    name=s.name, reihenfolge=s.reihenfolge, bezugsobjekt=s.bezugsobjekt
                )
                self.stdout.write(f"Stufe angelegt: {s.name}")
            stufen[s.name] = vorhanden
        for k in STANDARD_KOSTENARTEN:
            kostenart, neu = Kostenart.objects.get_or_create(
                name=k.name,
                defaults={"stufe": stufen[k.stufe], "begruendung": k.begruendung},
            )
            if neu:
                self.stdout.write(f"Kostenart angelegt: {k.name} → {k.stufe}")
                continue
            if kostenart.stufe is None:
                kostenart.stufe = stufen[k.stufe]
                if not kostenart.begruendung.strip():
                    kostenart.begruendung = k.begruendung
                kostenart.save()
                self.stdout.write(f"Kostenart zugeordnet: {k.name} → {k.stufe}")
            elif kostenart.stufe.name != k.stufe:
                raise CommandError(
                    f"Kostenart „{k.name}“ hängt an Stufe „{kostenart.stufe.name}“, "
                    f"Standard ist „{k.stufe}“. Bitte von Hand klären."
                )
