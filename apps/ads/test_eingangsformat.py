"""T-131: Standard-Eingangsformat für Johanns Ads-Automatisierung, ohne Spaltenzuordnung."""

import datetime as dt
import io
from decimal import Decimal
from pathlib import Path
from tempfile import mkdtemp

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from apps.ads import importieren
from apps.ads.models import AdsKostensatz, ItemZuordnung
from apps.ads.spalten import schlage_ads_zuordnung_vor
from apps.imports.models import Artikel, Kanal
from apps.imports.services import ImportFehler

D = Decimal
WURZEL = Path(__file__).resolve().parent.parent.parent
BEISPIEL = WURZEL / "tests" / "fixtures" / "ads" / "standard-eingangsformat.csv"
DOKU = WURZEL / "docs" / "ads-eingangsformat.md"
KOPF = "Monat;Plattform;Kampagne;Plattform-ID;SKU;Kosten netto\n"


@override_settings(IMPORT_UPLOAD_DIR=Path(mkdtemp()))
class EingangsformatTest(TestCase):
    def setUp(self):
        self.nutzer = get_user_model().objects.create_user("u", password="x")
        self.kanal = Kanal.objects.create(name="Otto")
        for nr in ("A-100", "A-200"):
            Artikel.objects.create(
                artikelnummer=nr, bezeichnung=nr, einstandspreis=D("1.0000")
            )

    def starte(self, text, name="ads.csv"):
        return importieren.starte_ads_import(
            io.BytesIO(text.encode("utf-8")), name, self.kanal, self.nutzer, "netto"
        )

    def test_spalten_werden_ohne_zuordnung_erkannt(self):
        kopf = BEISPIEL.read_text(encoding="utf-8").splitlines()[0].split(";")
        z = schlage_ads_zuordnung_vor(kopf)
        self.assertEqual(
            z,
            {
                "datum": "Monat",
                "plattform": "Plattform",
                "kampagne": "Kampagne",
                "item_id": "Plattform-ID",
                "sku": "SKU",
                "kosten": "Kosten netto",
            },
        )

    def test_beispieldatei_ohne_mapping_importierbar(self):
        imp = self.starte(
            BEISPIEL.read_text(encoding="utf-8"), "standard-eingangsformat.csv"
        )
        self.assertEqual(
            (imp.zeilen_ok, imp.zeilen_warnung, imp.zeilen_fehler), (4, 0, 0)
        )
        self.assertEqual(Decimal(imp.kontrollsummen["summe_kosten"]), D("481.25"))
        self.assertEqual(imp.kontrollsummen["erster_tag"], "2026-03-01")
        self.assertEqual(importieren.uebernehme_ads(imp), 4)
        saetze = {(s.plattform, s.item_id): s for s in AdsKostensatz.objects.all()}
        self.assertEqual(saetze[("Otto", "OT-1001")].kosten_netto, D("123.45"))
        self.assertEqual(saetze[("Otto", "OT-1001")].datum, dt.date(2026, 3, 1))
        self.assertEqual(
            saetze[("Google", "A-100")].kosten_netto, D("40.00")
        )  # nur SKU: SKU als Kennung
        self.assertEqual(sum(s.kosten_netto for s in saetze.values()), D("481.25"))

    def test_sku_legt_die_item_zuordnung_an(self):
        importieren.uebernehme_ads(self.starte(BEISPIEL.read_text(encoding="utf-8")))
        z = {
            (i.plattform, i.item_id): i.artikel.artikelnummer
            for i in ItemZuordnung.objects.all()
        }
        self.assertEqual(
            z,
            {
                ("Otto", "OT-1001"): "A-100",
                ("Otto", "OT-1002"): "A-200",
                ("AY", "AY-7"): "A-200",
                ("Google", "A-100"): "A-100",
            },
        )

    def test_vor_dem_uebernehmen_ist_nichts_angelegt(self):
        self.starte(BEISPIEL.read_text(encoding="utf-8"))
        self.assertEqual(ItemZuordnung.objects.count(), 0)
        self.assertEqual(AdsKostensatz.objects.count(), 0)

    def test_monatsschreibweisen_und_volles_datum(self):
        text = (
            KOPF
            + "03/2026;Otto;K;OT-1;A-100;1.00\n03.2026;Otto;K;OT-2;A-100;1.00\n2026-3;Otto;K;OT-3;A-100;1.00\n2026-03-15;Otto;K;OT-4;A-100;1.00\n"
        )
        imp = self.starte(text)
        self.assertEqual(imp.zeilen_fehler, 0)
        importieren.uebernehme_ads(imp)
        self.assertEqual(
            sorted(s.datum for s in AdsKostensatz.objects.all()),
            [dt.date(2026, 3, 1)] * 3 + [dt.date(2026, 3, 15)],
        )

    def test_ungueltiger_monat_ist_ein_fehler(self):
        imp = self.starte(
            KOPF + "2026-13;Otto;K;OT-1;A-100;1.00\nMärz;Otto;K;OT-2;A-100;1.00\n"
        )
        self.assertEqual(imp.zeilen_fehler, 2)

    def test_unbekannte_sku_blockiert(self):
        imp = self.starte(KOPF + "2026-03;Otto;K;OT-1;X-999;1.00\n")
        self.assertEqual(imp.zeilen_fehler, 1)
        meldung = imp.vorschau_zeilen.get().meldungen[0]
        self.assertIn("SKU", str(meldung))

    def test_widerspruch_zu_vorhandener_zuordnung_blockiert(self):
        ItemZuordnung.objects.create(
            plattform="Otto",
            item_id="OT-1",
            artikel=Artikel.objects.get(artikelnummer="A-200"),
        )
        imp = self.starte(KOPF + "2026-03;Otto;K;OT-1;A-100;1.00\n")
        self.assertEqual(imp.zeilen_fehler, 1)
        self.assertIn("Widerspruch", str(imp.vorschau_zeilen.get().meldungen))

    def test_nur_plattform_id_ohne_zuordnung_bietet_jetzt_zuordnen(self):
        imp = self.starte(KOPF + "2026-03;Otto;K;OT-9;;5.00\n")
        self.assertEqual(
            (imp.zeilen_fehler, imp.zeilen_warnung), (0, 1)
        )  # Hinweis, kein Fehler
        self.assertEqual(Decimal(imp.kontrollsummen["summe_kosten"]), Decimal("5.00"))
        self.assertEqual([o.item_id for o in importieren.offene_items(imp)], ["OT-9"])

    def test_nur_plattform_id_mit_vorhandener_zuordnung_ist_ok(self):
        ItemZuordnung.objects.create(
            plattform="Otto",
            item_id="OT-9",
            artikel=Artikel.objects.get(artikelnummer="A-100"),
        )
        self.assertEqual(
            self.starte(KOPF + "2026-03;Otto;K;OT-9;;5.00\n").zeilen_fehler, 0
        )

    def test_ohne_plattform_id_und_sku_geht_an_die_kampagne(self):
        imp = self.starte(KOPF + "2026-03;Otto;Marke;;;9.00\n")
        self.assertEqual((imp.zeilen_ok, imp.zeilen_fehler), (1, 0))
        importieren.uebernehme_ads(imp)
        self.assertEqual(AdsKostensatz.objects.get().item_id, "")

    def test_zweiter_import_wird_als_dublette_erkannt(self):
        text = BEISPIEL.read_text(encoding="utf-8")
        importieren.uebernehme_ads(self.starte(text))
        zweiter = self.starte(text, "nochmal.csv")
        with self.assertRaises(ImportFehler):
            importieren.uebernehme_ads(zweiter)

    def test_doku_nennt_alle_spalten_und_die_beispieldatei(self):
        doku = DOKU.read_text(encoding="utf-8")
        for spalte in (
            "Monat",
            "Plattform",
            "Kampagne",
            "Plattform-ID",
            "SKU",
            "Kosten netto",
        ):
            self.assertIn(f"`{spalte}`", doku)
        self.assertIn("tests/fixtures/ads/standard-eingangsformat.csv", doku)
