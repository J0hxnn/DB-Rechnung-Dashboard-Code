"""T-108: Abgrenzung DB1 und DB2 (nach Ads), Standardstufen und Anzeige je Stufe."""

from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase

from apps.imports.models import Kostenart, Stufe
from apps.imports.stufen_standard import STANDARD_KOSTENARTEN, STANDARD_STUFEN
from calc.stufen import PRUEFFRAGE, Zuordnung, pruefe_zuordnungen


def anlegen() -> str:
    ausgabe = StringIO()
    call_command("stufen_anlegen", stdout=ausgabe)
    return ausgabe.getvalue()


class StandardDefinitionTest(TestCase):
    def test_zwei_stufen_in_fester_reihenfolge(self):
        namen = [s.name for s in sorted(STANDARD_STUFEN, key=lambda s: s.reihenfolge)]
        self.assertEqual(namen, ["DB1", "DB2 (nach Ads)"])

    def test_db2_heisst_nach_ads(self):
        self.assertIn("DB2 (nach Ads)", [s.name for s in STANDARD_STUFEN])

    def test_db1_umfasst_die_kosten_der_excel_kette(self):
        db1 = {k.name for k in STANDARD_KOSTENARTEN if k.stufe == "DB1"}
        self.assertEqual(
            db1,
            {
                "Wareneinsatz",
                "Provision",
                "Hinversand",
                "Retoure Bearbeitung",
                "Retoure Versand",
            },
        )

    def test_db2_umfasst_genau_die_ads(self):
        db2 = {k.name for k in STANDARD_KOSTENARTEN if k.stufe == "DB2 (nach Ads)"}
        self.assertEqual(db2, {"Ads direkt", "Ads geschlüsselt"})

    def test_jede_kostenart_hat_genau_eine_stufe_und_eine_begruendung(self):
        namen = [k.name for k in STANDARD_KOSTENARTEN]
        self.assertEqual(len(namen), len(set(namen)))
        stufen = {s.name for s in STANDARD_STUFEN}
        for k in STANDARD_KOSTENARTEN:
            self.assertIn(k.stufe, stufen)
            self.assertTrue(k.begruendung.strip(), k.name)

    def test_die_standarddefinition_besteht_die_stufenpruefung(self):
        pruefe_zuordnungen(
            [Zuordnung(k.name, k.stufe, k.begruendung) for k in STANDARD_KOSTENARTEN]
        )

    def test_prueffrage_ist_dokumentiert(self):
        self.assertIn("Bezugsobjekt", PRUEFFRAGE)


class BefehlTest(TestCase):
    def test_legt_stufen_und_kostenarten_an(self):
        anlegen()
        self.assertEqual(
            list(Stufe.objects.values_list("name", flat=True)),
            ["DB1", "DB2 (nach Ads)"],
        )
        k = Kostenart.objects.get(name="Ads direkt")
        self.assertEqual(k.stufe.name, "DB2 (nach Ads)")
        self.assertTrue(k.begruendung)
        self.assertEqual(Kostenart.objects.get(name="Wareneinsatz").stufe.name, "DB1")

    def test_ist_idempotent(self):
        anlegen()
        zaehler = (Stufe.objects.count(), Kostenart.objects.count())
        anlegen()
        self.assertEqual((Stufe.objects.count(), Kostenart.objects.count()), zaehler)

    def test_ueberschreibt_keine_gepflegten_werte(self):
        anlegen()
        k = Kostenart.objects.get(name="Provision")
        k.begruendung = "Von Hand geändert."
        k.save()
        anlegen()
        k.refresh_from_db()
        self.assertEqual(k.begruendung, "Von Hand geändert.")

    def test_ordnet_vorhandene_kostenart_ohne_stufe_zu(self):
        Kostenart.objects.create(name="Provision")
        anlegen()
        self.assertEqual(Kostenart.objects.get(name="Provision").stufe.name, "DB1")

    def test_bricht_bei_abweichender_zuordnung_ab(self):
        db1 = Stufe.objects.create(name="Andere", reihenfolge=5, bezugsobjekt="firma")
        Kostenart.objects.create(name="Provision", stufe=db1)
        with self.assertRaises(CommandError) as ctx:
            anlegen()
        self.assertIn("Provision", str(ctx.exception))

    def test_bricht_bei_belegter_reihenfolge_ab(self):
        Stufe.objects.create(name="Fremd", reihenfolge=1, bezugsobjekt="firma")
        with self.assertRaises(CommandError) as ctx:
            anlegen()
        self.assertIn("Reihenfolge", str(ctx.exception))


class SeiteTest(TestCase):
    def setUp(self):
        self.nutzer = get_user_model().objects.create_user("anna", password="x")

    def test_ohne_anmeldung_umleitung_zum_login(self):
        r = self.client.get("/auswertung/stufen/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("login", r["Location"])

    def test_zeigt_je_stufe_die_kostenarten(self):
        anlegen()
        self.client.force_login(self.nutzer)
        r = self.client.get("/auswertung/stufen/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "DB2 (nach Ads)")
        self.assertContains(r, "DB1")
        for name in (
            "Wareneinsatz",
            "Provision",
            "Hinversand",
            "Ads direkt",
            "Ads geschlüsselt",
        ):
            self.assertContains(r, name)

    def test_stufen_stehen_in_der_reihenfolge_und_kostenarten_je_stufe(self):
        anlegen()
        self.client.force_login(self.nutzer)
        stufen = self.client.get("/auswertung/stufen/").context["stufen"]
        self.assertEqual([s["name"] for s in stufen], ["DB1", "DB2 (nach Ads)"])
        self.assertEqual(
            [k["name"] for k in stufen[1]["kostenarten"]],
            ["Ads direkt", "Ads geschlüsselt"],
        )

    def test_zeigt_die_begruendung(self):
        anlegen()
        self.client.force_login(self.nutzer)
        text = STANDARD_KOSTENARTEN[0].begruendung
        self.assertContains(self.client.get("/auswertung/stufen/"), text)

    def test_kostenart_ohne_stufe_wird_gewarnt(self):
        anlegen()
        Kostenart.objects.create(name="Verpackung")
        self.client.force_login(self.nutzer)
        r = self.client.get("/auswertung/stufen/")
        self.assertContains(r, "ohne Stufe")
        self.assertContains(r, "Verpackung")

    def test_ohne_stufen_steht_ein_hinweis_da(self):
        self.client.force_login(self.nutzer)
        r = self.client.get("/auswertung/stufen/")
        self.assertContains(r, "stufen_anlegen")

    def test_namen_werden_escaped(self):
        s = Stufe.objects.create(name="<b>x</b>", reihenfolge=1, bezugsobjekt="artikel")
        Kostenart.objects.create(name="<i>y</i>", stufe=s)
        self.client.force_login(self.nutzer)
        r = self.client.get("/auswertung/stufen/")
        self.assertNotContains(r, "<b>x</b>")
        self.assertContains(r, "&lt;b&gt;x&lt;/b&gt;")

    def test_nur_lesend(self):
        self.client.force_login(self.nutzer)
        self.assertEqual(self.client.post("/auswertung/stufen/", {}).status_code, 405)
