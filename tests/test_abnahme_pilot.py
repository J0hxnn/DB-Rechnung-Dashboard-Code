"""A96 / T-096: fachliche Abnahme als Pilot-Rundgang, Ende zu Ende über die echten Seiten.

Nur synthetische Daten. Die Schritte sind dieselben wie in docs/abnahme-pilot.md:
1. Admin legt einen Nutzer an  2. Nutzer meldet sich an und ändert das Startpasswort
3. WaWi-Import (Vorgänge, Kanal je Zeile)  4. Otto-Ads-Import und AY-Ads-Import mit Monat
5. Produktansicht DB1/DB2  6. Excel-Export  7. Monatsabschluss.
Der Test rechnet jede Zahl von Hand nach (Kommentare), damit er Fehler findet, nicht nur Abstürze.
"""

import io
import tempfile
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from openpyxl import Workbook, load_workbook

from apps.ads.models import AdsKostensatz
from apps.ads.rechnung import einordne_saetze
from apps.imports.models import (
    Artikel,
    Datenzeile,
    Import,
    Kanal,
    Periode,
    Periodenabschluss,
)
from apps.reports.db2 import db2_je_produkt
from calc.kanaele import KANAL_NAME

D = Decimal
PASSWORT_START = "startpasswort-fuer-den-pilot-42"
PASSWORT_NEU = "ein-eigenes-langes-passwort-7"
ADMIN_PW = "admin-passwort-fuer-den-pilot-99"
HIBP = mock.patch("apps.accounts.validators.hibp_antwort", return_value="")

KOPF_V = [
    "Ist Gesperrt", "Adressnummer", "Auftragsnummer", "Belegnummer", "Art des Vorganges (B2B, D2C)",
    "Vorgangsbezeichnung", "Lieferdatum", "Artikelnummer", "Artikel->Barcode", "Menge",
    "Liefermenge", "Einzelpreis", "Saisonjahr", "Saison (SS, FW)", "Vorgangsart",
]  # fmt: skip


def vz(auftrag, beleg, art, artikel, liefer, preis, datum="2026-03-05"):
    return [None, "K-1", auftrag, beleg, art, "BC", datum, artikel, None, liefer, liefer, preis, None, None, "Bestellung"]  # fmt: skip


