"""T-133: SLS-Versandrechnungen importieren, über die Belegnummer verknüpfen, abstimmen."""

import datetime as dt
import io
from decimal import Decimal
from pathlib import Path
from tempfile import mkdtemp

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from openpyxl import Workbook

from apps.imports import services
from apps.imports.models import Import, Kanal
from apps.sls import importieren
from apps.sls.models import SlsRechnung
from apps.sls.spalten import schlage_sls_zuordnung_vor
from apps.sls.verknuepfung import auftrag_schluessel, sls_je_beleg
from calc.vorgang import Parameter, Vorgang, rechne_vorgaenge

D = Decimal
BEISPIEL = (
    Path(__file__).resolve().parents[2]
    / "tests"
    / "fixtures"
    / "sls"
    / "rechnungen.csv"
)
KOPF = "Historydatum;Belegnummer;Auftragsnummer;Länderbezeichnung;Anz. Art.;Paketnummer;Pick;Pack;Pack weitere Art.;Versandpreis;Gesamt\n"


@override_settings(IMPORT_UPLOAD_DIR=Path(mkdtemp()))
class SlsBasis(TestCase):
    def setUp(self):
        self.nutzer = get_user_model().objects.create_user("u", password="x")
        self.kanal = Kanal.objects.create(name="Shop")

    def starte(self, text, name="sls.csv"):
        return importieren.starte_sls_import(
            io.BytesIO(text.encode("utf-8")), name, self.kanal, self.nutzer
        )

    def beispiel(self):
        return self.starte(BEISPIEL.read_text(encoding="utf-8"), "rechnungen.csv")


