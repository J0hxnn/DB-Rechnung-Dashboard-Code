"""Synthetische Demodaten mit festem Zufalls-Seed (T-020). Keine echten Daten."""

import calendar
import random
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.imports.models import (
    Artikel,
    Datenzeile,
    Import,
    Kanal,
    Kostenart,
    Periode,
    Stufe,
)
from calc.rundung import runde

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
    for monat_nr in range(monate):
        jahr_m, monat = jahr + monat_nr // 12, monat_nr % 12 + 1
        periode, _ = Periode.objects.get_or_create(
            jahr=jahr_m,
            monat=monat,
            defaults={
                "beginn": datetime(jahr_m, monat, 1, tzinfo=UTC).date(),
                "ende": datetime(jahr_m, monat, 28, tzinfo=UTC).date(),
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
                    belegzeit=datetime(
                        jahr_m, monat, rnd.randint(1, 28), 12, tzinfo=UTC
                    ),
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


# --- Realistischer Verlauf über mehrere Jahre (--realistisch) ----------------------------
# Saisonfaktor je Kalendermonat (Jan..Dez): Weihnachtsspitze, Sommerloch.
SAISON = tuple(
    Decimal(x)
    for x in (
        "0.90",
        "0.85",
        "0.95",
        "1.00",
        "1.00",
        "0.90",
        "0.85",
        "0.85",
        "0.95",
        "1.05",
        "1.30",
        "1.50",
    )
)
WACHSTUM_JE_JAHR = Decimal("1.08")
KANAL_GEWICHT = {
    "Warenwirtschaft": Decimal("1.0"),
    "TB.One": Decimal("0.6"),
    "Avocado Store": Decimal("0.35"),
}
RETOURENQUOTE = 0.07
# (Name, Reihenfolge, Bezugsobjekt) und Kostenart -> Stufe
STUFEN = (
    ("Artikel", 1, "artikel"),
    ("Bestellung", 2, "bestellung"),
    ("Kanal", 3, "kanal"),
    ("Firma", 4, "firma"),
)
KOSTENART_STUFE = {
    "Wareneinsatz": "Artikel",
    "Versand": "Bestellung",
    "Zahlungsgebühr": "Bestellung",
    "Retoure": "Bestellung",
    "Provision": "Kanal",
    "Miete": "Firma",
    "Personal": "Firma",
    "Software": "Firma",
}
FIXKOSTEN = (
    ("Miete", Decimal("650.00")),
    ("Personal", Decimal("1800.00")),
    ("Software", Decimal("79.00")),
)


def _stammdaten_realistisch() -> tuple[list[Any], dict[str, Any]]:
    stufen = {
        n: Stufe.objects.get_or_create(
            name=n, defaults={"reihenfolge": r, "bezugsobjekt": b}
        )[0]
        for n, r, b in STUFEN
    }
    kostenarten = {}
    for name, stufe in KOSTENART_STUFE.items():
        k, _ = Kostenart.objects.get_or_create(name=name)
        if k.stufe_id != stufen[stufe].pk:
            k.stufe = stufen[stufe]
            k.begruendung = "Demodaten: Stufe nach Prüffrage zugeordnet"
            k.save()
        kostenarten[name] = k
    return list(stufen.values()), kostenarten


def erzeuge_realistisch(
    seed: int, jahr: int, monate: int, zeilen_je_import: int
) -> dict[str, Decimal]:
    """Saison, Wachstum, mehrere Kanäle, Retouren, Wareneinsatz, Provision und Fixkosten.

    Eigener Zufallsstrom: ändert nichts an den Summen des Standardlaufs. Kontrollsummen
    je Art werden zurückgegeben und im Test gepinnt.
    """
    rnd = random.Random(seed)
    _, k = _stammdaten_realistisch()
    kanaele = [Kanal.objects.get_or_create(name=n)[0] for n in KANAELE]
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

    summen = {
        n: Decimal("0.00")
        for n in (
            "umsatz_netto",
            "wareneinsatz",
            "retouren",
            "versand",
            "provision",
            "fixkosten",
        )
    }

    def buche(
        lauf: Import, nr: int, monat_d: datetime, kanal: Kanal, **felder: Any
    ) -> None:
        Datenzeile.objects.create(
            import_lauf=lauf,
            zeile_nr=nr,
            belegzeit=monat_d,
            kanal=kanal,
            basis=Datenzeile.Basis.NETTO,
            steuersatz=Decimal("0.1900"),
            **felder,
        )

    for monat_nr in range(monate):
        jahr_m, monat = jahr + monat_nr // 12, monat_nr % 12 + 1
        ende = calendar.monthrange(jahr_m, monat)[1]
        periode, _ = Periode.objects.get_or_create(
            jahr=jahr_m,
            monat=monat,
            defaults={
                "beginn": datetime(jahr_m, monat, 1, tzinfo=UTC).date(),
                "ende": datetime(jahr_m, monat, ende, tzinfo=UTC).date(),
            },
        )
        faktor = SAISON[monat - 1] * WACHSTUM_JE_JAHR ** (monat_nr // 12)
        for kanal in kanaele:
            n_erloese = int(
                (
                    Decimal(zeilen_je_import) * KANAL_GEWICHT[kanal.name] * faktor
                ).to_integral_value(ROUND_HALF_UP)
            )
            lauf = Import.objects.create(
                periode=periode,
                kanal=kanal,
                quelle=QUELLE,
                datei_name=f"demo_{kanal.name.replace(' ', '_')}_{jahr_m}-{monat:02d}.csv",
                status=Import.Status.UEBERNOMMEN,
                zeilen_warnung=rnd.randint(0, 2),
            )
            nr = 0
            for i in range(1, n_erloese + 1):
                tag = rnd.randint(1, ende)
                art = rnd.choice(artikel)
                menge = Decimal(rnd.randint(1, 4))
                preis = Decimal(rnd.randint(800, 6500)) / 100
                betrag = runde(preis * menge)
                beleg = datetime(jahr_m, monat, tag, 12, tzinfo=UTC)
                nr += 1
                buche(
                    lauf,
                    nr,
                    beleg,
                    kanal,
                    artikel=art,
                    betrag=betrag,
                    menge=menge,
                    bestellnummer=f"DEMO-{jahr_m}{monat:02d}-{kanal.pk}-{i:04d}",
                )
                summen["umsatz_netto"] += betrag
                # Wareneinsatz je Position (Stufe Artikel)
                we = runde((art.einstandspreis or Decimal(0)) * menge)
                nr += 1
                buche(
                    lauf,
                    nr,
                    beleg,
                    kanal,
                    artikel=art,
                    kostenart=k["Wareneinsatz"],
                    betrag=we,
                    menge=menge,
                )
                summen["wareneinsatz"] += we
                if (
                    rnd.random() < RETOURENQUOTE
                ):  # Retoure: Erlösminderung als Kosten, gleicher Artikel
                    ret = runde(betrag * Decimal(rnd.randint(50, 100)) / 100)
                    nr += 1
                    buche(
                        lauf,
                        nr,
                        beleg,
                        kanal,
                        artikel=art,
                        kostenart=k["Retoure"],
                        betrag=ret,
                        menge=menge,
                    )
                    summen["retouren"] += ret
                if rnd.random() < 0.6:  # Versand je Bestellung
                    ver = runde(Decimal(rnd.randint(390, 690)) / 100)
                    nr += 1
                    buche(
                        lauf,
                        nr,
                        beleg,
                        kanal,
                        artikel=art,
                        kostenart=k["Versand"],
                        betrag=ver,
                    )
                    summen["versand"] += ver
            if (
                kanal.name != "Warenwirtschaft"
            ):  # Provision der Marktplätze (Stufe Kanal)
                umsatz_kanal = sum(
                    (z.betrag for z in lauf.zeilen.filter(kostenart__isnull=True)),
                    Decimal(0),
                )
                prov = runde(umsatz_kanal * Decimal("0.12"))
                nr += 1
                buche(
                    lauf,
                    nr,
                    datetime(jahr_m, monat, ende, 12, tzinfo=UTC),
                    kanal,
                    kostenart=k["Provision"],
                    betrag=prov,
                )
                summen["provision"] += prov
            lauf.zeilen_ok = nr
            lauf.save()
            if (
                kanal.name == "Warenwirtschaft"
            ):  # Fixkosten einmal je Monat (Stufe Firma)
                for name, betrag in FIXKOSTEN:
                    extra = (
                        Decimal("1.5")
                        if (name == "Personal" and monat == 12)
                        else Decimal(1)
                    )
                    wert = runde(betrag * extra)
                    nr += 1
                    buche(
                        lauf,
                        nr,
                        datetime(jahr_m, monat, 1, 12, tzinfo=UTC),
                        kanal,
                        kostenart=k[name],
                        betrag=wert,
                    )
                    summen["fixkosten"] += wert
                lauf.zeilen_ok = nr
                lauf.save()
    return summen


class Command(BaseCommand):
    help = "Erzeugt synthetische Demodaten (fester Seed, reproduzierbare Summen)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--jahr", type=int, default=2025)
        parser.add_argument("--monate", type=int, default=3)
        parser.add_argument("--zeilen", type=int, default=50, help="je Import")
        parser.add_argument(
            "--realistisch",
            action="store_true",
            help="Saison, Wachstum, Retouren, Provisionen, Fixkosten (z. B. --monate 24)",
        )

    @transaction.atomic
    def handle(self, *args: Any, **opts: Any) -> None:
        Datenzeile.objects.filter(import_lauf__quelle=QUELLE).delete()
        Import.objects.filter(quelle=QUELLE).delete()
        if not 1 <= opts["monate"] <= 36:
            raise CommandError("--monate muss zwischen 1 und 36 liegen")
        if opts["realistisch"]:
            summen = erzeuge_realistisch(
                opts["seed"], opts["jahr"], opts["monate"], opts["zeilen"]
            )
            self.stdout.write(f"Umsatz netto: {summen['umsatz_netto']}")
            for name in (
                "wareneinsatz",
                "retouren",
                "versand",
                "provision",
                "fixkosten",
            ):
                self.stdout.write(f"{name.capitalize()}: {summen[name]}")
            return
        summen = erzeuge(opts["seed"], opts["jahr"], opts["monate"], opts["zeilen"])
        self.stdout.write(f"Umsatz netto: {summen['umsatz_netto']}")
        self.stdout.write(f"Kosten: {summen['kosten']}")
