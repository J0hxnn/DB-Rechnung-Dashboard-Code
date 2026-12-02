from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.reports.kennzahlen import kennzahlen_der_periode
from apps.reports.models import PlanWert
from apps.reports.plan import plan_setzen
from apps.reports.test_kennzahlen import periode_mit
from calc.formeln import NV

D = Decimal


def anzeige(p):
    return {a.kennzahl.schluessel: a for a in kennzahlen_der_periode(p)}


class PlanIstTest(TestCase):
    def setUp(self):
        self.p = periode_mit(2026, 3, "200.00", "80.00", "50.00")

    def test_ohne_plan_keine_planangaben(self):
        a = anzeige(self.p)["umsatz"]
        self.assertIsNone(a.plan)
        self.assertIsNone(a.gegen_plan)

    def test_abweichung_absolut_und_relativ(self):
        plan_setzen(self.p, "umsatz", D("250.00"))
        a = anzeige(self.p)["umsatz"]
        self.assertEqual(a.plan, D("250.0000"))
        self.assertEqual(a.gegen_plan.absolut, D("-50"))  # Ist − Plan
        self.assertEqual(a.gegen_plan.relativ, D("-0.2"))  # Abweichung / Plan

    def test_plan_null_nur_absolut_kein_fehlerwert(self):
        plan_setzen(self.p, "betriebsergebnis", D("0"))
        a = anzeige(self.p)["betriebsergebnis"]
        self.assertEqual(a.gegen_plan.absolut, D("70"))
        self.assertIs(a.gegen_plan.relativ, NV)

    def test_plan_setzen_ueberschreibt_und_prueft(self):
        plan_setzen(self.p, "db", D("100"))
        plan_setzen(self.p, "db", D("110"))
        self.assertEqual(PlanWert.objects.filter(periode=self.p).count(), 1)
        self.assertEqual(PlanWert.objects.get().betrag, D("110"))
        with self.assertRaises(ValueError):
            plan_setzen(self.p, "gibt_es_nicht", D("1"))
        with self.assertRaises(TypeError):
            plan_setzen(self.p, "db", 1.5)

    def test_seite_zeigt_plan_und_abweichung(self):
        plan_setzen(self.p, "umsatz", D("250.00"))
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))
        html = self.client.get("/?periode=2026-03").content.decode()
        self.assertIn("250,00 €", html)
        self.assertIn("−50,00 € (−20,00 %)", html)
        self.assertEqual(
            html.count("Ist − Plan"), 1
        )  # nur dort, wo ein Plan hinterlegt ist