class FormatTest(SlsBasis):
    def test_spalten_der_excel_werden_ohne_zuordnung_erkannt(self):
        kopf = BEISPIEL.read_text(encoding="utf-8").splitlines()[0].split(";")
        z = schlage_sls_zuordnung_vor(kopf)
        self.assertEqual(
            z,
            {
                "historydatum": "Historydatum",
                "belegnummer": "Belegnummer",
                "auftragsnummer": "Auftragsnummer",
                "land": "Länderbezeichnung",
                "versandart": "Versandart",
                "gewicht": "Gewicht",
                "paketnummer": "Paketnummer",
                "anzahl_artikel": "Anz. Art.",
                "pick": "Pick",
                "pack": "Pack",
                "pack_weitere": "Pack weitere Art.",
                "versandpreis": "Versandpreis",
                "gesamt": "Gesamt",
            },
        )

    def test_beispieldatei_vorschau_und_kontrollsumme(self):
        imp = self.beispiel()
        self.assertEqual(
            (imp.zeilen_ok, imp.zeilen_warnung, imp.zeilen_fehler), (3, 1, 0)
        )  # die eine Warnung: Excel-Datumszahl als Text gelesen
        self.assertIn(
            "Excel-Datumszahl", str(imp.vorschau_zeilen.get(zeile_nr=5).meldungen)
        )
        k = imp.kontrollsummen
        self.assertEqual(D(k["summe_gesamt"]), D("30.65"))
        self.assertEqual(D(k["summe_versandpreis"]), D("25.29"))
        self.assertEqual(k["summe_artikel"], 7)
        self.assertEqual(
            (k["erster_tag"], k["letzter_tag"]), ("2026-03-01", "2026-03-04")
        )
        self.assertEqual(imp.zuordnung["art"], "sls")
        self.assertEqual(
            SlsRechnung.objects.count(), 0
        )  # Vorschau schreibt keine Daten

    def test_uebernahme_exakt_und_excel_datum(self):
        imp = self.beispiel()
        self.assertEqual(services.uebernehme(imp), 4)
        zeilen = {z.belegnummer: z for z in SlsRechnung.objects.all()}
        self.assertEqual(zeilen["2600000002"].gesamt, D("8.6400"))
        self.assertEqual(zeilen["2600000002"].land, "Österreich")
        self.assertEqual(zeilen["2600000002"].anzahl_artikel, 3)
        self.assertEqual(
            zeilen["2600000004"].historydatum, dt.date(2026, 3, 4)
        )  # Excel-Datumszahl
        self.assertEqual(sum(z.gesamt for z in zeilen.values()), D("30.65"))
        imp.refresh_from_db()
        self.assertEqual(imp.status, Import.Status.UEBERNOMMEN)

    def test_xlsx_mit_echten_zahlen_und_daten(self):
        mappe = Workbook()
        mappe.active.append(
            [
                "Historydatum",
                "Belegnummer",
                "Auftragsnummer",
                "Länderbezeichnung",
                "Anz. Art.",
                "Pick",
                "Pack",
                "Pack weitere Art.",
                "Versandpreis",
                "Gesamt",
            ]
        )
        mappe.active.append(
            [
                dt.datetime(2026, 3, 5),
                "2600000010",
                2600010,  # Zahl wie in der Excel-Spalte
                "Deutschland",
                2,
                0.6,
                0.5,
                0.32,
                4.39,
                5.81,
            ]
        )
        roh = io.BytesIO()
        mappe.save(roh)
        imp = importieren.starte_sls_import(
            io.BytesIO(roh.getvalue()), "r.xlsx", self.kanal, self.nutzer
        )
        self.assertEqual((imp.zeilen_ok, imp.zeilen_fehler), (1, 0))
        self.assertEqual(D(imp.kontrollsummen["summe_gesamt"]), D("5.81"))

    def test_gesamt_weicht_ab_warnung_gesamt_aus_der_datei_zaehlt(self):
        imp = self.starte(
            KOPF
            + "01.03.2026;2600000001;2600001;Deutschland;1;PK1;0.60;0.50;0.00;4.39;9.99\n"
        )
        self.assertEqual((imp.zeilen_warnung, imp.zeilen_fehler), (1, 0))
        self.assertIn("weicht", str(imp.vorschau_zeilen.get().meldungen))
        self.assertEqual(D(imp.kontrollsummen["summe_gesamt"]), D("9.99"))

    def test_fehlende_teilbetraege_zaehlen_null_ohne_warnung(self):
        imp = self.starte(
            "Historydatum;Belegnummer;Auftragsnummer;Länderbezeichnung;Anz. Art.;Gesamt\n01.03.2026;2600000001;2600001;Deutschland;2;5.49\n"
        )
        self.assertEqual(
            (imp.zeilen_ok, imp.zeilen_warnung, imp.zeilen_fehler), (1, 0, 0)
        )

    def test_fehlerfaelle(self):
        fehler = {
            "Anzahl 0": KOPF
            + "01.03.2026;2600000001;2600001;Deutschland;0;;0;0;0;1;1\n",
            "Datum": KOPF + "kein Datum;2600000001;2600001;Deutschland;1;;0;0;0;1;1\n",
            "Land leer": KOPF + "01.03.2026;2600000001;2600001;;1;;0;0;0;1;1\n",
            "Gesamt fehlt": KOPF
            + "01.03.2026;2600000001;2600001;Deutschland;1;;0;0;0;1;\n",
            "Zahl": KOPF + "01.03.2026;2600000001;2600001;Deutschland;1;;0;0;0;abc;1\n",
        }
        for name, text in fehler.items():
            with self.subTest(name):
                self.assertEqual(self.starte(text).zeilen_fehler, 1)

    def test_auftragsnummer_ist_pflicht_weil_sie_der_schluessel_ist(self):
        imp = self.starte(
            "Historydatum;Belegnummer;Länderbezeichnung;Anz. Art.;Gesamt\n01.03.2026;1;Deutschland;1;5\n"
        )
        self.assertIn("auftragsnummer", str(imp.vorschau_zeilen.first().meldungen))
        leer = self.starte(
            KOPF + "01.03.2026;2600000001;;Deutschland;1;;0;0;0;1;1\n", "l.csv"
        )
        self.assertEqual(leer.zeilen_fehler, 1)

    def test_pflichtspalte_fehlt(self):
        imp = self.starte(
            "Historydatum;Belegnummer;Auftragsnummer;Länderbezeichnung;Gesamt\n01.03.2026;1;2600001;Deutschland;5\n"
        )
        self.assertGreaterEqual(
            imp.zeilen_fehler + imp.vorschau_zeilen.filter(status="fehler").count(), 1
        )
        self.assertIn("anzahl_artikel", str(imp.vorschau_zeilen.first().meldungen))

    def test_doppelte_belegnummer_in_der_datei(self):
        zeile = "01.03.2026;2600000001;2600001;Deutschland;1;{paket};0;0;0;1;1\n"
        mit_paket = self.starte(KOPF + zeile.format(paket="P1") * 2)
        self.assertEqual(
            mit_paket.zeilen_fehler, 1
        )  # gleicher Beleg und gleiches Paket
        ohne_paket = self.starte(KOPF + zeile.format(paket="") * 2, "b.csv")
        self.assertEqual((ohne_paket.zeilen_fehler, ohne_paket.zeilen_warnung), (0, 1))
        zwei_pakete = self.starte(
            KOPF + zeile.format(paket="P1") + zeile.format(paket="P2"), "c.csv"
        )
        self.assertEqual((zwei_pakete.zeilen_ok, zwei_pakete.zeilen_fehler), (2, 0))


