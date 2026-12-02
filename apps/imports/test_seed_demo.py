from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models import Sum
from django.test import TestCase

from apps.imports.models import Datenzeile, Import, Kostenart, Periode
from apps.imports.stufen import pruefe_periode


def _lauf(*args: str, **kw: int) -> str:
    out = StringIO()
    call_command("seed_demo", *args, stdout=out, **kw)
    return out.getvalue()


class SeedDemoTest(TestCase):
    def test_summen_reproduzierbar_und_gepinnt(self) -> None:
        erster = _lauf()
        zweiter = _lauf()
        self.assertEqual(erster, zweiter)
        self.assertEqual(Datenzeile.objects.count(), 3 * 3 * 50)
        self.assertEqual(erster, "Umsatz netto: 46397.61\nKosten: 9011.56\n")

    def test_anderer_seed_andere_summen(self) -> None:
        self.assertNotEqual(_lauf(seed=1), _lauf(seed=2))

    def test_betraege_sind_decimal(self) -> None:
        _lauf()
        self.assertIsInstance(Datenzeile.objects.first().betrag, Decimal)  # type: ignore[union-attr]


REALISTISCH = ("--realistisch", "--monate", "24")
GEPINNT_24 = (
    "Umsatz netto: 225157.56\n"
    "Wareneinsatz: 104184.33\n"
    "Retouren: 12788.66\n"
    "Versand: 8113.90\n"
    "Provision: 13321.55\n"
    "Fixkosten: 62496.00\n"
)


class SeedDemoRealistischTest(TestCase):
    """24 Monate mit Saison, Wachstum, mehreren Kanälen, Retouren und Fixkosten (T-020)."""

    def test_summen_gepinnt_und_reproduzierbar(self) -> None:
        erster = _lauf(*REALISTISCH)
        self.assertEqual(erster, GEPINNT_24)
        zeilen = Datenzeile.objects.count()
        self.assertEqual(
            _lauf(*REALISTISCH), GEPINNT_24
        )  # zweiter Lauf ersetzt, gleiche Summen
        self.assertEqual(Datenzeile.objects.count(), zeilen)
        self.assertEqual(zeilen, 6729)

    def test_zwei_jahre_in_24_perioden(self) -> None:
        _lauf(*REALISTISCH)
        self.assertEqual(Periode.objects.count(), 24)
        erste, letzte = Periode.objects.first(), Periode.objects.last()
        self.assertEqual((erste.jahr, erste.monat), (2025, 1))  # type: ignore[union-attr]
        self.assertEqual((letzte.jahr, letzte.monat), (2026, 12))  # type: ignore[union-attr]
        self.assertEqual(Import.objects.count(), 24 * 3)
        self.assertEqual(letzte.ende.day, 31)  # type: ignore[union-attr]

    def _umsatz(self, jahr: int, monat: int) -> Decimal:
        summe = Datenzeile.objects.filter(
            import_lauf__periode__jahr=jahr,
            import_lauf__periode__monat=monat,
            kostenart__isnull=True,
        ).aggregate(s=Sum("betrag"))["s"]
        return Decimal(summe)

    def test_saison_und_wachstum(self) -> None:
        _lauf(*REALISTISCH)
        self.assertGreater(
            self._umsatz(2025, 12), self._umsatz(2025, 7)
        )  # Weihnachten > Sommerloch
        self.assertGreater(
            self._umsatz(2026, 12), self._umsatz(2025, 12)
        )  # Vorjahresvergleich: Wachstum
        self.assertGreater(self._umsatz(2026, 3), self._umsatz(2025, 3))

    def test_kanaele_haben_unterschiedliches_gewicht(self) -> None:
        _lauf(*REALISTISCH)
        je_kanal = {
            z["kanal__name"]: z["s"]
            for z in Datenzeile.objects.filter(kostenart__isnull=True)
            .values("kanal__name")
            .annotate(s=Sum("betrag"))
        }
        self.assertEqual(len(je_kanal), 3)
        self.assertGreater(je_kanal["Warenwirtschaft"], je_kanal["TB.One"])
        self.assertGreater(je_kanal["TB.One"], je_kanal["Avocado Store"])

    def test_retouren_und_fixkosten_vorhanden(self) -> None:
        _lauf(*REALISTISCH)
        self.assertTrue(Datenzeile.objects.filter(kostenart__name="Retoure").exists())
        fix = Datenzeile.objects.filter(kostenart__name="Miete")
        self.assertEqual(fix.count(), 24)  # einmal je Monat
        self.assertEqual({z.betrag for z in fix}, {Decimal("650.00")})
        dezember = Datenzeile.objects.get(
            kostenart__name="Personal",
            import_lauf__periode__jahr=2025,
            import_lauf__periode__monat=12,
        )
        self.assertEqual(dezember.betrag, Decimal("2700.00"))  # Weihnachtsgeld 1,5 x

    def test_alle_kostenarten_haben_eine_stufe(self) -> None:
        _lauf(*REALISTISCH)
        self.assertFalse(Kostenart.objects.filter(stufe__isnull=True).exists())
        for periode in Periode.objects.all():
            pruefe_periode(periode)  # wirft, wenn eine Zuordnung fehlt

    def test_betraege_cent_genau_und_decimal(self) -> None:
        _lauf(*REALISTISCH)
        for z in Datenzeile.objects.all()[:200]:
            self.assertIsInstance(z.betrag, Decimal)
            self.assertEqual(z.betrag, z.betrag.quantize(Decimal("0.01")))

    def test_standardlauf_bleibt_unveraendert_auch_ueber_zwoelf_monate(self) -> None:
        _lauf(monate=14)
        self.assertEqual(Periode.objects.count(), 14)
        self.assertTrue(Periode.objects.filter(jahr=2026, monat=2).exists())

    def test_monate_grenzen(self) -> None:
        for wert in (0, 37):
            with self.assertRaises(CommandError):
                _lauf(monate=wert)
