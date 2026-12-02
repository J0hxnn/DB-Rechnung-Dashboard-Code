"""T-099 Teil 2: Pauschale gegen Ist aus den Daten, Seite /provision/abgleich/ (synthetisch)."""

import datetime as dt
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.imports.models import (
    Artikel,
    Datenzeile,
    Gebuehrenregel,
    Import,
    Kanal,
    Periode,
)
from apps.provision.abgleich import abgleich_fuer
from apps.provision.models import Provisionsabrechnung, Provisionszeile
from calc.zeit import lokalisiere

D = Decimal


def tag(t: dt.date):
    return lokalisiere(dt.datetime.combine(t, dt.time.min))


class Basis(TestCase):
    def setUp(self) -> None:
        self.kanal = Kanal.objects.create(name="Avocado Store")
        self.periode = Periode.objects.create(
            jahr=2026, monat=11, beginn=dt.date(2026, 11, 1), ende=dt.date(2026, 11, 30)
        )
        self.artikel = Artikel.objects.create(artikelnummer="A-1", bezeichnung="Seife")
        Gebuehrenregel.objects.create(
            kanal=self.kanal,
            art=Gebuehrenregel.Art.PROVISION,
            satz=D("0.1500"),
            gueltig_ab=dt.date(2026, 1, 1),
        )
        self.lauf = Import.objects.create(
            periode=self.periode,
            kanal=self.kanal,
            quelle="wawi",
            status=Import.Status.UEBERNOMMEN,
        )
        self.nr = 0

    def verkauf(
        self,
        bestell,
        betrag,
        menge,
        datum=dt.date(2026, 11, 5),
        position="B1",
        kanal=None,
        lauf=None,
    ):
        self.nr += 1
        return Datenzeile.objects.create(
            import_lauf=lauf or self.lauf,
            zeile_nr=self.nr,
            bestellnummer=bestell,
            position=position,
            belegzeit=tag(datum),
            kanal=kanal or self.kanal,
            artikel=self.artikel,
            betrag=D(betrag),
            basis="brutto",
            steuersatz=D("0.19"),
            menge=D(menge),
        )

    def retoure(self, bestell, menge, datum=dt.date(2026, 11, 20)):
        self.nr += 1
        return Datenzeile.objects.create(
            import_lauf=self.lauf,
            zeile_nr=self.nr,
            bestellnummer=bestell,
            position="RET1",
            belegzeit=tag(datum),
            kanal=self.kanal,
            artikel=self.artikel,
            betrag=D(0),
            basis="brutto",
            steuersatz=D("0.19"),
            menge=D(-menge),
        )

    def abrechnung(self, zeilen, status=Provisionsabrechnung.Status.UEBERNOMMEN, nummer="S1",
                   von=dt.date(2026, 11, 1), bis=dt.date(2026, 11, 30), kanal=None):  # fmt: skip
        a = Provisionsabrechnung.objects.create(
            nummer=nummer,
            kanal=kanal or self.kanal,
            zeitraum_von=von,
            zeitraum_bis=bis,
            status=status,
            datei_name="x.xlsx",
            datei_hash=nummer * 8,
            netto_gesamt=D(0),
            ust_gesamt=D(0),
        )
        for i, (bestell, brutto, abschnitt) in enumerate(zeilen, start=1):
            Provisionszeile.objects.create(
                abrechnung=a,
                zeile_nr=i,
                abschnitt=abschnitt,
                gebucht=dt.date(2026, 11, 6),
                bestellnummer=bestell,
                transaktionstyp="Gutschrift",
                status="Ware verschickt",
                warenwert=D(0),
                provision_satz=D("0.185"),
                ust_satz=D("0.19"),
                provision_brutto=D(brutto),
            )
        return a

    def daten(self):
        # abc12345: 119 brutto, 2 Stück, keine Retoure -> netto 100 -> Pauschale 15,00
        self.verkauf("9999,abc12345", "119.00", "2")
        # def67890: 238 brutto, 2 Stück, 1 retourniert -> netto behalten 100 -> Pauschale 15,00
        self.verkauf("def67890", "238.00", "2")
        self.retoure("def67890", 1)