class KollisionUndRuecknahme(SlsBasis):
    def test_dieselbe_datei_zweimal_ist_eine_dublette(self):
        services.uebernehme(self.beispiel())
        zweiter = self.beispiel()
        with self.assertRaises(services.ImportFehler):
            services.uebernehme(zweiter)

    def test_gleiche_belegnummern_in_neuer_datei_verlangen_ersetzen(self):
        erster = self.beispiel()
        services.uebernehme(erster)
        neu = self.starte(
            KOPF
            + "01.03.2026;2600000001;2600001;Deutschland;1;PK001;0.60;0.50;0.00;4.39;5.49\n"
        )
        self.assertEqual(len(services.konflikte(neu)["bisherige"]), 1)
        with self.assertRaises(services.ImportFehler):
            services.uebernehme(neu)
        services.uebernehme(neu, services.ERSETZEN)
        erster.refresh_from_db()
        self.assertEqual(erster.status, Import.Status.ZURUECKGENOMMEN)
        self.assertEqual(
            SlsRechnung.objects.filter(belegnummer="2600000001").count(), 1
        )
        self.assertEqual(SlsRechnung.objects.filter(import_lauf=erster).count(), 0)

    def test_ruecknahme_entfernt_genau_die_zeilen_des_imports(self):
        erster = self.beispiel()
        services.uebernehme(erster)
        zweiter = self.starte(
            KOPF + "05.03.2026;2600000099;2600099;Deutschland;1;;0;0;0;1;1\n", "z.csv"
        )
        services.uebernehme(zweiter)
        self.assertEqual(SlsRechnung.objects.count(), 5)
        services.nimm_zurueck(erster, self.nutzer, "Test")
        self.assertEqual(
            list(SlsRechnung.objects.values_list("belegnummer", flat=True)),
            ["2600000099"],
        )

    def test_verwerfen_der_vorschau_loescht_nichts_produktives(self):
        imp = self.beispiel()
        services.verwirf_vorschau(imp)
        self.assertEqual(SlsRechnung.objects.count(), 0)


class AbstimmungTest(SlsBasis):
    def test_kontrollsumme_gleich_datei_und_uebernommene_daten(self):
        imp = self.beispiel()
        self.assertEqual(services.stimme_ab(imp), [])  # Vorschau: Kontrollsumme = Datei
        services.uebernehme(imp)
        self.assertEqual(services.stimme_ab(imp), [])  # und = übernommene Zeilen

    def test_abweichung_wird_gemeldet(self):
        imp = self.beispiel()
        services.uebernehme(imp)
        z = SlsRechnung.objects.first()
        SlsRechnung.objects.filter(pk=z.pk).update(gesamt=z.gesamt + D("1"))
        imp.refresh_from_db()
        abweichungen = services.stimme_ab(imp)
        self.assertTrue(any("summe_gesamt" in a for a in abweichungen), abweichungen)


