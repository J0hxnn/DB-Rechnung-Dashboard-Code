"""T-049: calc/ ist reine Rechenlogik: nur Decimal, keine DB, kein Django."""

import ast
from pathlib import Path
from unittest import TestCase

CALC = Path(__file__).resolve().parent.parent / "calc"

VERBOTENE_MODULE = {
    "django",
    "psycopg",
    "psycopg2",
    "sqlite3",
    "sqlalchemy",
    "apps",
    "config",
    "numpy",
    "pandas",
}


def verstoesse(quelltext: str) -> list[str]:
    """Findet Django-/DB-Importe, float-Literale und float()-Aufrufe."""
    gefunden = []
    for knoten in ast.walk(ast.parse(quelltext)):
        if isinstance(knoten, ast.Import):
            namen = [a.name for a in knoten.names]
        elif isinstance(knoten, ast.ImportFrom):
            namen = [knoten.module or ""]
        else:
            namen = []
        for name in namen:
            if name.split(".")[0] in VERBOTENE_MODULE:
                gefunden.append(f"Import {name} (Zeile {knoten.lineno})")
        if isinstance(knoten, ast.Constant) and isinstance(knoten.value, float):
            gefunden.append(f"float-Literal {knoten.value} (Zeile {knoten.lineno})")
        if isinstance(knoten, ast.Name) and knoten.id == "float":
            gefunden.append(f"float (Zeile {knoten.lineno})")
    return gefunden


class ScannerTest(TestCase):
    """Beweist, dass die Prüfung Verstöße wirklich findet."""

    def test_findet_django_import(self):
        self.assertTrue(verstoesse("import django"))
        self.assertTrue(verstoesse("from django.db import models"))

    def test_findet_datenbank_import(self):
        self.assertTrue(verstoesse("import sqlite3"))
        self.assertTrue(verstoesse("from psycopg import connect"))

    def test_findet_projekt_import(self):
        self.assertTrue(verstoesse("from apps.imports.models import Datenzeile"))

    def test_findet_float(self):
        self.assertTrue(verstoesse("x = 0.1"))
        self.assertTrue(verstoesse("x = float(a)"))

    def test_laesst_decimal_code_durch(self):
        self.assertEqual(
            verstoesse("from decimal import Decimal\nx = Decimal('0.1') * 2"), []
        )


class CalcIstReinTest(TestCase):
    def test_calc_hat_dateien(self):
        self.assertGreaterEqual(len(list(CALC.glob("*.py"))), 4)

    def test_kein_django_keine_db_kein_float_in_calc(self):
        for datei in sorted(CALC.glob("*.py")):
            with self.subTest(datei=datei.name):
                self.assertEqual(verstoesse(datei.read_text()), [])