class PauschaleUndIstTest(Basis):
    def test_pauschale_je_bestellung_nach_der_excel_kette(self):
        self.daten()
        self.abrechnung(
            [("abc12345", "1.19", "versendet"), ("def67890", "1.19", "versendet")]
        )
        a = abgleich_fuer(self.kanal, 2026, 11)
        je = {b.bestellnummer: b.pauschale for b in a.abgleich.bestellungen}
        self.assertEqual(je["def67890"], D("15"))  # Retoure mindert den Erlös
        self.assertEqual(
            je["abc12345"], D("15")
        )  # zweite Nummer der Auftragsnummer passt

    def test_ohne_passende_abrechnung_bleibt_die_ganze_auftragsnummer_der_schluessel(
        self,
    ):
        self.daten()
        je = {
            b.bestellnummer
            for b in abgleich_fuer(self.kanal, 2026, 11).abgleich.bestellungen
        }
        self.assertEqual(je, {"9999,abc12345", "def67890"})

    def test_ist_je_bestellung_netto_ungerundet_mit_erstattung(self):
        self.abrechnung(
            [("abc12345", "26.20", "versendet"), ("def67890", "52.40", "versendet"),
             ("def67890", "-26.20", "rueckabgewickelt")]
        )  # fmt: skip
        a = abgleich_fuer(self.kanal, 2026, 11)
        je = {b.bestellnummer: b.ist for b in a.abgleich.bestellungen}
        self.assertEqual(je["abc12345"], D("26.20") / D("1.19"))
        self.assertEqual(je["def67890"], (D("52.40") - D("26.20")) / D("1.19"))

    def test_nur_uebernommene_abrechnungen_des_monats_zaehlen(self):
        self.abrechnung([("a1", "11.90", "versendet")], nummer="S1")
        self.abrechnung(
            [("a2", "11.90", "versendet")],
            nummer="S2",
            status=Provisionsabrechnung.Status.VORSCHAU,
        )
        self.abrechnung(
            [("a3", "11.90", "versendet")],
            nummer="S3",
            status=Provisionsabrechnung.Status.ZURUECKGENOMMEN,
        )
        self.abrechnung(
            [("a4", "11.90", "versendet")],
            nummer="S4",
            von=dt.date(2026, 10, 1),
            bis=dt.date(2026, 10, 31),
        )
        anderer = Kanal.objects.create(name="Anderer")
        self.abrechnung([("a5", "11.90", "versendet")], nummer="S5", kanal=anderer)
        a = abgleich_fuer(self.kanal, 2026, 11)
        self.assertEqual([b.bestellnummer for b in a.abgleich.bestellungen], ["a1"])
        self.assertEqual(len(a.abrechnungen), 1)

    def test_daten_anderer_kanaele_und_zurueckgenommener_importe_zaehlen_nicht(self):
        anderer = Kanal.objects.create(name="Shopify")
        self.verkauf("shop1", "119.00", "1", kanal=anderer)
        alt = Import.objects.create(
            periode=self.periode,
            kanal=self.kanal,
            quelle="alt",
            status=Import.Status.ZURUECKGENOMMEN,
        )
        self.verkauf("alt1", "119.00", "1", lauf=alt)
        self.assertEqual(abgleich_fuer(self.kanal, 2026, 11).abgleich.bestellungen, ())


