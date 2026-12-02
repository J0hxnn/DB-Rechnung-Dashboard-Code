import io
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import ClassVar

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.imports import services
from apps.imports.models import Aenderung, Artikel, Import, Kanal, Periode

from .importieren import offene_items, starte_ads_import
from .itemzuordnung import (
    ZuordnungFehler,
    artikel_fuer,
    nicht_zugeordnet,
    setze_zuordnung,
    zuordnungen_dict,
)
from .models import AdsKostensatz, ItemZuordnung
from .pruefung import pruefe_ads_tabelle
from .spalten import schlage_ads_zuordnung_vor

BERICHT = (
    "Datum;Plattform;Kampagne;Item-ID;Kosten\n"
    "01.11.2026;Google Ads;Herbst;I-1;10,00\n"
    "02.11.2026;Google Ads;Herbst;I-2;5,00\n"
    "03.11.2026;Google Ads;Herbst;I-2;2,50\n"
    "04.11.2026;Google Ads;Herbst;;1,00\n"
)


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class ItemBasis(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.nutzer = get_user_model().objects.create_user("u", password="x")
        cls.kanal = Kanal.objects.create(name="Avocado Store")
        cls.a1 = Artikel.objects.create(artikelnummer="SKU-1", bezeichnung="Seife")
        cls.a2 = Artikel.objects.create(artikelnummer="SKU-2", bezeichnung="Kerze")

    def starte(self, text=BERICHT):
        return starte_ads_import(
            io.BytesIO(text.encode()), "ads.csv", self.kanal, self.nutzer, "netto"
        )


class Zuordnung(ItemBasis):
    def test_setzen_aendern_lesen(self):
        z = setze_zuordnung(" Google Ads ", " I-1 ", " SKU-1 ")
        self.assertEqual(
            (z.plattform, z.item_id, z.artikel), ("Google Ads", "I-1", self.a1)
        )
        self.assertEqual(artikel_fuer("Google Ads", "I-1"), self.a1)
        setze_zuordnung("Google Ads", "I-1", "SKU-2")  # ändert statt zu verdoppeln
        self.assertEqual(ItemZuordnung.objects.count(), 1)
        self.assertEqual(artikel_fuer("Google Ads", "I-1"), self.a2)
        self.assertEqual(zuordnungen_dict(), {("Google Ads", "I-1"): "SKU-2"})
        self.assertIsNone(artikel_fuer("Meta Ads", "I-1"))

    def test_gleiche_id_auf_anderer_plattform_ist_eine_andere_zuordnung(self):
        setze_zuordnung("Google Ads", "I-1", "SKU-1")
        setze_zuordnung("Meta Ads", "I-1", "SKU-2")
        self.assertEqual(ItemZuordnung.objects.count(), 2)

    def test_unbekannte_sku_und_leere_felder(self):
        with self.assertRaisesRegex(ZuordnungFehler, "gibt es nicht"):
            setze_zuordnung("Google Ads", "I-1", "XXX")
        with self.assertRaisesRegex(ZuordnungFehler, "fehlt die SKU"):
            setze_zuordnung("Google Ads", "I-1", " ")
        with self.assertRaisesRegex(ZuordnungFehler, "nicht leer"):
            setze_zuordnung("", "I-1", "SKU-1")
        self.assertEqual(ItemZuordnung.objects.count(), 0)

    def test_eindeutig_je_plattform_und_item(self):
        ItemZuordnung.objects.create(plattform="G", item_id="1", artikel=self.a1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ItemZuordnung.objects.create(plattform="G", item_id="1", artikel=self.a2)

    def test_aenderungen_stehen_im_protokoll(self):
        z = setze_zuordnung("Google Ads", "I-1", "SKU-1")
        setze_zuordnung("Google Ads", "I-1", "SKU-2")
        eintraege = Aenderung.objects.filter(
            modell="ads.itemzuordnung", objekt_id=str(z.pk)
        )
        self.assertTrue(eintraege.filter(aktion="angelegt").exists())
        self.assertTrue(eintraege.filter(aktion="geaendert", feld="artikel").exists())


class Pruefung(ItemBasis):
    TAB: ClassVar = [
        ["Datum", "Plattform", "Kampagne", "Item-ID", "Kosten"],
        ["01.11.2026", "G", "K", "I-1", "1"],
    ]

    def pruefe(self, mapping):
        return pruefe_ads_tabelle(
            self.TAB, schlage_ads_zuordnung_vor(self.TAB[0]), "netto", None, mapping
        )

    def test_unzugeordnete_id_ist_ein_hinweis_und_blockiert_nicht(self):
        e = self.pruefe({})
        self.assertFalse(e.blockiert)
        m = e.meldungen[0]
        self.assertEqual(
            (m.zeile, m.kategorie, m.schwere), (2, "stammdaten", "warnung")
        )
        self.assertIn("jetzt zuordnen", m.ursache)
        self.assertIn("nicht zugeordnet", m.ursache)
        self.assertIn("I-1", m.text)
        self.assertEqual(e.zeilen[0]["status"], "warnung")
        self.assertIn(
            "kosten", e.zeilen[0]["werte"]
        )  # Zeile zählt für die Kontrollsumme

    def test_zugeordnete_id_ist_ok_und_zeigt_sku(self):
        e = self.pruefe({("G", "I-1"): "SKU-1"})
        self.assertFalse(e.blockiert)
        self.assertEqual(e.zeilen[0]["werte"]["artikel"], "SKU-1")

    def test_ohne_zuordnungsangabe_wird_nicht_geprueft(self):
        self.assertFalse(self.pruefe(None).blockiert)

    def test_zeile_ohne_item_id_braucht_keine_zuordnung(self):
        tab = [self.TAB[0], ["01.11.2026", "G", "K", "", "1"]]
        e = pruefe_ads_tabelle(
            tab, schlage_ads_zuordnung_vor(tab[0]), "netto", None, {}
        )
        self.assertFalse(e.blockiert)


class Import_(ItemBasis):
    def test_kontrollsumme_zeigt_alle_kosten_unabhaengig_von_der_zuordnung(self):
        imp = self.starte()
        k = imp.kontrollsummen
        self.assertEqual(Decimal(k["summe_kosten"]), Decimal("18.50"))
        self.assertEqual(Decimal(k["summe_kosten_datei"]), Decimal("18.50"))
        self.assertEqual(k["zeilen_gueltig"], 4)

    def test_ids_ohne_sku_sind_hinweise_und_stehen_in_der_liste(self):
        imp = self.starte()
        self.assertEqual(
            (imp.zeilen_fehler, imp.zeilen_warnung), (0, 3)
        )  # I-1 einmal, I-2 zweimal
        offen = offene_items(imp)
        self.assertEqual(
            [(o.item_id, o.saetze, o.kosten) for o in offen],
            [("I-1", 1, Decimal("10.00")), ("I-2", 2, Decimal("7.50"))],
        )
        self.assertEqual(services.offene_zuordnungen(imp), offen)
        self.assertEqual(AdsKostensatz.objects.count(), 0)  # Vorschau schreibt nichts

    def test_uebernahme_bucht_unzugeordnete_zeilen_als_nicht_zugeordnet(self):
        from .abstimmung import ads_abstimmung

        imp = self.starte()
        self.assertEqual(services.uebernehme(imp), 4)
        self.assertEqual(AdsKostensatz.objects.count(), 4)
        ergebnis = ads_abstimmung(imp.periode)
        self.assertFalse(
            ergebnis.abschlussfaehig
        )  # Monatsabschluss erst nach Zuordnung/Firmenebene

    def test_nach_zuordnung_und_neu_pruefen_geht_es(self):
        imp = self.starte()
        setze_zuordnung("Google Ads", "I-1", "SKU-1")
        setze_zuordnung("Google Ads", "I-2", "SKU-2")
        services.neu_pruefen(imp)
        imp.refresh_from_db()
        self.assertEqual((imp.zeilen_ok, imp.zeilen_fehler), (4, 0))
        self.assertEqual(services.offene_zuordnungen(imp), [])
        self.assertEqual(services.uebernehme(imp), 4)
        self.assertEqual(Decimal(imp.kontrollsummen["summe_kosten"]), Decimal("18.50"))

    def test_teilweise_zuordnung_laesst_rest_offen(self):
        imp = self.starte()
        setze_zuordnung("Google Ads", "I-1", "SKU-1")
        services.neu_pruefen(imp)
        self.assertEqual([o.item_id for o in services.offene_zuordnungen(imp)], ["I-2"])

    def test_abstimmung_haengt_nicht_an_der_zuordnung(self):
        imp = self.starte()
        setze_zuordnung("Google Ads", "I-1", "SKU-1")
        setze_zuordnung("Google Ads", "I-2", "SKU-2")
        services.neu_pruefen(imp)
        services.uebernehme(imp)
        imp.refresh_from_db()
        ItemZuordnung.objects.all().delete()  # spätere Änderung darf die Abstimmung nicht kippen
        self.assertEqual(services.stimme_ab(imp), [])

    def test_neu_pruefen_nur_fuer_vorschau(self):
        imp = self.starte()
        setze_zuordnung("Google Ads", "I-1", "SKU-1")
        setze_zuordnung("Google Ads", "I-2", "SKU-2")
        services.neu_pruefen(imp)
        services.uebernehme(imp)
        imp.refresh_from_db()
        with self.assertRaises(services.ImportFehler):
            services.neu_pruefen(imp)
        self.assertEqual(services.offene_zuordnungen(imp), [])

    def test_fehlerliste_als_excel_enthaelt_die_ids(self):
        from io import BytesIO

        from openpyxl import load_workbook

        imp = self.starte()
        self.client.force_login(self.nutzer)
        r = self.client.get(reverse("imports:fehlerliste", args=[imp.pk]))
        ws = load_workbook(BytesIO(r.content))["Meldungen"]
        texte = [z[5] for z in ws.iter_rows(min_row=2, values_only=True)]
        self.assertTrue(any("I-1" in t and "zuordnen" in t for t in texte))


class Oberflaeche(ItemBasis):
    def setUp(self):
        self.client.force_login(self.nutzer)

    def test_vorschau_zeigt_jetzt_zuordnen_nur_wenn_noetig(self):
        imp = self.starte()
        r = self.client.get(reverse("imports:vorschau", args=[imp.pk]))
        self.assertContains(r, "Item-IDs ohne SKU")
        self.assertContains(r, "Jetzt zuordnen")
        self.assertContains(r, reverse("ads:zuordnen", args=[imp.pk]))
        setze_zuordnung("Google Ads", "I-1", "SKU-1")
        setze_zuordnung("Google Ads", "I-2", "SKU-2")
        services.neu_pruefen(imp)
        r = self.client.get(reverse("imports:vorschau", args=[imp.pk]))
        self.assertNotContains(r, "Item-IDs ohne SKU")

    def test_jetzt_zuordnen_aus_der_vorschau(self):
        imp = self.starte()
        r = self.client.post(
            reverse("ads:zuordnen", args=[imp.pk]),
            {
                "plattform": ["Google Ads", "Google Ads"],
                "item_id": ["I-1", "I-2"],
                "sku": ["SKU-1", "SKU-2"],
            },
            follow=True,
        )
        self.assertContains(r, "2 Zuordnung(en) gespeichert")
        imp.refresh_from_db()
        self.assertEqual(imp.zeilen_fehler, 0)
        self.assertEqual(ItemZuordnung.objects.count(), 2)

    def test_falsche_sku_wird_gemeldet_und_nichts_gespeichert(self):
        imp = self.starte()
        r = self.client.post(
            reverse("ads:zuordnen", args=[imp.pk]),
            {"plattform": ["Google Ads"], "item_id": ["I-1"], "sku": ["NIX"]},
            follow=True,
        )
        self.assertContains(r, "gibt es nicht")
        self.assertEqual(ItemZuordnung.objects.count(), 0)
        imp.refresh_from_db()
        self.assertEqual((imp.zeilen_fehler, imp.zeilen_warnung), (0, 3))

    def test_leere_sku_felder_werden_uebersprungen(self):
        imp = self.starte()
        self.client.post(
            reverse("ads:zuordnen", args=[imp.pk]),
            {
                "plattform": ["Google Ads", "Google Ads"],
                "item_id": ["I-1", "I-2"],
                "sku": ["SKU-1", ""],
            },
        )
        self.assertEqual(ItemZuordnung.objects.count(), 1)

    def test_seite_zuordnungen_mit_fehlerliste_aus_uebernommenen_daten(self):
        AdsKostensatz.objects.create(
            datum=date(2026, 11, 1),
            plattform="Google Ads",
            konto="",
            kampagne="K",
            item_id="Z-9",
            klicks=1,
            impressionen=1,
            kosten_netto=Decimal("4.00"),
            import_lauf=Import.objects.create(
                periode=Periode.objects.create(
                    jahr=2026,
                    monat=11,
                    beginn=date(2026, 11, 1),
                    ende=date(2026, 11, 30),
                ),
                kanal=self.kanal,
                quelle="x",
                status=Import.Status.UEBERNOMMEN,
            ),
            zeile_nr=1,
        )
        r = self.client.get(reverse("ads:items"))
        self.assertContains(r, "Fehlerliste: Item-IDs ohne SKU")
        self.assertContains(r, "Z-9")
        self.assertEqual([o.item_id for o in nicht_zugeordnet()], ["Z-9"])
        self.client.post(
            reverse("ads:items_speichern"),
            {"plattform": ["Google Ads"], "item_id": ["Z-9"], "sku": ["SKU-1"]},
        )
        self.assertEqual(nicht_zugeordnet(), [])
        r = self.client.get(reverse("ads:items"))
        self.assertContains(r, "SKU-1")
        self.assertContains(r, "Alle Item-IDs")

    def test_neu_anlegen_und_entfernen(self):
        self.client.post(
            reverse("ads:items_speichern"),
            {"plattform": "Meta Ads", "item_id": "M-1", "sku": "SKU-2"},
        )
        z = ItemZuordnung.objects.get()
        self.assertEqual(z.artikel, self.a2)
        self.client.post(reverse("ads:item_loeschen", args=[z.pk]))
        self.assertEqual(ItemZuordnung.objects.count(), 0)

    def test_login_und_methoden(self):
        self.client.logout()
        for name, args in (
            ("ads:items", []),
            ("ads:items_speichern", []),
            ("ads:item_loeschen", [1]),
        ):
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 302)
        self.client.force_login(self.nutzer)
        self.assertEqual(
            self.client.get(reverse("ads:items_speichern")).status_code, 405
        )
        self.assertEqual(
            self.client.get(reverse("ads:item_loeschen", args=[1])).status_code, 405
        )
        self.assertEqual(
            self.client.get(reverse("ads:zuordnen", args=[1])).status_code, 405
        )
        self.assertEqual(self.client.post(reverse("ads:items")).status_code, 405)

    def test_html_wird_escaped(self):
        imp = self.starte(
            "Datum;Plattform;Kampagne;Item-ID;Kosten\n01.11.2026;G;K;<script>alert(1)</script>;1\n"
        )
        r = self.client.get(reverse("imports:vorschau", args=[imp.pk]))
        self.assertNotContains(r, "<script>alert(1)</script>")
        self.assertContains(r, "&lt;script&gt;")
