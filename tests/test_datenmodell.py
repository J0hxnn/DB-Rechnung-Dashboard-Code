from datetime import date
from decimal import Decimal

from django.apps import apps
from django.db import models
from django.test import TestCase
from django.utils import timezone

PROJEKT_APPS = ("accounts", "imports", "reports", "ads")


def projekt_modelle():
    for label in PROJEKT_APPS:
        yield from apps.get_app_config(label).get_models()


def finde_floatfelder(modelle):
    return [
        f"{m.__name__}.{f.name}"
        for m in modelle
        for f in m._meta.get_fields()
        if isinstance(f, models.FloatField)
    ]


class KeinFloatTest(TestCase):
    def test_kein_floatfield_in_einem_modell(self):
        self.assertEqual(
            finde_floatfelder(projekt_modelle()), [], "FloatField ist für Geld verboten"
        )

    def test_pruefung_schlaegt_bei_floatfield_an(self):
        # Beweis, dass die Prüfung oben ein FloatField wirklich findet.
        class Probe(models.Model):
            betrag = models.FloatField()

            class Meta:
                app_label = "imports"

        try:
            self.assertEqual(finde_floatfelder([Probe]), ["Probe.betrag"])
        finally:
            apps.all_models["imports"].pop("probe", None)
            apps.clear_cache()

    def test_betragsfelder_sind_decimal_mit_festen_stellen(self):
        from apps.imports.models import Datenzeile

        for name in ("betrag", "steuersatz", "menge"):
            feld = Datenzeile._meta.get_field(name)
            with self.subTest(feld=name):
                self.assertIsInstance(feld, models.DecimalField)
                self.assertIsNotNone(feld.max_digits)
                self.assertIsNotNone(feld.decimal_places)
        self.assertEqual(Datenzeile._meta.get_field("betrag").decimal_places, 2)

    def test_alle_decimalfelder_haben_stellen(self):
        for m in projekt_modelle():
            for f in m._meta.get_fields():
                if isinstance(f, models.DecimalField):
                    with self.subTest(feld=f"{m.__name__}.{f.name}"):
                        self.assertTrue(f.max_digits and f.decimal_places is not None)


class ModelleTest(TestCase):
    def setUp(self):
        from apps.imports.models import Artikel, Import, Kanal, Kostenart, Periode

        self.periode = Periode.objects.create(
            jahr=2026, monat=11, beginn=date(2026, 11, 1), ende=date(2026, 11, 30)
        )
        self.kanal = Kanal.objects.create(name="Avocado Store")
        self.artikel = Artikel.objects.create(
            artikelnummer="A-1", bezeichnung="Seife", einstandspreis=Decimal("1.2345")
        )
        self.kostenart = Kostenart.objects.create(name="Verpackung")
        self.imp = Import.objects.create(
            periode=self.periode, kanal=self.kanal, quelle="synthetisch.csv"
        )

    def test_periode_ist_eindeutig_je_monat(self):
        from django.db import IntegrityError, transaction

        from apps.imports.models import Periode

        with self.assertRaises(IntegrityError), transaction.atomic():
            Periode.objects.create(
                jahr=2026, monat=11, beginn=date(2026, 11, 1), ende=date(2026, 11, 30)
            )

    def test_datenzeile_traegt_import_id_und_exakten_betrag(self):
        from apps.imports.models import Datenzeile

        z = Datenzeile.objects.create(
            import_lauf=self.imp,
            zeile_nr=1,
            bestellnummer="B-1",
            belegzeit=timezone.now(),
            kanal=self.kanal,
            artikel=self.artikel,
            betrag=Decimal("0.10"),
            basis="netto",
            menge=Decimal("1.000"),
        )
        z.refresh_from_db()
        self.assertEqual(z.import_lauf_id, self.imp.id)
        self.assertEqual(z.betrag, Decimal("0.10"))
        summe = sum(
            (
                Datenzeile.objects.create(
                    import_lauf=self.imp,
                    zeile_nr=i + 2,
                    kanal=self.kanal,
                    betrag=Decimal("0.10"),
                    basis="netto",
                    belegzeit=timezone.now(),
                ).betrag
                for i in range(2)
            ),
            z.betrag,
        )
        self.assertEqual(summe, Decimal("0.30"))  # mit float wäre 0.30000000000000004

    def test_zeilennummer_ist_je_import_eindeutig(self):
        from django.db import IntegrityError, transaction

        from apps.imports.models import Datenzeile

        def neu():
            return Datenzeile.objects.create(
                import_lauf=self.imp,
                zeile_nr=1,
                kanal=self.kanal,
                betrag=Decimal(1),
                basis="netto",
                belegzeit=timezone.now(),
            )

        neu()
        with self.assertRaises(IntegrityError), transaction.atomic():
            neu()

    def test_import_loeschen_ist_geschuetzt(self):
        from django.db.models import ProtectedError

        from apps.imports.models import Datenzeile

        Datenzeile.objects.create(
            import_lauf=self.imp,
            zeile_nr=1,
            kanal=self.kanal,
            betrag=Decimal(1),
            basis="netto",
            belegzeit=timezone.now(),
        )
        with self.assertRaises(ProtectedError):
            self.kanal.delete()