class AbgleichTest(Basis):
    def setUp(self) -> None:
        super().setUp()
        self.daten()
        self.abrechnung(
            [("abc12345", "26.20", "versendet"), ("def67890", "52.40", "versendet"),
             ("def67890", "-26.20", "rueckabgewickelt"), ("zzz00000", "11.90", "versendet")]
        )  # fmt: skip
        self.verkauf(
            "ghi11111", "119.00", "1", datum=dt.date(2026, 11, 20)
        )  # im Monat, nicht in der Abrechnung
        self.verkauf(
            "alt22222", "119.00", "1", datum=dt.date(2026, 10, 3)
        )  # anderer Monat

    def test_vergleichbare_nur_nur_ist_nur_pauschale(self):
        a = abgleich_fuer(self.kanal, 2026, 11).abgleich
        self.assertEqual(a.anzahl_vergleichbar, 2)
        self.assertEqual(a.pauschale_vergleichbar, D("30.00"))
        self.assertEqual(
            a.ist_vergleichbar, D("44.03")
        )  # 2 x 22,0168 (je Bestellung ungerundet)
        self.assertEqual(a.differenz_vergleichbar, D("14.03"))
        self.assertEqual((a.anzahl_nur_ist, a.ist_nur), (1, D("10.00")))
        self.assertEqual(
            (a.anzahl_nur_pauschale, a.pauschale_nur), (1, D("15.00"))
        )  # nur Nov, nicht Okt

    def test_nicht_geschaetzt_mit_abrechnung(self):
        self.assertFalse(abgleich_fuer(self.kanal, 2026, 11).abgleich.geschaetzt)

    def test_monat_ohne_abrechnung_ist_geschaetzt(self):
        a = abgleich_fuer(self.kanal, 2026, 10)
        self.assertTrue(a.abgleich.geschaetzt)
        self.assertEqual(
            [b.bestellnummer for b in a.abgleich.bestellungen], ["alt22222"]
        )

    def test_ohne_provisionssatz_gibt_es_einen_hinweis_statt_einer_pauschale(self):
        Gebuehrenregel.objects.all().delete()
        a = abgleich_fuer(self.kanal, 2026, 11)
        self.assertTrue(a.hinweise)
        self.assertIn("Provisionsregel", a.hinweise[0])
        self.assertEqual(a.abgleich.anzahl_vergleichbar, 0)
        self.assertEqual(a.abgleich.anzahl_nur_ist, 3)  # Ist bleibt sichtbar

    def test_satz_gilt_erst_ab_gueltig_ab(self):
        Gebuehrenregel.objects.all().update(gueltig_ab=dt.date(2026, 11, 10))
        a = abgleich_fuer(self.kanal, 2026, 11)
        self.assertTrue(a.hinweise)  # Zeilen vom 5.11. haben noch keinen Satz

    def test_satz_je_belegdatum(self):
        Gebuehrenregel.objects.create(
            kanal=self.kanal,
            art=Gebuehrenregel.Art.PROVISION,
            satz=D("0.1000"),
            gueltig_ab=dt.date(2026, 11, 3),
        )
        a = abgleich_fuer(self.kanal, 2026, 11).abgleich
        je = {b.bestellnummer: b.pauschale for b in a.bestellungen}
        self.assertEqual(je["abc12345"], D("10"))  # Beleg 5.11.: neuer Satz 10 %


class SeiteTest(Basis):
    def setUp(self) -> None:
        super().setUp()
        self.nutzer = get_user_model().objects.create_user("anna", password="x")
        self.client.force_login(self.nutzer)
        self.url = reverse("provision:abgleich")

    def test_login_pflicht(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_seite_zeigt_pauschale_ist_und_den_hinweis_zu_db1(self):
        self.daten()
        self.abrechnung(
            [("abc12345", "26.20", "versendet"), ("zzz00000", "11.90", "versendet")]
        )
        r = self.client.get(self.url, {"kanal": self.kanal.pk, "monat": "2026-11"})
        self.assertEqual(r.status_code, 200)
        for text in (
            "Pauschale",
            "Ist",
            "abc12345",
            "zzz00000",
            "DB1 rechnet weiter mit der Pauschale",
            "2026-11",
        ):
            self.assertContains(r, text)
        self.assertNotContains(r, "geschätzt")

    def test_ohne_abrechnung_steht_geschaetzt_da(self):
        self.daten()
        r = self.client.get(self.url, {"kanal": self.kanal.pk, "monat": "2026-11"})
        self.assertContains(r, "geschätzt")

    def test_standardansicht_ohne_parameter(self):
        self.abrechnung([("abc12345", "26.20", "versendet")])
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "2026-11")  # jüngster Monat mit Abrechnung

    def test_ungueltige_parameter_fuehren_nicht_zum_fehler(self):
        for params in (
            {"monat": "quatsch"},
            {"kanal": "abc"},
            {"kanal": "999999", "monat": "2026-13"},
        ):
            with self.subTest(params=params):
                self.assertEqual(self.client.get(self.url, params).status_code, 200)

    def test_ohne_jede_abrechnung(self):
        self.assertContains(self.client.get(self.url), "noch keine")

    def test_nur_lesend(self):
        self.assertEqual(self.client.post(self.url, {}).status_code, 405)

    def test_link_von_der_liste(self):
        self.assertContains(self.client.get(reverse("provision:liste")), self.url)