class VerknuepfungTest(SlsBasis):
    """Verknüpfung wie die Excel: Vorgangs-Belegnummer (7-stellig) = SLS-Auftragsnummer."""

    def test_versand_je_artikel_und_land_ueber_die_auftragsnummer(self):
        services.uebernehme(self.beispiel())
        # 2608552 ist die Auftragsnummer; die 10-stellige SLS-Belegnummer (2600000002) zählt nicht
        info = sls_je_beleg(["2608552", "2608551", "gibt-es-nicht", "2600000002"])
        self.assertEqual(set(info), {"2608552", "2608551"})
        self.assertEqual(info["2608552"].je_artikel, D("8.64") / 3)  # ungerundet
        self.assertEqual(info["2608552"].land, "Österreich")
        self.assertEqual(info["2608551"].je_artikel, D("5.49"))

    def test_zahlschreibweise_wie_excel_mit_mal_eins(self):
        self.assertEqual(
            [
                auftrag_schluessel(x)
                for x in ("2608554", "02608554", " 2608554 ", "2608554.0", 2608554)
            ],
            ["2608554"] * 5,
        )
        for keine_zahl in ("A-77", "", "26085x4", "2608554,5", "-1", None):
            self.assertEqual(auftrag_schluessel(keine_zahl), "", keine_zahl)

    def test_beleg_in_anderer_schreibweise_trifft_dieselbe_zeile(self):
        services.uebernehme(self.beispiel())
        info = sls_je_beleg(["02608554", "2608554.0"])
        self.assertEqual(set(info), {"02608554", "2608554.0"})
        self.assertEqual(info["02608554"], info["2608554.0"])
        self.assertEqual(info["02608554"].land, "Frankreich")

    def test_erster_treffer_gilt_keine_summe(self):
        text = (
            KOPF
            + "01.03.2026;2600000050;2600050;Deutschland;1;P1;0;0;0;4;4\n"
            + "02.03.2026;2600000051;2600050;Schweiz;3;P2;0;0;0;6;6\n"
        )
        services.uebernehme(self.starte(text))
        info = sls_je_beleg(["2600050"])["2600050"]
        self.assertEqual(
            info.je_artikel, D(4)
        )  # nur die erste Zeile: 4 / 1, nicht (4+6)/(1+3)
        self.assertEqual(info.land, "Deutschland")

    def test_bei_mehreren_importen_gilt_der_aeltere(self):
        services.uebernehme(
            self.starte(
                KOPF + "01.03.2026;2600000060;2600060;Deutschland;1;;0;0;0;3;3\n",
                "alt.csv",
            )
        )
        services.uebernehme(
            self.starte(
                KOPF + "02.03.2026;2600000061;2600060;Schweiz;1;;0;0;0;9;9\n", "neu.csv"
            )
        )
        self.assertEqual(sls_je_beleg(["2600060"])["2600060"].land, "Deutschland")

    def test_nur_uebernommene_importe_zaehlen(self):
        vorschau = self.beispiel()
        self.assertEqual(sls_je_beleg(["2608551"]), {})
        services.uebernehme(vorschau)
        self.assertIn("2608551", sls_je_beleg(["2608551"]))
        services.nimm_zurueck(vorschau, self.nutzer)
        self.assertEqual(sls_je_beleg(["2608551"]), {})

    def test_viele_belege_in_bloecken(self):
        belege = [f"{n:07d}" for n in range(1, 1200)]
        self.assertEqual(sls_je_beleg(belege), {})

    def test_hinversand_im_rechenkern_aus_sls_je_artikel(self):
        services.uebernehme(self.beispiel())
        info = sls_je_beleg(["2608552"])["2608552"]
        parameter = Parameter(
            ust_satz=D("0.19"),
            provision={"Shop": D("0.1")},
            bearbeitung_je_stueck=D("1"),
            rueckversand={"Deutschland": D("4")},
            standardland="Deutschland",
        )

        def vorgang(artikel, menge):
            return Vorgang(
                "2608552",
                "Shop",
                artikel,
                D("119"),
                menge,
                D(0),
                D("1"),
                info.je_artikel,
                info.land,
            )

        normal, versand = rechne_vorgaenge(
            [vorgang("A-100", D(2)), vorgang("1000", D(1))], parameter
        )
        self.assertEqual(
            normal.sls_hinversand, D("8.64") / 3 * 2
        )  # Versand je Artikel × gelieferte Menge
        self.assertEqual(
            versand.sls_hinversand, D(0)
        )  # Artikel 1000 ist Versand, kein Hinversand


class SeitenTest(SlsBasis):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.nutzer)

    def test_hochladen_zeigt_vorschau_mit_kontrollsumme(self):
        r = self.client.post(
            "/sls/import/",
            {"datei": io.BytesIO(BEISPIEL.read_bytes()), "kanal": self.kanal.pk},
        )
        self.assertEqual(r.status_code, 200)  # BytesIO ohne Namen: Formular lehnt ab
        from django.core.files.uploadedfile import SimpleUploadedFile

        r = self.client.post(
            "/sls/import/",
            {
                "datei": SimpleUploadedFile("rechnungen.csv", BEISPIEL.read_bytes()),
                "kanal": self.kanal.pk,
            },
            follow=True,
        )
        self.assertContains(r, "Gesamt (Versand)")
        self.assertContains(r, "30.65")
        self.assertContains(r, "2600000002")
        self.assertContains(r, "Österreich")

    def test_ohne_anmeldung_login(self):
        self.client.logout()
        r = self.client.get("/sls/import/")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("/login/"))

    def test_unbrauchbare_datei_wird_abgelehnt(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        r = self.client.post(
            "/sls/import/",
            {"datei": SimpleUploadedFile("x.exe", b"MZ\x90"), "kanal": self.kanal.pk},
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Import.objects.count(), 0)

    def test_doku_und_beispieldatei_vorhanden(self):
        doku = (
            Path(__file__).resolve().parents[2] / "docs" / "sls-eingangsformat.md"
        ).read_text(encoding="utf-8")
        for spalte in (
            "Historydatum",
            "Belegnummer",
            "Länderbezeichnung",
            "Anz. Art.",
            "Gesamt",
        ):
            self.assertIn(spalte, doku)
        self.assertIn("tests/fixtures/sls/rechnungen.csv", doku)
