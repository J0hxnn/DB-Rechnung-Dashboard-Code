"""T-070: Überblick Kanal × Land wie das Excel-Blatt „Überblick“."""

import io
from datetime import UTC, date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from openpyxl import load_workbook

from apps.imports.models import (
    Artikel,
    Datenzeile,
    Import,
    Kanal,
    Kostenart,
    Periode,
    Stufe,
)
from apps.reports import ueberblick as modul
from apps.reports.ueberblick import baue_ueberblick
from apps.sls.models import SlsRechnung

D = Decimal
SEITE = "/auswertung/ueberblick/?von=2026-03&bis=2026-03"


class Basis(TestCase):
    """AY: Beleg 1000001 (DE) und 1000002 (AT, mit Versandartikel 1000); Shopify: 1000003 (DE),
    1000004 ohne SLS-Rechnung (unbekannt)."""

    def setUp(self):
        self.periode = Periode.objects.create(
            jahr=2026, monat=3, beginn=date(2026, 3, 1), ende=date(2026, 3, 31)
        )
        self.ay = Kanal.objects.create(name="AY")
        self.shopify = Kanal.objects.create(name="Shopify")
        stufe = Stufe.objects.create(
            name="DB I", reihenfolge=1, bezugsobjekt=Stufe.Bezug.ARTIKEL
        )
        self.var = Kostenart.objects.create(
            name="Wareneinsatz", stufe=stufe, begruendung="x"
        )
        self.a = Artikel.objects.create(
            artikelnummer="A", bezeichnung="a", einstandspreis=D("1")
        )
        self.b = Artikel.objects.create(
            artikelnummer="B", bezeichnung="b", einstandspreis=D("1")
        )
        self.versand = Artikel.objects.create(
            artikelnummer="1000", bezeichnung="Versand", einstandspreis=D("0")
        )
        self.lauf = {
            k: Import.objects.create(
                periode=self.periode,
                kanal=k,
                quelle="t",
                status=Import.Status.UEBERNOMMEN,
            )
            for k in (self.ay, self.shopify)
        }
        self.nr = 0
        self.z(self.ay, "1000001", self.a, None, "100")
        self.z(self.ay, "1000001", self.a, self.var, "40")
        self.z(self.ay, "1000002", self.a, None, "50")
        self.z(self.ay, "1000002", self.versand, None, "5")
        self.z(self.ay, "1000002", self.a, self.var, "10")
        self.z(self.shopify, "1000003", self.b, None, "80")
        self.z(self.shopify, "1000003", self.b, self.var, "30")
        self.z(self.shopify, "1000004", self.b, None, "20")
        self.z(self.shopify, "1000004", self.b, self.var, "5")
        sls = Import.objects.create(
            periode=self.periode,
            kanal=self.ay,
            quelle="sls",
            status=Import.Status.UEBERNOMMEN,
        )
        for i, (auftrag, land) in enumerate(
            (
                ("1000001", "Deutschland"),
                ("1000002", "Österreich"),
                ("1000003", "Deutschland"),
            ),
            1,
        ):
            SlsRechnung.objects.create(
                import_lauf=sls,
                zeile_nr=i,
                historydatum=date(2026, 3, 5),
                belegnummer=f"26000000{i}",
                auftragsnummer=auftrag,
                auftrag_schluessel=auftrag,
                land=land,
                anzahl_artikel=1,
                gesamt=D("5"),
            )

    def z(self, kanal, beleg, artikel, kostenart, betrag):
        self.nr += 1
        Datenzeile.objects.create(
            import_lauf=self.lauf[kanal],
            zeile_nr=self.nr,
            bestellnummer=beleg,
            belegzeit=datetime(2026, 3, 5, tzinfo=UTC),
            kanal=kanal,
            artikel=artikel,
            kostenart=kostenart,
            betrag=D(betrag),
            basis="netto",
        )


def zellen(u, schluessel):
    b = u.block(schluessel)
    return {
        z.kanal: dict(zip(u.laender, z.werte, strict=True)) | {"Summe": z.summe}
        for z in b.zeilen
    } | {
        "Summe": dict(zip(u.laender, b.summenzeile.werte, strict=True))
        | {"Summe": b.summenzeile.summe}
    }


