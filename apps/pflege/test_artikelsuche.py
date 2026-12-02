import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from apps.imports.models import Artikel, Einstandspreis

URL = "pflege:artikel_suche"


class ArtikelSucheTest(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user("anna", password="x")
        self.client.force_login(self.user)
        self.a1 = Artikel.objects.create(
            artikelnummer="SNK-001", bezeichnung="Sneaker Weiß"
        )
        self.a2 = Artikel.objects.create(
            artikelnummer="BOO-002", bezeichnung="Boots Schwarz"
        )

    def _suche(self, **params: str) -> str:
        daten = {"ziel": "id_artikel", "anzeige": "id_artikel_text", **params}
        antwort = self.client.get(reverse(URL), daten)
        self.assertEqual(antwort.status_code, 200)
        return antwort.content.decode()

    def test_login_pflicht(self) -> None:
        antwort = Client().get(reverse(URL), {"q": "Sneaker", "ziel": "x"})
        self.assertEqual(antwort.status_code, 302)
        self.assertIn(reverse("login"), antwort["Location"])

    def test_sucht_nach_nummer_und_name_ohne_gross_klein(self) -> None:
        self.assertIn("SNK-001", self._suche(q="snk"))
        self.assertIn("SNK-001", self._suche(q="sneaker"))
        text = self._suche(q="BOOTS")
        self.assertIn("BOO-002", text)
        self.assertNotIn("SNK-001", text)

    def test_hoechstens_20_treffer_mit_hinweis(self) -> None:
        for i in range(25):
            Artikel.objects.create(
                artikelnummer=f"MASS-{i:02d}", bezeichnung="Massenartikel"
            )
        text = self._suche(q="MASS")
        self.assertEqual(text.count('class="treffer-wahl"'), 20)
        self.assertIn("bitte genauer suchen", text)
        genau = self._suche(q="MASS-0")  # MASS-00 .. MASS-09 = 10 Treffer
        self.assertEqual(genau.count('class="treffer-wahl"'), 10)
        self.assertNotIn("bitte genauer suchen", genau)

    def test_zu_kurz_oder_leer_liefert_keine_treffer(self) -> None:
        for q in ("", "S", " "):
            with self.subTest(q=q):
                text = self._suche(q=q)
                self.assertNotIn("treffer-wahl", text)
                self.assertIn("Mindestens 2 Zeichen", text)

    def test_keine_treffer(self) -> None:
        self.assertIn("Keine Treffer.", self._suche(q="gibtesnicht"))

    def test_treffer_tragen_id_oder_nummer_fuers_skript(self) -> None:
        text = self._suche(q="SNK")
        self.assertIn(f'data-wert="{self.a1.pk}"', text)
        self.assertIn('data-ziel="id_artikel"', text)
        self.assertIn('data-anzeige="id_artikel_text"', text)
        nummer = self.client.get(
            reverse(URL), {"sku": "SNK", "ziel": "sku", "modus": "nummer"}
        )
        self.assertIn('data-wert="SNK-001"', nummer.content.decode())

    def test_html_im_namen_wird_maskiert(self) -> None:
        Artikel.objects.create(
            artikelnummer="XSS-1", bezeichnung="<script>alert(1)</script>"
        )
        text = self._suche(q="XSS")
        self.assertNotIn("<script>", text)
        self.assertIn("&lt;script&gt;", text)

    def test_ungueltige_ziel_ids_werden_abgelehnt(self) -> None:
        for ziel in ("", 'a"b', "a b", "x" * 81):
            with self.subTest(ziel=ziel):
                antwort = self.client.get(reverse(URL), {"q": "SNK", "ziel": ziel})
                self.assertEqual(antwort.status_code, 400)
        antwort = self.client.get(
            reverse(URL), {"q": "SNK", "ziel": "ok", "anzeige": 'x"y'}
        )
        self.assertEqual(antwort.status_code, 400)

    def test_nur_get(self) -> None:
        self.assertEqual(self.client.post(reverse(URL), {"ziel": "x"}).status_code, 405)


class SuchfeldImFormularTest(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user("anna", password="x")
        self.client.force_login(self.user)
        self.artikel = Artikel.objects.create(
            artikelnummer="SNK-001", bezeichnung="Sneaker"
        )
        self.neu = reverse("pflege:neu", args=["einstandspreise"])

    def test_suchfeld_statt_auswahlliste_und_ohne_inline_skript(self) -> None:
        html = self.client.get(self.neu).content.decode()
        self.assertNotIn('<select name="artikel"', html)
        self.assertIn('type="hidden" name="artikel"', html)
        self.assertIn('hx-get="/pflege/artikel-suche/', html)
        self.assertIn("vendor/htmx/htmx.min.js", html)
        # kein Inline-Skript: jedes <script> hat ein src und leeren Inhalt, keine Ereignis-Attribute
        for treffer in re.finditer(r"<script\b([^>]*)>(.*?)</script>", html, re.DOTALL):
            self.assertIn("src=", treffer.group(1))
            self.assertEqual(treffer.group(2).strip(), "")
        self.assertIsNone(re.search(r"\son[a-z]+\s*=|hx-on", html))
        self.assertIn('"allowEval": false', html)

    def test_speichern_mit_gewaehltem_artikel(self) -> None:
        antwort = self.client.post(
            self.neu,
            {
                "artikel": self.artikel.pk,
                "gueltig_ab": "2026-01-01",
                "preis": "12.5000",
            },
        )
        self.assertRedirects(antwort, reverse("pflege:liste", args=["einstandspreise"]))
        self.assertEqual(Einstandspreis.objects.get().artikel, self.artikel)

    def test_ohne_gewaehlten_artikel_deutsche_fehlermeldung(self) -> None:
        antwort = self.client.post(
            self.neu, {"gueltig_ab": "2026-01-01", "preis": "1.0000"}
        )
        self.assertContains(antwort, "Bitte ausfüllen.")
        self.assertEqual(Einstandspreis.objects.count(), 0)

    def test_unbekannte_artikel_id_wird_abgelehnt(self) -> None:
        antwort = self.client.post(
            self.neu,
            {"artikel": "99999", "gueltig_ab": "2026-01-01", "preis": "1.0000"},
        )
        self.assertContains(antwort, "Bitte eine der angebotenen")
        self.assertEqual(Einstandspreis.objects.count(), 0)

    def test_aendern_zeigt_den_aktuellen_artikel_im_suchfeld(self) -> None:
        e = Einstandspreis.objects.create(
            artikel=self.artikel, gueltig_ab="2026-01-01", preis="12.5000"
        )
        html = self.client.get(
            reverse("pflege:aendern", args=["einstandspreise", e.pk])
        ).content.decode()
        self.assertIn('value="SNK-001 · Sneaker"', html)
        self.assertIn(f'value="{self.artikel.pk}"', html)

    def test_kampagnenzuordnung_artikel_ist_optional_mit_suchfeld(self) -> None:
        url = reverse("pflege:neu", args=["kampagnen"])
        html = self.client.get(url).content.decode()
        self.assertIn('hx-get="/pflege/artikel-suche/', html)
        self.assertIn("Auswahl löschen", html)

    def test_item_zuordnung_sku_feld_hat_suche(self) -> None:
        html = self.client.get(reverse("ads:items")).content.decode()
        self.assertIn('id="sku"', html)
        self.assertIn("modus=nummer", html)
        self.assertIn('hx-target="#sku_treffer"', html)
        self.assertNotIn("<script>", html)


class StaticDateienTest(TestCase):
    def test_htmx_lokal_eingebunden_mit_lizenz(self) -> None:
        wurzel = Path(settings.BASE_DIR) / "static"
        self.assertTrue((wurzel / "vendor/htmx/htmx.min.js").is_file())
        self.assertTrue((wurzel / "vendor/htmx/LICENSE").is_file())
        self.assertTrue((wurzel / "artikelsuche.js").is_file())
        js = (wurzel / "artikelsuche.js").read_text()
        self.assertNotIn("eval(", js)
