from decimal import Decimal
from unittest import TestCase as PlainTestCase

from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase

from calc.stufen import StufenFehler, Zuordnung, db_je_stufe, kostenarten_je_stufe

D = Decimal


class KostenartenJeStufeTest(PlainTestCase):
    def test_jede_stufe_zeigt_ihre_kostenarten(self):
        z = [
            Zuordnung("Wareneinsatz", "DB I", "g"),
            Zuordnung("Verpackung", "DB I", "g"),
            Zuordnung("Miete", "Firma", "g"),
        ]
        self.assertEqual(
            kostenarten_je_stufe(z, ["DB I", "DB II", "Firma"]),
            {"DB I": ["Verpackung", "Wareneinsatz"], "DB II": [], "Firma": ["Miete"]},
        )

    def test_reihenfolge_der_stufen_bleibt_erhalten(self):
        ergebnis = kostenarten_je_stufe([], ["B", "A"])
        self.assertEqual(list(ergebnis), ["B", "A"])

    def test_unbekannte_stufe_wird_abgelehnt(self):
        with self.assertRaises(StufenFehler):
            kostenarten_je_stufe([Zuordnung("X", "Unbekannt", "g")], ["DB I"])

    def test_kostenart_ohne_stufe_wird_abgelehnt(self):
        with self.assertRaises(StufenFehler):
            kostenarten_je_stufe([Zuordnung("X", None, "g")], ["DB I"])


class DbJeStufeTest(PlainTestCase):
    reihenfolge = ["DB I", "DB II", "Betriebsergebnis"]  # noqa: RUF012

    def test_kaskade_zieht_stufe_fuer_stufe_ab(self):
        ergebnis = db_je_stufe(
            D("1000.00"),
            {"Wareneinsatz": D("400.00"), "Porto": D("100.00"), "Miete": D("200.00")},
            {"Wareneinsatz": "DB I", "Porto": "DB II", "Miete": "Betriebsergebnis"},
            self.reihenfolge,
        )
        self.assertEqual([e.stufe for e in ergebnis], self.reihenfolge)
        self.assertEqual(
            [e.kosten for e in ergebnis], [D("400.00"), D("100.00"), D("200.00")]
        )
        self.assertEqual(
            [e.db for e in ergebnis], [D("600.00"), D("500.00"), D("300.00")]
        )

    def test_stufe_ohne_kosten_gibt_db_unveraendert_weiter(self):
        ergebnis = db_je_stufe(
            D("100"), {"A": D("30")}, {"A": "DB I"}, self.reihenfolge
        )
        self.assertEqual([e.db for e in ergebnis], [D("70"), D("70"), D("70")])

    def test_mehrere_kostenarten_je_stufe_werden_summiert(self):
        ergebnis = db_je_stufe(
            D("100"), {"A": D("10"), "B": D("5")}, {"A": "DB I", "B": "DB I"}, ["DB I"]
        )
        self.assertEqual(ergebnis[0].kosten, D("15"))

    def test_kostenart_ohne_stufe_blockiert(self):
        with self.assertRaises(StufenFehler) as ctx:
            db_je_stufe(D("100"), {"A": D("10")}, {}, self.reihenfolge)
        self.assertEqual(ctx.exception.ohne_stufe, ["A"])

    def test_kostenart_in_unbekannter_stufe_blockiert(self):
        with self.assertRaises(StufenFehler):
            db_je_stufe(
                D("100"), {"A": D("10")}, {"A": "Gibt es nicht"}, self.reihenfolge
            )

    def test_ohne_stufen_und_kosten(self):
        self.assertEqual(db_je_stufe(D("100"), {}, {}, []), [])

    def test_letzte_stufe_stimmt_mit_der_einstufigen_sicht_ueberein(self):
        from calc.abstimmung import pruefe_einstufig_mehrstufig

        kosten = {"A": D("400.00"), "B": D("100.00"), "C": D("200.00")}
        zuordnung = {"A": "DB I", "B": "DB II", "C": "Betriebsergebnis"}
        ergebnis = db_je_stufe(D("1000.00"), kosten, zuordnung, self.reihenfolge)
        r = pruefe_einstufig_mehrstufig(
            D("1000.00"), sum(kosten.values(), D(0)), [e.kosten for e in ergebnis]
        )
        self.assertTrue(r.ok)
        self.assertEqual(r.mehrstufig, ergebnis[-1].db)


