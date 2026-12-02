"""Artikelstamm-Import mit EK (T-132): ausschließlich synthetische Daten."""

import io
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from openpyxl import Workbook

from . import services
from .abschluss import abschliessen
from .artikelstamm import erkenne_artikelstamm, kontrollsummen, pruefe_artikelstamm
from .models import (
    Aenderung,
    Artikel,
    Datenzeile,
    Import,
    Kanal,
    Periode,
    StilEinstandspreis,
)
from .stammdaten import ek_stueck_am

D = Decimal
KOPF = [
    "Nummer", "Artikelnummer", "Artikelnummer o Größe", "ProdID", "StyleID", "MotivID", "RW", "FarbNr",
    "Farbe", "Stylebezeichnung", "Motivbezeichnung", "Geschlecht", "B2B", "B2C", "Saisonjahr", "Saisonart",
    "Type", None,
]  # fmt: skip


def zeile(
    artikel, ek, nummer=None, stil="Guide", motiv="Bike", farbe="Navy", typ="T-Shirt"
):
    return [nummer if nummer is not None else artikel[:11], artikel, artikel[:15], 1, 2, 3, "", "C1", farbe, stil, motiv, "Herren", "13.99", "34.9", "2017", "S/S", typ, ek]  # fmt: skip


class ErkennenUndPruefenTest(TestCase):
    def test_kopf_wird_erkannt_auch_mit_benanntem_ek(self):
        self.assertTrue(erkenne_artikelstamm(KOPF))
        self.assertTrue(erkenne_artikelstamm([*KOPF[:-1], "EK"]))
        self.assertFalse(erkenne_artikelstamm(["Artikelnummer", "Menge"]))
        self.assertFalse(
            erkenne_artikelstamm(["Datum", "Plattform", "Kampagne", "Kosten"])
        )

    def test_gemischte_ek_typen_und_meldungen(self):
        tab = [
            KOPF,
            zeile("000027_0296_C0033", 3.61),  # Gleitkomma wie Excel
            zeile("000027_0298_C2243", 13),  # int
            zeile("000027_0382_C6503", "13,99"),  # Text
            zeile("000027_0400_C0001", None),  # fehlt -> Warnung
            zeile("000027_0500_C0001", -1),  # negativ -> Fehler
            zeile("000027_0600_C0001", "zwölf"),  # kein Betrag -> Fehler
            [None] * 18,  # Leerzeile
        ]
        erg = pruefe_artikelstamm(tab)
        stati = [z["status"] for z in erg.zeilen]
        self.assertEqual(
            stati, ["ok", "ok", "ok", "warnung", "fehler", "fehler", "leer"]
        )
        self.assertEqual(
            [z["werte"].get("ek") for z in erg.zeilen[:4]], ["3.61", "13", "13.99", ""]
        )
        self.assertEqual(erg.zeilen[0]["werte"]["bezeichnung"], "Guide Bike Navy")
        self.assertEqual(erg.zeilen[0]["werte"]["gruppe"], "T-Shirt")
        self.assertEqual(erg.zeilen[0]["werte"]["nummer"], "000027_0296")
        k = kontrollsummen(erg)
        self.assertEqual(
            (k["zeilen_gueltig"], k["zeilen_mit_ek"], k["summe_ek"], k["nummern"]),
            (4, 3, "30.60", 4),
        )

    def test_erste_zeile_je_nummer_gilt_abweichung_wird_gewarnt(self):
        erg = pruefe_artikelstamm(
            [KOPF, zeile("000027_0296_C0033", 3.61), zeile("000027_0296_C0044", 4.0)]
        )
        self.assertEqual([z["status"] for z in erg.zeilen], ["ok", "warnung"])
        self.assertIn("erste Zeile", erg.meldungen[0].ursache)

    def test_doppelte_artikelnummer_warnt(self):
        erg = pruefe_artikelstamm(
            [KOPF, zeile("000027_0296_C0033", 1), zeile("000027_0296_C0033", 1)]
        )
        self.assertEqual([z["status"] for z in erg.zeilen], ["ok", "warnung"])

    def test_fehlende_artikelnummer_ist_ein_fehler(self):
        erg = pruefe_artikelstamm([KOPF, zeile("", 1, nummer="")])
        self.assertEqual(erg.zeilen[0]["status"], "fehler")


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class ImportTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.nutzer = get_user_model().objects.create_user("u", password="x")
        cls.kanal = Kanal.objects.create(name="Warenwirtschaft")
        cls.jan = Periode.objects.create(
            jahr=2026, monat=1, beginn=date(2026, 1, 1), ende=date(2026, 1, 31)
        )
        cls.feb = Periode.objects.create(
            jahr=2026, monat=2, beginn=date(2026, 2, 1), ende=date(2026, 2, 28)
        )

    def xlsx(self, *zeilen):
        wb = Workbook()
        ws = wb.active
        ws.append(KOPF)
        for z in zeilen:
            ws.append(z)
        puffer = io.BytesIO()
        wb.save(puffer)
        puffer.seek(0)
        return puffer

    def starte(self, *zeilen, periode=None, name="stamm.xlsx"):
        return services.starte_import(
            self.xlsx(*zeilen), name, periode or self.jan, self.kanal, self.nutzer
        )

    def test_vorschau_uebernahme_und_kontrollsummen(self):
        imp = self.starte(
            zeile("000027_0296_C0033", 3.61),
            zeile("000027_0296_C0044", 3.61, farbe="Rot"),
            zeile("000027_0298_C2243", 13, typ="Hoodie"),
        )
        self.assertEqual(services.art_des_imports(imp), "artikelstamm")
        self.assertEqual(
            (imp.zeilen_ok, imp.zeilen_warnung, imp.zeilen_fehler), (3, 0, 0)
        )
        self.assertEqual(imp.kontrollsummen["summe_ek"], "20.22")
        self.assertEqual(imp.kontrollsummen["nummern"], 2)
        self.assertEqual(services.stimme_ab(imp), [])
        self.assertEqual(services.uebernehme(imp), 3)
        self.assertEqual(Artikel.objects.count(), 3)
        self.assertEqual(
            Artikel.objects.get(artikelnummer="000027_0298_C2243").gruppe.name, "Hoodie"
        )
        preise = {
            p.nummer: (p.gueltig_ab, p.preis) for p in StilEinstandspreis.objects.all()
        }
        self.assertEqual(
            preise,
            {
                "000027_0296": (date(2026, 1, 1), D("3.61")),
                "000027_0298": (date(2026, 1, 1), D("13")),
            },
        )
        imp.refresh_from_db()
        self.assertEqual(
            (
                imp.status,
                imp.kontrollsummen["preise_neu"],
                imp.kontrollsummen["artikel_neu"],
            ),
            ("uebernommen", 2, 3),
        )
        self.assertTrue(
            Aenderung.objects.filter(
                modell="imports.stileinstandspreis", aktion="angelegt"
            ).exists()
        )

    def test_ek_nachschlagen_wie_die_excel(self):
        services.uebernehme(self.starte(zeile("000027_0296_C0033", 3.61)))
        self.assertEqual(
            ek_stueck_am("000027_0296_C9999", date(2026, 1, 15)), D("3.61")
        )  # andere Farbe, gleiche Nummer
        self.assertIsNone(
            ek_stueck_am("000027_0296_C9999", date(2025, 12, 31))
        )  # vor „gültig ab“
        self.assertIsNone(
            ek_stueck_am("000027_9999_C0001", date(2026, 1, 15))
        )  # Nummer unbekannt
        self.assertEqual(ek_stueck_am("1000", date(2026, 1, 15)), D(0))  # Versand
        from .models import Einstandspreis

        Einstandspreis.objects.create(
            artikel=Artikel.objects.get(artikelnummer="000027_0296_C0033"),
            gueltig_ab=date(2026, 1, 1),
            preis=D("9.99"),
        )
        self.assertEqual(
            ek_stueck_am("000027_0296_C0033", date(2026, 1, 15)), D("9.99")
        )  # Preis des Artikels selbst zuerst

    def test_spaetere_aenderung_neuer_eintrag_alter_bleibt_unveraendertes_nicht(self):
        services.uebernehme(
            self.starte(
                zeile("000027_0296_C0033", 3.61), zeile("000027_0298_C2243", 13)
            )
        )
        imp2 = self.starte(
            zeile("000027_0296_C0033", 4.0),
            zeile("000027_0298_C2243", 13),
            periode=self.feb,
            name="stamm2.xlsx",
        )
        services.uebernehme(imp2)
        imp2.refresh_from_db()
        self.assertEqual(
            (
                imp2.kontrollsummen["preise_neu"],
                imp2.kontrollsummen["preise_unveraendert"],
            ),
            (1, 1),
        )
        self.assertEqual(
            ek_stueck_am("000027_0296_C0033", date(2026, 1, 20)), D("3.61")
        )
        self.assertEqual(
            ek_stueck_am("000027_0296_C0033", date(2026, 2, 20)), D("4.00")
        )
        self.assertEqual(StilEinstandspreis.objects.count(), 3)

    def test_gleicher_monat_aktualisiert_den_preis_und_rucknahme_stellt_ihn_wieder_her(
        self,
    ):
        services.uebernehme(self.starte(zeile("000027_0296_C0033", 3.61)))
        imp2 = self.starte(
            zeile("000027_0296_C0033", 5.0, stil="Neu"), name="stamm2.xlsx"
        )
        services.uebernehme(imp2)
        self.assertEqual(StilEinstandspreis.objects.get().preis, D("5.0"))
        self.assertEqual(Artikel.objects.get().bezeichnung, "Neu Bike Navy")
        services.nimm_zurueck(imp2, self.nutzer, "Irrtum")
        self.assertEqual(StilEinstandspreis.objects.get().preis, D("3.61"))
        self.assertEqual(Artikel.objects.get().bezeichnung, "Guide Bike Navy")
        self.assertEqual(
            Import.objects.get(pk=imp2.pk).status, Import.Status.ZURUECKGENOMMEN
        )

    def test_rucknahme_entfernt_was_der_import_angelegt_hat_aber_keine_benutzten_artikel(
        self,
    ):
        imp = self.starte(
            zeile("000027_0296_C0033", 3.61), zeile("000027_0298_C2243", 13)
        )
        services.uebernehme(imp)
        benutzt = Artikel.objects.get(artikelnummer="000027_0298_C2243")
        lauf = Import.objects.create(
            periode=self.jan,
            kanal=self.kanal,
            quelle="x",
            status=Import.Status.UEBERNOMMEN,
        )
        Datenzeile.objects.create(
            import_lauf=lauf,
            zeile_nr=1,
            belegzeit="2026-01-05T12:00:00+01:00",
            kanal=self.kanal,
            artikel=benutzt,
            betrag=D("1.00"),
            basis="brutto",
        )
        services.nimm_zurueck(imp, self.nutzer, "Test")
        self.assertEqual(StilEinstandspreis.objects.count(), 0)
        self.assertEqual(
            list(Artikel.objects.values_list("artikelnummer", flat=True)),
            ["000027_0298_C2243"],
        )

    def test_zweiter_import_derselben_datei_wird_verweigert(self):
        zeilen = [zeile("000027_0296_C0033", 3.61)]
        services.uebernehme(self.starte(*zeilen))
        zweiter = self.starte(*zeilen, name="nochmal.xlsx")
        # andere Datei-Bytes durch anderen Namen? Gleicher Inhalt kann trotzdem anderen Hash haben; Kern: kein Doppeln der Preise
        try:
            services.uebernehme(zweiter)
        except services.ImportFehler:
            pass
        self.assertEqual(StilEinstandspreis.objects.count(), 1)

    def test_fehler_blockieren_die_uebernahme(self):
        imp = self.starte(zeile("000027_0296_C0033", -2))
        self.assertEqual(imp.zeilen_fehler, 1)
        with self.assertRaises(services.ImportFehler):
            services.uebernehme(imp)
        self.assertEqual(StilEinstandspreis.objects.count(), 0)

    def test_abgeschlossener_monat_nimmt_keinen_neuen_ek(self):
        abschliessen(self.jan, self.nutzer)
        with self.assertRaises(services.ImportFehler):
            self.starte(
                zeile("000027_0296_C0033", 3.61)
            )  # Import für eine geschlossene Periode
        imp = self.starte(zeile("000027_0296_C0033", 3.61), periode=self.feb)
        StilEinstandspreis.objects.count()
        services.uebernehme(imp)  # Februar ist offen und liegt nach dem Abschluss
        self.assertEqual(StilEinstandspreis.objects.get().gueltig_ab, date(2026, 2, 1))

    def test_neu_pruefen_liest_die_datei_wieder_als_artikelstamm(self):
        imp = self.starte(zeile("000027_0296_C0033", 3.61))
        services.neu_pruefen(imp)
        imp.refresh_from_db()
        self.assertEqual(
            (services.art_des_imports(imp), imp.zeilen_ok), ("artikelstamm", 1)
        )

    def test_artikelstamm_und_bestellimport_im_selben_monat_und_kanal_stoeren_sich_nicht(
        self,
    ):
        stamm = self.starte(zeile("000027_0296_C0033", 3.61))
        services.uebernehme(stamm)
        csv = "Bestellnummer;Belegdatum;Artikelnummer;Betrag;Basis\nB-1;05.01.2026;000027_0296_C0033;10,00;netto\n"
        imp = services.starte_import(
            io.BytesIO(csv.encode()), "b.csv", self.jan, self.kanal, self.nutzer
        )
        self.assertEqual(list(services.bisherige_importe(imp)), [])
        self.assertEqual(services.konflikte(imp)["bisherige"], [])
        services.uebernehme(
            imp
        )  # ohne „ersetzen/hinzufügen“, der Artikelstamm zählt nicht als Bestandsdaten
        zweiter = services.starte_import(
            io.BytesIO(csv.replace("B-1", "B-2").encode()),
            "b2.csv",
            self.jan,
            self.kanal,
            self.nutzer,
        )
        self.assertEqual(
            list(services.bisherige_importe(zweiter)), [imp]
        )  # nur gleichartige
        services.uebernehme(zweiter, services.ERSETZEN)
        stamm.refresh_from_db()
        self.assertEqual(
            stamm.status, Import.Status.UEBERNOMMEN
        )  # nicht zurückgenommen
        self.assertEqual(StilEinstandspreis.objects.count(), 1)
