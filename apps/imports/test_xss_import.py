"""XSS- und Formel-Nutzlasten durch Importdaten: Vorschau, Protokoll, Zuordnung, Fehlerliste (T-037).

Werte aus Importdateien (Bestellnummer, Artikel, Kampagne, Dateiname ...) landen in Seiten und in
der Excel-Fehlerliste. Jede Seite wird mit tests/xss_nutzlasten.pruefe_escaped geprüft; in der
Excel-Datei darf kein Wert zur Formel werden.
"""

import io
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.test import override_settings
from django.urls import reverse
from openpyxl import load_workbook

from apps.ads.importieren import starte_ads_import
from apps.ads.models import AdsKostensatz
from apps.imports.models import Import
from apps.imports.test_import import ImportTestBasis
from tests.xss_nutzlasten import NUTZLASTEN, pruefe_escaped

P1, P2 = NUTZLASTEN
FORMELN = ("=1+1", "+SUM(1;1)", "-2+3", "@SUM(1)", '=HYPERLINK("http://x";"y")')


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class XssImport(ImportTestBasis):
    def setUp(self):
        self.client.force_login(self.nutzer)

    def bestellimport(self, name=f"{P2}.csv"):
        text = (
            "Bestellnummer;Bestelldatum;Artikelnummer;Nettoumsatz\n"
            f'"{P1.replace(chr(34), chr(34) * 2)}";01.03.2026;"{P2.replace(chr(34), chr(34) * 2)}";1,00\n'
            f'B-2;"{P1}";A-100;"{P2.replace(chr(34), chr(34) * 2)}"\n'
        )
        return self.starte(text, name)

    def adsimport(self, name=f"{P1}.csv"):
        q = lambda w: '"' + w.replace('"', '""') + '"'
        text = (
            "Datum;Plattform;Konto;Kampagne;Item-ID;Kosten\n"
            f"01.03.2026;{q(P1)};{q(P2)};{q(P1)};{q(P2)};1,00\n"
        )
        return starte_ads_import(
            io.BytesIO(text.encode()), name, self.kanal, self.nutzer, "netto"
        )

    def seite(self, name, *args):
        r = self.client.get(reverse(name, args=args))
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_vorschau_bestellimport_mit_nutzlasten_in_zeilen_meldungen_und_dateiname(
        self,
    ):
        imp = self.bestellimport()
        self.assertGreaterEqual(imp.zeilen_fehler, 1)
        html = self.seite("imports:vorschau", imp.pk)
        pruefe_escaped(html)
        self.assertIn(
            "&lt;script&gt;", html
        )  # die Werte sind sichtbar, aber entschärft
        for filter_ in ("ok", "warnung", "fehler"):
            pruefe_escaped(
                self.client.get(
                    reverse("imports:vorschau", args=[imp.pk]), {"status": filter_}
                ).content.decode()
            )

    def test_vorschau_ads_mit_nutzlasten_in_allen_feldern(self):
        imp = self.adsimport()
        html = self.seite("imports:vorschau", imp.pk)
        pruefe_escaped(html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("Item-IDs ohne SKU", html)  # „jetzt zuordnen“ rendert die ID auch

    def test_protokoll_mit_nutzlast_im_dateinamen_und_in_der_quelle(self):
        self.bestellimport()
        self.adsimport()
        pruefe_escaped(self.seite("imports:protokoll"))

    def test_zuordnungsseite_mit_nutzlast_in_plattform_und_item_id(self):
        lauf = Import.objects.create(
            periode=self.periode,
            kanal=self.kanal,
            quelle=P1,
            status=Import.Status.UEBERNOMMEN,
        )
        AdsKostensatz.objects.create(
            datum=date(2026, 3, 1),
            plattform=P1,
            konto=P2,
            kampagne=P1,
            item_id=P2,
            klicks=1,
            impressionen=1,
            kosten_netto=Decimal("1.00"),
            import_lauf=lauf,
            zeile_nr=1,
        )
        pruefe_escaped(self.seite("ads:items"))

    def test_nachrichten_mit_nutzlast_werden_escaped(self):
        imp = self.bestellimport()
        r = self.client.post(reverse("imports:uebernehmen", args=[imp.pk]), follow=True)
        pruefe_escaped(r.content.decode())

    def test_html_fehlerliste_der_vorschau_enthaelt_nur_escapte_meldungen(self):
        imp = self.bestellimport()
        html = self.seite("imports:vorschau", imp.pk)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", html)
        self.assertNotIn("<img src=x", html)

    def test_excel_fehlerliste_macht_aus_werten_keine_formeln(self):
        zeilen = "".join(
            f'B-{i};01.03.2026;"{w.replace(chr(34), chr(34) * 2)}";1,00\n'
            for i, w in enumerate(FORMELN)
        )
        imp = self.starte(
            "Bestellnummer;Bestelldatum;Artikelnummer;Nettoumsatz\n" + zeilen
        )
        self.assertEqual(imp.zeilen_fehler, len(FORMELN))
        r = self.client.get(reverse("imports:fehlerliste", args=[imp.pk]))
        wb = load_workbook(io.BytesIO(r.content))
        gefunden = 0
        for ws in wb.worksheets:
            for zeile in ws.iter_rows():
                for zelle in zeile:
                    self.assertNotEqual(
                        zelle.data_type,
                        "f",
                        f"{ws.title}!{zelle.coordinate}: {zelle.value!r}",
                    )
                    if (
                        isinstance(zelle.value, str)
                        and zelle.value.lstrip("'") in FORMELN
                    ):
                        gefunden += 1
                        self.assertTrue(zelle.value.startswith("'"))
        self.assertGreaterEqual(gefunden, len(FORMELN))

    def test_excel_fehlerliste_mit_html_nutzlast_bleibt_text(self):
        imp = self.bestellimport()
        r = self.client.get(reverse("imports:fehlerliste", args=[imp.pk]))
        ws = load_workbook(io.BytesIO(r.content))["Meldungen"]
        werte = [c.value for z in ws.iter_rows(min_row=2) for c in z]
        self.assertTrue(any(isinstance(w, str) and P2 in w for w in werte))
        self.assertEqual(r["Content-Disposition"].split(";")[0], "attachment")