class ImportProtokollTest(TestCase):
    """Erweiterung für W4 (T-061 bis T-068): Protokollfelder und Staging."""

    def setUp(self):
        from apps.imports.models import Import, Kanal, Periode

        self.periode = Periode.objects.create(
            jahr=2026, monat=11, beginn=date(2026, 11, 1), ende=date(2026, 11, 30)
        )
        self.kanal = Kanal.objects.create(name="TB.One")
        self.imp = Import.objects.create(
            periode=self.periode, kanal=self.kanal, quelle="synthetisch.csv"
        )

    def test_import_startet_in_vorschau_ohne_zaehler(self):
        from apps.imports.models import Import

        self.assertEqual(self.imp.status, Import.Status.VORSCHAU)
        self.assertEqual(
            (self.imp.zeilen_ok, self.imp.zeilen_warnung, self.imp.zeilen_fehler),
            (0, 0, 0),
        )
        self.assertIsNone(self.imp.nutzer)
        self.assertIsNone(self.imp.uebernommen_am)
        self.assertIsNone(self.imp.zurueckgenommen_am)

    def test_status_werte(self):
        from apps.imports.models import Import

        self.assertEqual(
            [s.value for s in Import.Status],
            ["vorschau", "uebernommen", "zurueckgenommen"],
        )

    def test_protokollfelder_speichern(self):
        from django.contrib.auth import get_user_model

        user = get_user_model().objects.create_user("u1", password="x")
        self.imp.nutzer = user
        self.imp.datei_name = "umsatz.csv"
        self.imp.datei_hash = "a" * 64
        self.imp.datei_pfad = "data/imports/umsatz.csv"
        self.imp.vorlage = "tbone-umsatz"
        self.imp.kontrollsummen = {"summe_netto": "1234.50", "summe_kosten": "10.00"}
        self.imp.save()
        self.imp.refresh_from_db()
        self.assertEqual(self.imp.nutzer, user)
        self.assertEqual(self.imp.kontrollsummen["summe_netto"], "1234.50")

    def test_datei_hash_ist_indiziert(self):
        from apps.imports.models import Import

        self.assertTrue(Import._meta.get_field("datei_hash").db_index)

    def test_importzeile_staging(self):
        from apps.imports.models import Importzeile

        z = Importzeile.objects.create(
            import_lauf=self.imp,
            zeile_nr=1,
            rohwerte={"betrag": "19.99", "bestellnummer": "B-1"},
            status=Importzeile.Status.WARNUNG,
            meldungen=["Steuersatz fehlt, 19 % angenommen"],
        )
        z.refresh_from_db()
        self.assertEqual(z.rohwerte["betrag"], "19.99")
        self.assertEqual(z.status, "warnung")

    def test_importzeile_status_werte(self):
        from apps.imports.models import Importzeile

        self.assertEqual(
            [s.value for s in Importzeile.Status], ["ok", "warnung", "fehler"]
        )

    def test_importzeile_nr_je_import_eindeutig(self):
        from django.db import IntegrityError, transaction

        from apps.imports.models import Importzeile

        Importzeile.objects.create(import_lauf=self.imp, zeile_nr=1, rohwerte={})
        with self.assertRaises(IntegrityError), transaction.atomic():
            Importzeile.objects.create(import_lauf=self.imp, zeile_nr=1, rohwerte={})

    def test_datenzeile_hat_position_und_schluesselindex(self):
        from apps.imports.models import Datenzeile

        self.assertEqual(Datenzeile._meta.get_field("position").default, "")
        namen = [tuple(i.fields) for i in Datenzeile._meta.indexes]
        self.assertIn(("kanal", "bestellnummer", "position"), namen)


class ImportZuordnungTest(TestCase):
    def test_zuordnung_ist_json_mit_default_dict(self):
        from apps.imports.models import Import, Kanal, Periode

        periode = Periode.objects.create(
            jahr=2026, monat=11, beginn=date(2026, 11, 1), ende=date(2026, 11, 30)
        )
        kanal = Kanal.objects.create(name="Avocado Store")
        imp = Import.objects.create(periode=periode, kanal=kanal, quelle="x.csv")
        self.assertEqual(imp.zuordnung, {})
        imp.zuordnung = {"betrag": "Gesamtpreis", "bestellnummer": "Bestell-Nr."}
        imp.save()
        imp.refresh_from_db()
        self.assertEqual(imp.zuordnung["betrag"], "Gesamtpreis")
