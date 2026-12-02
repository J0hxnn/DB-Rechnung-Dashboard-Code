from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from apps.imports.models import Datenzeile


def _lauf(**kw: int) -> str:
    out = StringIO()
    call_command("seed_demo", stdout=out, **kw)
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