class RechnungTest(Basis):
    def setUp(self):
        super().setUp()
        self.u = baue_ueberblick([self.periode])

    def test_aufbau_wie_die_excel(self):
        self.assertEqual(
            [b.schluessel for b in self.u.bloecke],
            ["db", "belege", "db_je_beleg", "artikelzeilen", "db_je_artikelzeile"],
        )
        self.assertEqual(
            [b.titel for b in self.u.bloecke][:2], ["Summe DB", "Anzahl Belege"]
        )
        self.assertEqual(self.u.laender[0], "Deutschland")  # die meisten Belege zuerst
        self.assertEqual(
            set(self.u.laender), {"Deutschland", "Österreich", "unbekannt"}
        )
        self.assertEqual(
            [z.kanal for z in self.u.block("db").zeilen], ["AY", "Shopify"]
        )

    def test_summe_db_je_kanal_und_land(self):
        z = zellen(self.u, "db")
        self.assertEqual(z["AY"]["Deutschland"], D("60"))
        self.assertEqual(z["AY"]["Österreich"], D("45"))  # 50 + 5 Versand − 10
        self.assertEqual(z["Shopify"]["Deutschland"], D("50"))
        self.assertEqual(z["Shopify"]["unbekannt"], D("15"))  # Beleg ohne SLS-Rechnung
        self.assertEqual((z["AY"]["Summe"], z["Shopify"]["Summe"]), (D("105"), D("65")))
        self.assertEqual(
            (z["Summe"]["Deutschland"], z["Summe"]["Summe"]), (D("110"), D("170"))
        )

    def test_anzahl_belege_und_artikelzeilen_ohne_versandartikel(self):
        b = zellen(self.u, "belege")
        self.assertEqual(
            (b["AY"]["Deutschland"], b["AY"]["Österreich"], b["Summe"]["Summe"]),
            (D(1), D(1), D(4)),
        )
        a = zellen(self.u, "artikelzeilen")
        self.assertEqual(
            a["AY"]["Österreich"], D(1)
        )  # die Versandzeile (Artikel 1000) zählt nicht
        self.assertEqual(a["Summe"]["Summe"], D(4))

    def test_verhaeltnisse_sind_summe_durch_summe(self):
        je_beleg = zellen(self.u, "db_je_beleg")
        self.assertEqual(je_beleg["AY"]["Deutschland"], D("60"))
        self.assertEqual(je_beleg["Summe"]["Deutschland"], D("55"))  # 110 / 2 Belege
        self.assertEqual(
            je_beleg["Summe"]["Summe"], D("42.5")
        )  # 170 / 4, nicht der Schnitt der Verhältnisse
        je_zeile = zellen(self.u, "db_je_artikelzeile")
        self.assertEqual(je_zeile["AY"]["Österreich"], D("45"))
        self.assertEqual(je_zeile["Summe"]["Summe"], D("42.5"))

    def test_leere_zelle_ist_none_wie_iferror(self):
        je_beleg = zellen(self.u, "db_je_beleg")
        self.assertIsNone(
            je_beleg["AY"]["unbekannt"]
        )  # kein Beleg: Verhältnis nicht verfügbar
        self.assertEqual(zellen(self.u, "belege")["AY"]["unbekannt"], D(0))

    def test_gesamt_stimmt_mit_der_kennzahlenseite(self):
        from apps.reports.auswertung import summen
        from calc import formeln

        s = summen(self.periode)
        self.assertEqual(
            zellen(self.u, "db")["Summe"]["Summe"],
            formeln.db(s.erloese, s.variable_kosten),
        )
        self.assertEqual(
            (
                zellen(self.u, "belege")["Summe"]["Summe"],
                zellen(self.u, "artikelzeilen")["Summe"]["Summe"],
            ),
            (D(s.belege), D(s.artikelzeilen)),
        )

    def test_kanal_und_artikelfilter(self):
        nur_ay = baue_ueberblick([self.periode], kanal_id=self.ay.pk)
        self.assertEqual([z.kanal for z in nur_ay.block("db").zeilen], ["AY"])
        nur_b = baue_ueberblick([self.periode], artikel="B")
        self.assertEqual(zellen(nur_b, "artikelzeilen")["Summe"]["Summe"], D(2))

    def test_reihenfolge_der_kanaele_ist_einstellbar(self):
        alt = modul.KANAL_REIHENFOLGE
        modul.KANAL_REIHENFOLGE = ("Shopify", "AY")
        try:
            u = baue_ueberblick([self.periode])
        finally:
            modul.KANAL_REIHENFOLGE = alt
        self.assertEqual([z.kanal for z in u.block("db").zeilen], ["Shopify", "AY"])

    def test_ohne_sls_rechnungen_alles_unbekannt(self):
        SlsRechnung.objects.all().delete()
        u = baue_ueberblick([self.periode])
        self.assertEqual(u.laender, ["unbekannt"])
        self.assertEqual(zellen(u, "db")["Summe"]["Summe"], D("170"))


