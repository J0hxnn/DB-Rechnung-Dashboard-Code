"""Synthetische Demodaten mit festem Zufalls-Seed (T-020). Keine echten Daten."""

import random
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.imports.models import (
    Artikel,
    Datenzeile,
    Import,
    Kanal,
    Kostenart,
    Periode,
)

KANAELE = ("Warenwirtschaft", "TB.One", "Avocado Store")
KOSTENARTEN = ("Versand", "Zahlungsgebühr", "Retoure")
CENT = Decimal("0.01")
QUELLE = "DEMO"


def erzeuge(
    seed: int, jahr: int, monate: int, zeilen_je_import: int
) -> dict[str, Decimal]:
    """Legt Demodaten an und liefert Kontrollsummen (Strings wären auch möglich, hier Decimal)."""
    rnd = random.Random(seed)
    kanaele = [Kanal.objects.get_or_create(name=n)[0] for n in KANAELE]
    kostenarten = [Kostenart.objects.get_or_create(name=n)[0] for n in KOSTENARTEN]
    artikel = []
    for i in range(1, 21):
        a, _ = Artikel.objects.get_or_create(
            artikelnummer=f"DEMO-{i:03d}",
            defaults={
                "bezeichnung": f"Demoartikel {i}",
                "einstandspreis": Decimal(rnd.randint(200, 4000)) / 100,
            },
        )
        artikel.append(a)

    summe_netto = Decimal("0.00")
    summe_kosten = Decimal("0.00")
    for monat in range(1, monate + 1):
        periode, _ = Periode.objects.get_or_create(
            jahr=jahr,
            monat=monat,
            defaults={
                "beginn": datetime(jahr, monat, 1, tzinfo=UTC).date(),
                "ende": datetime(jahr, monat, 28, tzinfo=UTC).date(),
            },
        )
        for kanal in kanaele:
            lauf = Import.objects.create(
                periode=periode,
                kanal=kanal,
                quelle=QUELLE,
                status=Import.Status.UEBERNOMMEN,
            )
            for nr in range(1, zeilen_je_import + 1):
                kosten = rnd.random() < 0.2
                betrag = (Decimal(rnd.randint(100, 25000)) / 100).quantize(CENT)
                Datenzeile.objects.create(
                    import_lauf=lauf,
                    zeile_nr=nr,
                    bestellnummer=f"DEMO-{monat:02d}-{kanal.pk}-{nr:04d}",
                    belegzeit=datetime(jahr, monat, rnd.randint(1, 28), 12, tzinfo=UTC),
                    kanal=kanal,
                    artikel=None if kosten else rnd.choice(artikel),
                    kostenart=rnd.choice(kostenarten) if kosten else None,
                    betrag=betrag,
                    basis=Datenzeile.Basis.NETTO,
                    steuersatz=Decimal("0.1900"),
                    menge=None if kosten else Decimal(rnd.randint(1, 5)),
                )
                if kosten:
                    summe_kosten += betrag
                else:
                    summe_netto += betrag
    return {"umsatz_netto": summe_netto, "kosten": summe_kosten}


class Command(BaseCommand):
    help = "Erzeugt synthetische Demodaten (fester Seed, reproduzierbare Summen)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--jahr", type=int, default=2025)
        parser.add_argument("--monate", type=int, default=3)
        parser.add_argument("--zeilen", type=int, default=50, help="je Import")

    @transaction.atomic
    def handle(self, *args: Any, **opts: Any) -> None:
        Datenzeile.objects.filter(import_lauf__quelle=QUELLE).delete()
        Import.objects.filter(quelle=QUELLE).delete()
        summen = erzeuge(opts["seed"], opts["jahr"], opts["monate"], opts["zeilen"])
        self.stdout.write(f"Umsatz netto: {summen['umsatz_netto']}")
        self.stdout.write(f"Kosten: {summen['kosten']}")