class StufeModellTest(TestCase):
    def test_stufen_sind_konfiguration_in_der_datenbank(self):
        from apps.imports.models import Stufe

        Stufe.objects.create(
            name="DB I", reihenfolge=1, bezugsobjekt=Stufe.Bezug.ARTIKEL
        )
        Stufe.objects.create(
            name="DB II", reihenfolge=2, bezugsobjekt=Stufe.Bezug.BESTELLUNG
        )
        self.assertEqual([s.name for s in Stufe.objects.all()], ["DB I", "DB II"])

    def test_bezugsobjekte(self):
        from apps.imports.models import Stufe

        self.assertEqual(
            [b.value for b in Stufe.Bezug],
            ["artikel", "bestellung", "kanal", "bereich", "firma"],
        )

    def test_name_und_reihenfolge_sind_eindeutig(self):
        from apps.imports.models import Stufe

        Stufe.objects.create(name="DB I", reihenfolge=1, bezugsobjekt="artikel")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Stufe.objects.create(name="DB I", reihenfolge=2, bezugsobjekt="artikel")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Stufe.objects.create(name="Anders", reihenfolge=1, bezugsobjekt="artikel")

    def test_kostenart_hat_genau_eine_stufe(self):
        from apps.imports.models import Kostenart, Stufe

        s = Stufe.objects.create(name="DB I", reihenfolge=1, bezugsobjekt="artikel")
        k = Kostenart.objects.create(name="Verpackung", stufe=s)
        self.assertEqual(list(s.kostenarten.all()), [k])
        self.assertEqual(Kostenart._meta.get_field("stufe").many_to_one, True)

    def test_stufe_mit_kostenarten_ist_gegen_loeschen_geschuetzt(self):
        from django.db.models import ProtectedError

        from apps.imports.models import Kostenart, Stufe

        s = Stufe.objects.create(name="DB I", reihenfolge=1, bezugsobjekt="artikel")
        Kostenart.objects.create(name="Verpackung", stufe=s)
        with self.assertRaises(ProtectedError):
            s.delete()

    def test_pruefe_periode_nutzt_die_stufe_aus_der_datenbank(self):
        from datetime import date

        from django.utils import timezone

        from apps.imports.models import (
            Datenzeile,
            Import,
            Kanal,
            Kostenart,
            Periode,
            Stufe,
        )
        from apps.imports.stufen import pruefe_periode

        periode = Periode.objects.create(
            jahr=2026, monat=11, beginn=date(2026, 11, 1), ende=date(2026, 11, 30)
        )
        kanal = Kanal.objects.create(name="K")
        imp = Import.objects.create(
            periode=periode, kanal=kanal, quelle="x", status=Import.Status.UEBERNOMMEN
        )
        k = Kostenart.objects.create(
            name="Verpackung", begruendung="Fällt mit dem Artikel weg."
        )
        Datenzeile.objects.create(
            import_lauf=imp,
            zeile_nr=1,
            kanal=kanal,
            kostenart=k,
            betrag=D("1.00"),
            basis="netto",
            belegzeit=timezone.now(),
        )
        with self.assertRaises(StufenFehler):
            pruefe_periode(periode)
        k.stufe = Stufe.objects.create(
            name="DB I", reihenfolge=1, bezugsobjekt="artikel"
        )
        k.save()
        pruefe_periode(periode)

    def test_stufenuebersicht_je_stufe(self):
        from apps.imports.models import Kostenart, Stufe
        from apps.imports.stufen import stufenuebersicht

        s1 = Stufe.objects.create(name="DB I", reihenfolge=1, bezugsobjekt="artikel")
        Stufe.objects.create(name="DB II", reihenfolge=2, bezugsobjekt="bestellung")
        Kostenart.objects.create(name="Wareneinsatz", stufe=s1)
        self.assertEqual(stufenuebersicht(), {"DB I": ["Wareneinsatz"], "DB II": []})


VORHER = [("imports", "0006_stammdaten_gueltigkeit")]
NACHHER = [("imports", "0009_kostenart_stufe_alt_entfernen")]


class DatenmigrationTest(TransactionTestCase):
    """Alte Textstufen werden in Stufen-Datensätze überführt."""

    def test_namen_werden_zu_stufen(self):
        executor = MigrationExecutor(connection)
        executor.migrate(VORHER)
        alt = executor.loader.project_state(VORHER).apps
        Kostenart = alt.get_model("imports", "Kostenart")
        Kostenart.objects.create(name="Wareneinsatz", stufe="DB I")
        Kostenart.objects.create(name="Porto", stufe="DB I")
        Kostenart.objects.create(name="Miete", stufe="Firma")
        Kostenart.objects.create(name="Offen", stufe="")

        executor = MigrationExecutor(connection)
        executor.migrate(NACHHER)
        neu = executor.loader.project_state(NACHHER).apps
        Kostenart = neu.get_model("imports", "Kostenart")
        Stufe = neu.get_model("imports", "Stufe")
        self.assertEqual(
            sorted(Stufe.objects.values_list("name", flat=True)), ["DB I", "Firma"]
        )
        self.assertEqual(
            sorted(Stufe.objects.values_list("reihenfolge", flat=True)), [1, 2]
        )
        self.assertEqual(Kostenart.objects.get(name="Porto").stufe.name, "DB I")
        self.assertEqual(Kostenart.objects.get(name="Miete").stufe.name, "Firma")
        self.assertIsNone(Kostenart.objects.get(name="Offen").stufe)
