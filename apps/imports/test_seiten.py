"""Import-Seiten laufen auf dem gemeinsamen Seitengerüst (templates/base.html, T-074b)."""

import re
import tempfile
from pathlib import Path

from django.test import override_settings
from django.urls import reverse

from .test_import import ImportTestBasis


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class Seitengeruest(ImportTestBasis):
    def setUp(self):
        self.client.force_login(self.nutzer)
        self.imp = self.starte()

    def seiten(self):
        return {
            "hochladen": reverse("imports:hochladen"),
            "vorschau": reverse("imports:vorschau", args=[self.imp.pk]),
            "protokoll": reverse("imports:protokoll"),
        }

    def test_alle_seiten_nutzen_base_html(self):
        for name, url in self.seiten().items():
            with self.subTest(seite=name):
                r = self.client.get(url)
                self.assertTemplateUsed(r, "base.html")
                self.assertContains(r, "joflo.css")
                self.assertContains(r, "joflo.js")
                self.assertContains(r, 'id="modusknopf"')
                self.assertContains(r, 'data-zweck="arbeit"')
                self.assertContains(r, "import.css")
                self.assertNotContains(r, "imports/base.html")

    def test_kein_inline_style_und_kein_inline_script(self):
        for name, url in self.seiten().items():
            with self.subTest(seite=name):
                html = self.client.get(url).content.decode()
                self.assertIsNone(re.search(r"\sstyle\s*=", html))
                self.assertNotIn("<style", html)
                self.assertEqual(re.findall(r"<script(?![^>]*\ssrc=)[^>]*>", html), [])

    def test_nachrichten_werden_angezeigt(self):
        url = reverse("imports:uebernehmen", args=[self.imp.pk])
        r = self.client.post(url, follow=True)
        self.assertContains(r, 'class="nachrichten"')
        self.assertContains(r, "Zeilen übernommen")

    def test_eigenes_geruest_ist_entfernt(self):
        pfad = Path(__file__).parent / "templates" / "imports" / "base.html"
        self.assertFalse(pfad.exists())