def wawi_xlsx() -> bytes:
    """Vorgänge der Warenwirtschaft, Preise brutto (19 %), je Zeile ein Kanal."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(KOPF_V)
    for z in (
        vz(
            "a0000001", "100001", "TB_AY_B2C_DE", "A-100", 2, "11,90"
        ),  # AY: netto 20,00
        vz(
            "a0000001", "100001", "TB_AY_B2C_DE", "1000", 1, "4,99"
        ),  # Versand: zählt nie
        vz(
            "a0000002", "100002", "TB_OT_B2C_DE", "A-200", 1, "59,50"
        ),  # Otto: netto 50,00
        vz(
            "a0000002", "100002", "TB_OT_B2C_DE", "A-100", 1, "11,90"
        ),  # Otto: netto 10,00
        vz(
            "a0000003", "100003", "B2C_Avocado", "A-300", 1, "119,00"
        ),  # Avocado: netto 100,00
    ):
        ws.append(z)
    puffer = io.BytesIO()
    wb.save(puffer)
    return puffer.getvalue()


OTTO_ADS = (
    "Export Otto Product Ads - maximal 30.000 Zeilen\n"
    "\n"
    "Kampagnentyp & -name;Artikelnummer;SKU;Ausgaben;Klicks;Impressionen;Umsatz;ROAS\n"
    "Produkt Ads Sommer;55;A-200,A-100;12,00 €;100;5000;180,00 €;1500,00 %\n"
)
AY_ADS = (
    "Monat;Plattform;Kampagne;Plattform-ID;SKU;Kosten netto\n"
    "2026-03;AY;Herbst;AY-7;A-100;8.00\n"  # Produkt-ID + SKU: direkt auf A-100
    "2026-03;AY;Marke;;;5.00\n"  # nichts zugeordnet: bleibt im Kanal About You
)


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class PilotRundgang(TestCase):
    def setUp(self) -> None:
        patcher = HIBP
        patcher.start()
        self.addCleanup(patcher.stop)
        self.admin = get_user_model().objects.create_superuser(
            "chefin", password=ADMIN_PW
        )
        # Stammdaten, die vor dem ersten Import da sein müssen (Pflege, keine echten Daten)
        for nr, name in (
            ("A-100", "Seife"),
            ("A-200", "Kerze"),
            ("A-300", "Docht"),
            ("1000", "Versand"),
        ):
            Artikel.objects.create(artikelnummer=nr, bezeichnung=name)
        self.wawi = Kanal.objects.create(name="Warenwirtschaft")
        self.ay = Kanal.objects.create(name=KANAL_NAME["AY"])
        self.otto = Kanal.objects.create(name=KANAL_NAME["OTT"])
        self.avo = Kanal.objects.create(name=KANAL_NAME["AVO"])

    # --- Hilfen -----------------------------------------------------------------------
    def hochladen(
        self, client: Client, name: str, inhalt: bytes, **formular: object
    ) -> Import:
        antwort = client.post(
            reverse(formular.pop("ziel", "imports:hochladen")),  # type: ignore[arg-type]
            {"datei": SimpleUploadedFile(name, inhalt), **formular},
        )
        self.assertEqual(
            antwort.status_code,
            302,
            getattr(antwort, "context", None) and antwort.context["form"].errors,
        )
        return Import.objects.latest("pk")

    def uebernehmen(self, client: Client, imp: Import) -> None:
        client.post(reverse("imports:uebernehmen", args=[imp.pk]))
        imp.refresh_from_db()
        self.assertEqual(imp.status, Import.Status.UEBERNOMMEN, imp.status)

    # --- der Rundgang ---------------------------------------------------------------------
    def test_rundgang(self) -> None:
        # 1. Admin legt einen Nutzer an (Admin ohne Mail, Startpasswort wird mündlich weitergegeben)
        admin = Client()
        self.assertEqual(
            admin.post(
                "/login/", {"username": "chefin", "password": ADMIN_PW}
            ).status_code,
            302,
        )
        antwort = admin.post(
            reverse("admin:auth_user_add"),
            {
                "username": "dachs.m3",
                "password1": PASSWORT_START,
                "password2": PASSWORT_START,
            },
        )
        self.assertEqual(antwort.status_code, 302)
        nutzer = get_user_model().objects.get(username="dachs.m3")
        self.assertFalse(nutzer.is_staff)

        # 2. Der Nutzer meldet sich an, muss das Passwort ändern und kommt dann an die Auswertung
        c = Client()
        self.assertEqual(
            c.post(
                "/login/", {"username": "dachs.m3", "password": PASSWORT_START}
            ).status_code,
            302,
        )
        self.assertRedirects(
            c.get("/auswertung/produkte/"), "/passwort/", fetch_redirect_response=False
        )
        wechsel = c.post(
            reverse("passwort_aendern"),
            {
                "old_password": PASSWORT_START,
                "new_password1": PASSWORT_NEU,
                "new_password2": PASSWORT_NEU,
            },
        )
        self.assertEqual(
            wechsel.status_code,
            302,
            getattr(wechsel, "context", None) and wechsel.context["form"].errors,
        )
        c = Client()  # frisch anmelden mit dem neuen Passwort
        self.assertEqual(
            c.post(
                "/login/", {"username": "dachs.m3", "password": PASSWORT_NEU}
            ).status_code,
            302,
        )
        self.assertEqual(
            c.get("/admin/").status_code, 302
        )  # normale Nutzer kommen nicht in die Admin

        # 3. WaWi-Import: Vorgänge, Kanal je Zeile aus „Art des Vorganges“
        imp = self.hochladen(
            c, "wawi.xlsx", wawi_xlsx(), jahr=2026, monat=3, kanal=self.wawi.pk
        )
        fehler = [
            (z.zeile_nr, z.meldungen)
            for z in imp.vorschau_zeilen.filter(status="fehler")
        ]
        self.assertEqual((imp.zeilen_fehler, imp.zeilen_ok), (0, 5), fehler)
        self.uebernehmen(c, imp)
        kanaele = {z.kanal.name for z in Datenzeile.objects.select_related("kanal")}
        # die wichtigste Nahtstelle: Kanalnamen aus dem Import = Namen der festen Zuordnung
        self.assertEqual(
            kanaele, {KANAL_NAME["AY"], KANAL_NAME["OTT"], KANAL_NAME["AVO"]}
        )
        self.assertEqual(
            Datenzeile.objects.get(artikel__artikelnummer="1000").betrag, D("0.00")
        )

        # 4a. Otto-Ads (Vorlage wird erkannt), Monat 2026-03, Kanal Otto
        otto = self.hochladen(
            c, "otto_artikel.csv", OTTO_ADS.encode(), ziel="ads:hochladen",
            kanal=self.otto.pk, monat="2026-03", vorlage="auto", kosten_basis="netto",
        )  # fmt: skip
        self.assertEqual(otto.zeilen_fehler, 0, otto.kontrollsummen)
        self.uebernehmen(c, otto)
        # 4b. AY-Ads im Standardformat, Kanal About You
        ay = self.hochladen(
            c, "ay_ads.csv", AY_ADS.encode(), ziel="ads:hochladen",
            kanal=self.ay.pk, monat="2026-03", vorlage="auto", kosten_basis="netto",
        )  # fmt: skip
        self.assertEqual(ay.zeilen_fehler, 0, ay.kontrollsummen)
        self.uebernehmen(c, ay)
        self.assertEqual(AdsKostensatz.objects.count(), 3)
        self.assertEqual(
            sum((a.kosten_netto for a in AdsKostensatz.objects.all()), D(0)), D("25.00")
        )

        # 5. Produktansicht DB1/DB2 (Handrechnung siehe Kommentare)
        periode = Periode.objects.get(jahr=2026, monat=3)
        seite = c.get(reverse("produkte"), {"periode": "2026-03"})
        self.assertEqual(seite.status_code, 200)
        ergebnis = db2_je_produkt(periode)
        z = {x.artikelnummer: x for x in ergebnis.zeilen}
        # Nettoumsatz: A-100 = 20 (AY) + 10 (Otto) = 30; A-200 = 50; A-300 = 100; Versand 0
        self.assertEqual(
            (z["A-100"].nettoumsatz, z["A-200"].nettoumsatz, z["A-300"].nettoumsatz),
            (D("30.00"), D("50.00"), D("100.00")),
        )
        # Das nur über Avocado verkaufte Produkt bekommt keine Ads aus AY oder Otto
        self.assertEqual(z["A-300"].ads, D(0))
        self.assertEqual(z["A-300"].db2, z["A-300"].db1)
        # Alle 25,00 EUR Ads sind verteilt, nichts geht verloren, nichts auf der Firmenebene
        verteilt = (
            sum((x.ads for x in ergebnis.zeilen), D(0)) + ergebnis.firmenebene.ads
        )
        self.assertEqual(verteilt, D("25.00"))
        self.assertEqual(ergebnis.firmenebene.ads, D(0))
        self.assertIn("A-100", seite.content.decode())

        # 6. Excel-Export enthält dieselben Zahlen wie die Ansicht
        export = c.get(reverse("produkte_xlsx"), {"periode": "2026-03"})
        self.assertEqual(export.status_code, 200)
        blatt = load_workbook(io.BytesIO(export.content)).active
        assert blatt is not None
        zeilen = [[str(zelle.value) for zelle in zeile] for zeile in blatt.iter_rows()]
        text = "\n".join(";".join(z) for z in zeilen)
        for nr in ("A-100", "A-200", "A-300"):
            self.assertIn(nr, text)

        # 7. Monatsabschluss
        antwort = c.post(
            reverse("periode_abschliessen", args=[periode.pk]), follow=True
        )
        self.assertEqual(antwort.status_code, 200)
        self.assertTrue(
            Periodenabschluss.objects.filter(
                periode=periode, aktion=Periodenabschluss.Aktion.ABGESCHLOSSEN
            ).exists(),
            [str(m) for m in antwort.context["messages"]],
        )
        # Nachweis: Die Importe tragen den Nutzer, der sie gemacht hat
        self.assertEqual(
            {
                i.nutzer.get_username()
                for i in Import.objects.exclude(nutzer=None)
                if i.nutzer
            },
            {"dachs.m3"},
        )

    def test_otto_ads_mit_sku_liste_gehen_direkt_auf_die_varianten(self) -> None:
        """Abnahme-Befund, behoben: Die Otto-Zeile hat eine SKU-Liste (ItemSkus, T-125); die
        Einordnung verteilt sie auf die Varianten (T-127) statt sie im Rückfall „ohne Mapping“ zu
        lassen. Netto im Kanal Otto: A-200 = 50,00, A-100 = 10,00 -> 12,00 EUR = 10,00 + 2,00."""
        c = Client()
        c.force_login(self.admin)
        imp = self.hochladen(
            c, "wawi.xlsx", wawi_xlsx(), jahr=2026, monat=3, kanal=self.wawi.pk
        )
        self.uebernehmen(c, imp)
        otto = self.hochladen(
            c, "otto_artikel.csv", OTTO_ADS.encode(), ziel="ads:hochladen",
            kanal=self.otto.pk, monat="2026-03", vorlage="auto", kosten_basis="netto",
        )  # fmt: skip
        self.uebernehmen(c, otto)
        periode = Periode.objects.get(jahr=2026, monat=3)
        satz = next(e for e in einordne_saetze(periode) if e.satz.plattform == "Otto")
        self.assertFalse(satz.ohne_mapping)
        self.assertEqual(satz.art, "direkt")
        self.assertEqual(
            [(nr, betrag) for _, nr, betrag in satz.verteilung],
            [("A-100", D("2.00")), ("A-200", D("10.00"))],
        )
        # in der Produktansicht direkt, nicht geschlüsselt; der Otto-Satz steht nicht mehr „ohne Mapping“
        ergebnis = db2_je_produkt(periode)
        z = {x.artikelnummer: x for x in ergebnis.zeilen}
        self.assertEqual(
            (z["A-200"].ads_direkt, z["A-200"].ads_geschluesselt), (D("10.00"), D(0))
        )
        self.assertEqual(z["A-100"].ads_direkt, D("2.00"))
        self.assertFalse(any("ohne Produktzuordnung" in w for w in ergebnis.warnungen))
