"""T-027, Kriterium 2: Originaldateien nur nach Login und nur über nicht erratbare Kennungen."""

import re
import tempfile
from pathlib import Path

from django.test import override_settings
from django.urls import reverse

from .models import Import
from .test_import import CSV, ImportTestBasis

UPLOADS = Path(tempfile.mkdtemp())


@override_settings(IMPORT_UPLOAD_DIR=UPLOADS)
class OriginaldateiTest(ImportTestBasis):
    def setUp(self):
        self.imp = self.starte(name="umsatz märz.csv")
        self.url = reverse("imports:originaldatei", args=[self.imp.abruf_token])

    def test_kennung_ist_zufaellig_und_nicht_die_laufende_nummer(self):
        zwei = self.starte(text=CSV + "\n", name="zwei.csv")
        for imp in (self.imp, zwei):
            self.assertRegex(imp.abruf_token, r"^[0-9a-f]{32}$")  # 128 Bit
        self.assertNotEqual(self.imp.abruf_token, zwei.abruf_token)
        self.assertNotEqual(self.imp.abruf_token, str(self.imp.pk))

    def test_ohne_anmeldung_login(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("/login/"))

    def test_nach_login_wird_die_datei_geliefert(self):
        self.client.force_login(self.nutzer)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b"".join(r.streaming_content), CSV.encode())
        self.assertIn("attachment", r["Content-Disposition"])
        self.assertIn("umsatz", r["Content-Disposition"])
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")
        self.assertIn("no-store", r["Cache-Control"])
        self.assertTrue(r["Content-Type"].startswith("text/csv"))

    def test_erratbare_und_ungueltige_kennungen_sind_404(self):
        self.client.force_login(self.nutzer)
        for token in (
            str(self.imp.pk),
            "1",
            "0" * 32,
            self.imp.abruf_token.upper(),
            self.imp.abruf_token[:-1],
            self.imp.abruf_token + "0",
            "..%2F..%2Fetc%2Fpasswd",
            "....",
        ):
            with self.subTest(token=token):
                self.assertEqual(
                    self.client.get(f"/import/datei/{token}/").status_code, 404
                )

    def test_datei_ohne_import_eintrag_ist_nicht_abrufbar(self):
        self.client.force_login(self.nutzer)
        fremd = "a" * 32
        (UPLOADS / f"{fremd}.csv").write_text("x;y\n")
        self.assertEqual(self.client.get(f"/import/datei/{fremd}/").status_code, 404)

    def test_verworfener_import_liefert_nichts_mehr(self):
        self.client.force_login(self.nutzer)
        token = self.imp.abruf_token
        self.client.post(reverse("imports:verwerfen", args=[self.imp.pk]))
        self.assertFalse(Import.objects.filter(pk=self.imp.pk).exists())
        self.assertEqual(self.client.get(f"/import/datei/{token}/").status_code, 404)

    def test_links_in_vorschau_und_protokoll_nutzen_die_kennung(self):
        self.client.force_login(self.nutzer)
        for seite in (
            reverse("imports:vorschau", args=[self.imp.pk]),
            reverse("imports:protokoll"),
        ):
            html = self.client.get(seite).content.decode()
            self.assertIn(self.url, html, seite)
            self.assertNotRegex(html, rf"/import/datei/{self.imp.pk}/")
        # kein Link auf Pfade oder das Upload-Verzeichnis
        self.assertNotIn(str(UPLOADS), html)

    def test_eintrag_ohne_datei_hat_keine_kennung(self):
        self.imp.datei_pfad = ""
        self.assertEqual(self.imp.abruf_token, "")
        self.imp.datei_pfad = "/tmp/nicht-zufaellig.csv"
        self.assertEqual(self.imp.abruf_token, "")

    def test_kein_media_oder_static_pfad_zu_uploads(self):
        self.client.force_login(self.nutzer)
        name = Path(self.imp.datei_pfad).name
        for pfad in (f"/media/{name}", f"/static/{name}", f"/data/uploads/{name}"):
            self.assertEqual(self.client.get(pfad).status_code, 404, pfad)
        self.assertTrue(re.fullmatch(r"[0-9a-f]{32}\.csv", name))