class SeiteUndExport(Basis):
    def setUp(self):
        super().setUp()
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))

    def test_seite_zeigt_fuenf_bloecke_mit_laendern_und_summen(self):
        html = self.client.get(SEITE).content.decode()
        for titel in (
            "Summe DB",
            "Anzahl Belege",
            "DB je Beleg",
            "Anzahl Artikelzeilen",
            "DB je Artikelzeile",
        ):
            self.assertIn(titel, html)
        self.assertEqual(html.count("data-block="), 5)
        for land in ("Deutschland", "Österreich", "unbekannt"):
            self.assertIn(f'<th scope="col">{land}</th>', html)
        db = html[html.index('data-block="db"') : html.index('data-block="belege"')]
        self.assertIn("170,00 €", db)  # Summe
        self.assertIn("105,00 €", db)  # Zeilensumme AY
        belege = html[
            html.index('data-block="belege"') : html.index('data-block="db_je_beleg"')
        ]
        self.assertNotIn("€", belege)

    def test_filter_und_link_zur_monatstabelle(self):
        html = self.client.get(SEITE + f"&kanal={self.shopify.pk}").content.decode()
        self.assertNotIn('<th scope="row">AY</th>', html)
        self.assertIn('<th scope="row">Shopify</th>', html)
        self.assertIn(
            "/auswertung/ueberblick/?",
            self.client.get("/auswertung/tabelle/?von=2026-03").content.decode(),
        )

    def test_excel_export_je_block(self):
        r = self.client.get(
            "/auswertung/ueberblick.xlsx?von=2026-03&bis=2026-03&block=db"
        )
        self.assertEqual(r.status_code, 200)
        self.assertIn("ueberblick-db-2026-03-2026-03.xlsx", r["Content-Disposition"])
        t = [
            [c.value for c in z]
            for z in load_workbook(io.BytesIO(r.content)).active.iter_rows()
        ]
        self.assertEqual(t[0][0], "Kanal")
        self.assertEqual(t[0][-1], "Summe")
        zeilen = {z[0]: z for z in t[1:]}
        self.assertEqual(D(str(zeilen["Summe"][-1])), D("170"))
        self.assertEqual(D(str(zeilen["AY"][-1])), D("105"))
        verhaeltnis = [
            [c.value for c in z]
            for z in load_workbook(
                io.BytesIO(
                    self.client.get(
                        "/auswertung/ueberblick.xlsx?von=2026-03&block=db_je_beleg"
                    ).content
                )
            ).active.iter_rows()
        ]
        self.assertEqual(
            D(str({z[0]: z for z in verhaeltnis[1:]}["Summe"][-1])), D("42.5")
        )
        self.assertIsNone(
            {z[0]: z for z in verhaeltnis[1:]}["AY"][t[0].index("unbekannt")]
        )

    def test_export_fehlerfaelle(self):
        self.assertEqual(
            self.client.get(
                "/auswertung/ueberblick.xlsx?von=2026-03&block=quatsch"
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.get("/auswertung/ueberblick.xlsx?block=db").status_code, 200
        )  # Standard: neueste Periode

    def test_stufenfehler_blockiert(self):
        Kostenart.objects.filter(name="Wareneinsatz").update(stufe=None)
        self.assertIn("blockiert", self.client.get(SEITE).content.decode())
        self.assertEqual(
            self.client.get("/auswertung/ueberblick.xlsx?von=2026-03").status_code, 400
        )

    def test_login_pflicht(self):
        self.client.logout()
        for pfad in (SEITE, "/auswertung/ueberblick.xlsx?block=db"):
            r = self.client.get(pfad)
            self.assertEqual(r.status_code, 302, pfad)
            self.assertTrue(r["Location"].startswith("/login/"))
