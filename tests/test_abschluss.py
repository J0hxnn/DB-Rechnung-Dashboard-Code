from datetime import UTC, date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from django.test import TestCase

from apps.imports import abschluss as abschluss_modul
from apps.imports.abschluss import (
    AbschlussFehler,
    PeriodeAbgeschlossen,
    abschliessen,
    abschlusshindernisse,
    abweichungen,
    gespeicherter_stand,
    ist_offen,
    pruefe_offen,
    registriere_pruefung,
    wiederoeffnen,
)
from apps.imports.models import (
    Artikel,
    Datenzeile,
    Einstandspreis,
    Gebuehrenregel,
    Import,
    Importzeile,
    Kanal,
    Kostenart,
    Periode,
    Periodenabschluss,
    Stufe,
)

D = Decimal


class AbschlussTest(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("anna", password="x")
        self.periode = Periode.objects.create(
            jahr=2026, monat=3, beginn=date(2026, 3, 1), ende=date(2026, 3, 31)
        )
        self.spaeter = Periode.objects.create(
            jahr=2026, monat=4, beginn=date(2026, 4, 1), ende=date(2026, 4, 30)
        )
        self.kanal = Kanal.objects.create(name="Shop")
        self.artikel = Artikel.objects.create(
            artikelnummer="A-1", bezeichnung="Seife", einstandspreis=D("1.0000")
        )
        self.stufe = Stufe.objects.create(
            name="Artikel", reihenfolge=1, bezugsobjekt="artikel"
        )
        self.kostenart = Kostenart.objects.create(
            name="Wareneinsatz",
            stufe=self.stufe,
            begruendung="fällt mit dem Artikel weg",
        )
        self.lauf = Import.objects.create(
            periode=self.periode,
            kanal=self.kanal,
            quelle="t.csv",
            status=Import.Status.UEBERNOMMEN,
        )
        Datenzeile.objects.create(
            import_lauf=self.lauf,
            zeile_nr=1,
            belegzeit=datetime(2026, 3, 5, tzinfo=UTC),
            kanal=self.kanal,
            artikel=self.artikel,
            kostenart=self.kostenart,
            betrag=D("10.00"),
            basis="netto",
        )

    def test_neue_periode_ist_offen(self):
        self.assertTrue(ist_offen(self.periode))
        self.assertTrue(ist_offen(self.periode.pk))
        pruefe_offen(self.periode)

    def test_abschliessen_speichert_stand_und_sperrt(self):
        a = abschliessen(self.periode, self.user)
        self.assertEqual(a.aktion, "abgeschlossen")
        self.assertEqual(a.nutzer_name, "anna")
        self.assertFalse(ist_offen(self.periode))
        self.assertTrue(ist_offen(self.spaeter))  # andere Periode unberührt
        with self.assertRaisesMessage(
            PeriodeAbgeschlossen, "Periode ist abgeschlossen"
        ):
            pruefe_offen(self.periode)
        stand = gespeicherter_stand(self.periode)
        self.assertEqual(stand["datenzeilen"], 1)
        self.assertEqual(stand["summe_betrag"], "10.00")
        self.assertEqual(stand["importe"], [self.lauf.pk])

    def test_doppelt_abschliessen_abgelehnt(self):
        abschliessen(self.periode, self.user)
        with self.assertRaises(AbschlussFehler):
            abschliessen(self.periode, self.user)

    def test_vorschau_import_verhindert_abschluss(self):
        Import.objects.create(
            periode=self.periode,
            kanal=self.kanal,
            quelle="v.csv",
            status=Import.Status.VORSCHAU,
        )
        with self.assertRaises(AbschlussFehler):
            abschliessen(self.periode, self.user)
        self.assertTrue(ist_offen(self.periode))

    def test_import_und_zeilen_gesperrt(self):
        abschliessen(self.periode, self.user)
        with self.assertRaises(PeriodeAbgeschlossen):
            Import.objects.create(
                periode=self.periode, kanal=self.kanal, quelle="neu.csv"
            )
        self.lauf.status = Import.Status.ZURUECKGENOMMEN
        with self.assertRaises(PeriodeAbgeschlossen):  # Rücknahme
            self.lauf.save()
        with self.assertRaises(PeriodeAbgeschlossen):
            Datenzeile.objects.create(
                import_lauf=self.lauf,
                zeile_nr=2,
                belegzeit=datetime(2026, 3, 6, tzinfo=UTC),
                kanal=self.kanal,
                betrag=D("1.00"),
                basis="netto",
            )
        with self.assertRaises(PeriodeAbgeschlossen):
            Importzeile.objects.create(import_lauf=self.lauf, zeile_nr=9)
        z = Datenzeile.objects.get()
        with self.assertRaises(PeriodeAbgeschlossen), transaction.atomic():
            z.delete()
        self.assertEqual(Datenzeile.objects.count(), 1)

    def test_import_in_anderer_periode_bleibt_moeglich(self):
        abschliessen(self.periode, self.user)
        Import.objects.create(periode=self.spaeter, kanal=self.kanal, quelle="apr.csv")

    def test_stammdaten_mit_wirkung_gesperrt(self):
        abschliessen(self.periode, self.user)
        # Einstandspreis ab 01.03. wirkt auf März; ab 01.05. nicht
        with self.assertRaises(PeriodeAbgeschlossen):
            Einstandspreis.objects.create(
                artikel=self.artikel, gueltig_ab=date(2026, 3, 1), preis=D("2.0000")
            )
        Einstandspreis.objects.create(
            artikel=self.artikel, gueltig_ab=date(2026, 5, 1), preis=D("2.0000")
        )
        with self.assertRaises(PeriodeAbgeschlossen):
            Gebuehrenregel.objects.create(
                kanal=self.kanal,
                art="provision",
                satz=D("0.1000"),
                gueltig_ab=date(2026, 1, 1),
            )
        # Kostenart-Stufe: genutzt in März -> gesperrt
        andere = Stufe.objects.create(name="Kanal", reihenfolge=2, bezugsobjekt="kanal")
        self.kostenart.stufe = andere
        with self.assertRaises(PeriodeAbgeschlossen):
            self.kostenart.save()
        self.stufe.name = "Artikelstufe"
        with self.assertRaises(PeriodeAbgeschlossen):
            self.stufe.save()
        self.artikel.einstandspreis = D("9.0000")
        with self.assertRaises(PeriodeAbgeschlossen):
            self.artikel.save()

    def test_unbeteiligte_stammdaten_bleiben_aenderbar(self):
        abschliessen(self.periode, self.user)
        ungenutzt = Kostenart.objects.create(name="Neu", stufe=self.stufe)
        ungenutzt.begruendung = "andere"
        ungenutzt.save()
        self.artikel.bezeichnung = "Seife neu"  # kosmetisch
        self.artikel.save()

    def test_wiederoeffnen_nur_mit_begruendung_und_protokolliert(self):
        abschliessen(self.periode, self.user)
        for grund in ("", "   "):
            with self.assertRaises(AbschlussFehler):
                wiederoeffnen(self.periode, self.user, grund)
        self.assertFalse(ist_offen(self.periode))
        w = wiederoeffnen(self.periode, self.user, "Korrektur Retoure")
        self.assertEqual(
            (w.aktion, w.begruendung, w.nutzer_name),
            ("wiedergeoeffnet", "Korrektur Retoure", "anna"),
        )
        self.assertTrue(ist_offen(self.periode))
        self.assertEqual(
            Periodenabschluss.objects.filter(periode=self.periode).count(), 2
        )
        with self.assertRaises(AbschlussFehler):
            wiederoeffnen(self.periode, self.user, "nochmal")  # ist schon offen
        Import.objects.create(
            periode=self.periode, kanal=self.kanal, quelle="neu.csv"
        )  # wieder möglich

    def test_stand_bleibt_reproduzierbar(self):
        abschliessen(self.periode, self.user)
        self.assertEqual(abweichungen(self.periode), [])
        # nach dem Wiederöffnen und einer Änderung weicht die Neuberechnung ab, der Stand nicht
        wiederoeffnen(self.periode, self.user, "Korrektur")
        stand_vorher = gespeicherter_stand(self.periode)
        Datenzeile.objects.filter(pk=Datenzeile.objects.get().pk).update(
            betrag=D("99.00")
        )
        self.assertEqual(gespeicherter_stand(self.periode), stand_vorher)
        self.assertTrue(any("summe_betrag" in a for a in abweichungen(self.periode)))

    def test_betraege_im_stand_sind_strings(self):
        abschliessen(self.periode, self.user)
        stand = gespeicherter_stand(self.periode)
        self.assertIsInstance(stand["summe_betrag"], str)

    def test_nie_abgeschlossen(self):
        self.assertIsNone(gespeicherter_stand(self.periode))
        self.assertEqual(abweichungen(self.periode), ["Nie abgeschlossen"])

    def test_befehle(self):
        call_command("periode_abschliessen", "2026-03", "--nutzer", "anna")
        self.assertFalse(ist_offen(self.periode))
        with self.assertRaises(CommandError):
            call_command("periode_abschliessen", "2026-03")
        with self.assertRaises(CommandError):
            call_command("periode_abschliessen", "2099-01")
        with self.assertRaises(CommandError):
            call_command("periode_abschliessen", "murks")
        call_command(
            "periode_wiederoeffnen", "2026-03", "--grund", "Test", "--nutzer", "anna"
        )
        self.assertTrue(ist_offen(self.periode))
        with self.assertRaises(CommandError):
            call_command("periode_wiederoeffnen", "2026-03", "--grund", "noch mal")

    def test_ohne_nutzer_protokoll_ohne_namen(self):
        a = abschliessen(self.periode, None)
        self.assertEqual((a.nutzer, a.nutzer_name), (None, ""))

    def test_registrierte_pruefung_kann_den_abschluss_blockieren(self):
        def blockiert(periode):
            return ["Ads: 5,00 € nicht zugeordnet."]

        alt = list(abschluss_modul._PRUEFUNGEN)
        self.addCleanup(
            lambda: abschluss_modul._PRUEFUNGEN.__setitem__(slice(None), alt)
        )
        registriere_pruefung(blockiert)
        registriere_pruefung(blockiert)  # doppeltes Anmelden zählt einmal
        self.assertEqual(
            abschlusshindernisse(self.periode), ["Ads: 5,00 € nicht zugeordnet."]
        )
        with self.assertRaisesMessage(AbschlussFehler, "nicht zugeordnet"):
            abschliessen(self.periode, self.user)
        self.assertTrue(ist_offen(self.periode))  # nichts gespeichert
        self.assertEqual(Periodenabschluss.objects.count(), 0)

    def test_pruefung_ohne_meldung_laesst_abschliessen(self):
        alt = list(abschluss_modul._PRUEFUNGEN)
        self.addCleanup(
            lambda: abschluss_modul._PRUEFUNGEN.__setitem__(slice(None), alt)
        )
        registriere_pruefung(lambda periode: [])
        abschliessen(self.periode, self.user)
        self.assertFalse(ist_offen(self.periode))
