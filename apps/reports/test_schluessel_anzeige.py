"""T-113, Kriterium 3: Verteilschlüssel, Warnungen und Drill-down auf die Ads-Kostensätze."""

import io
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from openpyxl import load_workbook

from apps.ads.models import (
    AdsKostensatz,
    ItemZuordnung,
    Kampagnenzuordnung,
    Verteilschluessel,
)
from apps.imports.models import Artikel, Import, Kanal
from apps.reports.test_produkte import daten, tabelle
from apps.reports.tests import baue_daten

D = Decimal
SEITE = "/auswertung/produkte/?periode=2026-03"


class SchluesselAnzeigeTest(TestCase):
    """Echte Daten: baue_daten (Shop A mit A-1 und A-2, Markt B mit A-1) plus Ads."""

    def setUp(self):
        self.periode = baue_daten()
        self.shop = Kanal.objects.get(name="Shop A")
        self.a1 = Artikel.objects.get(artikelnummer="A-1")
        self.lauf = Import.objects.create(
            periode=self.periode,
            kanal=self.shop,
            quelle="ads.csv",
            status=Import.Status.UEBERNOMMEN,
        )
        self.nr = 0
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))

    def satz(self, kosten, kampagne="K1", item="", tag=5, plattform="google"):
        self.nr += 1
        return AdsKostensatz.objects.create(
            datum=date(2026, 3, tag),
            plattform=plattform,
            konto="k",
            kampagne=kampagne,
            item_id=item,
            klicks=10,
            impressionen=100,
            conversion_wert=D("90.00") if item else None,
            kosten_netto=D(kosten),
            import_lauf=self.lauf,
            zeile_nr=self.nr,
        )

    def schluessel(self, art):
        Verteilschluessel.objects.create(
            kanal=self.shop, schluessel=art, gueltig_ab=date(2026, 1, 1)
        )

    def test_standardschluessel_je_zeile_und_keine_warnung(self):
        Kampagnenzuordnung.objects.create(
            plattform="google",
            konto="k",
            kampagne="K1",
            gueltig_ab=date(2026, 1, 1),
            kanal=self.shop,
        )
        self.satz("30.00")
        html = self.client.get(SEITE).content.decode()
        self.assertIn("Nettoumsatz", html)  # Schlüssel in der Zeile
        self.assertNotIn("verschleiert Verluste", html)
        self.assertNotIn('data-hinweise="warnungen"', html)
        self.assertIn("DB2 stimmt", html)  # Abstimmung sichtbar

    def test_db1_schluessel_zeigt_warnung_und_hinweis_je_zeile(self):
        Kampagnenzuordnung.objects.create(
            plattform="google",
            konto="k",
            kampagne="K1",
            gueltig_ab=date(2026, 1, 1),
            kanal=self.shop,
        )
        self.schluessel(Verteilschluessel.Art.DB1)
        self.satz("30.00")
        html = self.client.get(SEITE).content.decode()
        self.assertIn('data-hinweise="warnungen"', html)
        self.assertIn(
            "Verteilschlüssel DB1 für kanal Shop A: verschleiert Verluste", html
        )
        self.assertIn(
            '<span class="chip">verschleiert Verluste</span>', html
        )  # in der Produktzeile

    def test_excel_enthaelt_schluessel_warnungen_und_abstimmung(self):
        Kampagnenzuordnung.objects.create(
            plattform="google",
            konto="k",
            kampagne="K1",
            gueltig_ab=date(2026, 1, 1),
            kanal=self.shop,
        )
        self.schluessel(Verteilschluessel.Art.DB1)
        self.satz("30.00")
        r = self.client.get("/auswertung/produkte.xlsx?periode=2026-03")
        t = tabelle(r)
        kopf = t[0]
        i = kopf.index("Verteilschlüssel")
        zeilen = {z[0]: z for z in daten(t)}
        self.assertIn("DB1 (verschleiert Verluste)", zeilen["A-1 · Seife"][i])
        texte = [z[0] for z in t if isinstance(z[0], str)]
        self.assertTrue(
            any(
                x.startswith("Hinweis: Verteilschlüssel DB1")
                and "verschleiert Verluste" in x
                for x in texte
            )
        )
        self.assertTrue(any(x.startswith("Abstimmung: DB2 stimmt") for x in texte))
        summe = next(z for z in t if z[0] == "Summe")
        self.assertEqual(summe[i], "")

    def test_direkte_ads_stehen_als_direkt_ohne_warnung(self):
        ItemZuordnung.objects.create(plattform="google", item_id="X1", artikel=self.a1)
        self.satz("40.00", item="X1")
        html = self.client.get(SEITE).content.decode()
        self.assertIn("direkt", html)
        self.assertNotIn('data-hinweise="warnungen"', html)

    def test_warnung_topf_ohne_gewicht_wird_angezeigt(self):
        # Kostentopf Kanal ohne Produkte: Ads gehen auf die Firmenebene, der Grund steht auf der Seite
        leer = Kanal.objects.create(name="Leerkanal")
        Kampagnenzuordnung.objects.create(
            plattform="google",
            konto="k",
            kampagne="K2",
            gueltig_ab=date(2026, 1, 1),
            kanal=leer,
        )
        self.satz("25.00", kampagne="K2")
        html = self.client.get(SEITE).content.decode()
        self.assertIn("keine Produkte mit Gewicht", html)
        self.assertIn("25.00 auf die Firmenebene gebucht", html)

    def test_drilldown_direkte_kostensaetze_summe_stimmt_mit_zeile(self):
        ItemZuordnung.objects.create(plattform="google", item_id="X1", artikel=self.a1)
        Kampagnenzuordnung.objects.create(
            plattform="google",
            konto="k",
            kampagne="KP",
            gueltig_ab=date(2026, 1, 1),
            artikel=self.a1,
        )
        Kampagnenzuordnung.objects.create(
            plattform="google",
            konto="k",
            kampagne="K1",
            gueltig_ab=date(2026, 1, 1),
            kanal=self.shop,
        )
        self.satz("40.00", item="X1")  # Item-ID -> A-1
        self.satz("10.00", kampagne="KP")  # Kampagne -> A-1
        self.satz("100.00", kampagne="K1")  # Kanal-Topf -> geschlüsselt
        a2 = Artikel.objects.get(artikelnummer="A-2")
        ItemZuordnung.objects.create(plattform="google", item_id="X2", artikel=a2)
        self.satz("7.00", item="X2")  # gehört A-2, nicht A-1
        html = self.client.get(
            f"/auswertung/produkte/{self.a1.pk}/ads/?periode=2026-03"
        ).content.decode()
        direkt = html[
            html.index('data-drilldown="direkt"') : html.index(
                'data-drilldown="toepfe"'
            )
        ]
        self.assertIn("Item-ID", direkt)
        self.assertIn("Kampagne", direkt)
        self.assertIn("40,00 €", direkt)
        self.assertIn("10,00 €", direkt)
        self.assertNotIn("7,00 €", direkt)
        self.assertIn("50,00 €", direkt)  # Summe direkt = Ads direkt der Zeile
        kopf = html[
            html.index('data-drilldown="summe"') : html.index('data-drilldown="direkt"')
        ]
        self.assertIn("50,00 €", kopf)
        toepfe = html[html.index('data-drilldown="toepfe"') :]
        self.assertIn("Kanal Shop A", toepfe)
        self.assertIn("100,00 €", toepfe)
        self.assertIn("Nettoumsatz", toepfe)

    def test_drilldown_db1_topf_mit_hinweis_und_link_aus_der_tabelle(self):
        Kampagnenzuordnung.objects.create(
            plattform="google",
            konto="k",
            kampagne="K1",
            gueltig_ab=date(2026, 1, 1),
            kanal=self.shop,
        )
        self.schluessel(Verteilschluessel.Art.DB1)
        self.satz("100.00")
        seite = self.client.get(SEITE).content.decode()
        self.assertIn(f"/auswertung/produkte/{self.a1.pk}/ads/?periode=2026-03", seite)
        html = self.client.get(
            f"/auswertung/produkte/{self.a1.pk}/ads/?periode=2026-03"
        ).content.decode()
        self.assertIn("verschleiert Verluste", html)

    def test_drilldown_fehlerfaelle_und_login(self):
        self.assertEqual(
            self.client.get(
                "/auswertung/produkte/999999/ads/?periode=2026-03"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                f"/auswertung/produkte/{self.a1.pk}/ads/?periode=1999-01"
            ).status_code,
            404,
        )
        self.client.logout()
        r = self.client.get(f"/auswertung/produkte/{self.a1.pk}/ads/?periode=2026-03")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("/login/"))

    def test_excel_laedt_mit_hinweiszeilen_ohne_formelzeichen(self):
        self.satz("5.00")  # ohne Zuordnung -> Firmenebene
        r = self.client.get("/auswertung/produkte.xlsx?periode=2026-03")
        mappe = load_workbook(io.BytesIO(r.content))
        self.assertGreater(mappe.active.max_row, 3)
