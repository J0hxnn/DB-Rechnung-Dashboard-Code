from datetime import UTC, date, datetime
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.imports.models import Datenzeile, Import, Kanal, Kostenart, Periode, Stufe
from apps.reports import kennzahlen
from apps.reports.auswertung import summen
from apps.reports.kennzahlen import (
    KENNZAHLEN,
    Kennzahl,
    Summen,
    kennzahlen_der_periode,
    vergleich,
)
from calc import formeln
from calc.formeln import NV

D = Decimal


def periode_mit(jahr, monat, erloes, variabel, fix):
    """Synthetische Periode mit einer Erlös-, einer variablen und einer Fixkostenzeile."""
    p = Periode.objects.create(
        jahr=jahr, monat=monat, beginn=date(jahr, monat, 1), ende=date(jahr, monat, 28)
    )
    kanal, _ = Kanal.objects.get_or_create(name="Shop A")
    lauf = Import.objects.create(
        periode=p, kanal=kanal, quelle="test", status=Import.Status.UEBERNOMMEN
    )
    stufe_var, _ = Stufe.objects.get_or_create(
        name="DB I", defaults={"reihenfolge": 1, "bezugsobjekt": Stufe.Bezug.ARTIKEL}
    )
    stufe_fix, _ = Stufe.objects.get_or_create(
        name="DB II", defaults={"reihenfolge": 2, "bezugsobjekt": Stufe.Bezug.FIRMA}
    )
    var, _ = Kostenart.objects.get_or_create(
        name="Wareneinsatz", defaults={"stufe": stufe_var, "begruendung": "x"}
    )
    fx, _ = Kostenart.objects.get_or_create(
        name="Miete", defaults={"stufe": stufe_fix, "begruendung": "x"}
    )
    for nr, (ka, betrag) in enumerate(
        [(None, erloes), (var, variabel), (fx, fix)], start=1
    ):
        Datenzeile.objects.create(
            import_lauf=lauf,
            zeile_nr=nr,
            belegzeit=datetime(jahr, monat, 5, tzinfo=UTC),
            kanal=kanal,
            kostenart=ka,
            betrag=D(betrag),
            basis="netto",
        )
    return p


class KennzahlenTest(TestCase):
    def setUp(self):
        self.p = periode_mit(2026, 3, "200.00", "80.00", "50.00")

    def test_hoechstens_acht_kennzahlen_nach_der_excel(self):
        self.assertLessEqual(len(KENNZAHLEN), 8)
        self.assertEqual(sum(k.hervorgehoben for k in KENNZAHLEN), 1)
        # Excel „Überblick“: DB, Belege, DB je Beleg, Artikelzeilen, DB je Artikelzeile
        schluessel = [k.schluessel for k in KENNZAHLEN]
        for erwartet in (
            "db",
            "belege",
            "db_je_beleg",
            "artikelzeilen",
            "db_je_artikelzeile",
        ):
            self.assertIn(erwartet, schluessel)
        self.assertEqual(len(schluessel), len(set(schluessel)))

    def test_werte_gleich_rechenkern(self):
        werte = {
            a.kennzahl.schluessel: a.aktuell for a in kennzahlen_der_periode(self.p)
        }
        db = formeln.db(D("200"), D("80"))
        quote = formeln.db_quote(db, D("200"))
        be = formeln.breakeven_umsatz(D("50"), quote)
        self.assertEqual(werte["umsatz"], D("200"))
        self.assertEqual(werte["db"], db)
        self.assertEqual(werte["db_quote"], quote)
        self.assertEqual(
            werte["betriebsergebnis"], formeln.betriebsergebnis(db, D("50"))
        )
        # Excel-Überblick: Belege / Artikelzeilen kommen aus periode_mit nicht vor (keine Belegnummer)
        self.assertEqual(werte["belege"], D(0))
        self.assertIs(werte["db_je_beleg"], NV)
        self.assertIs(werte["db_je_artikelzeile"], NV)
        zusatz = {
            k.schluessel: k.berechne(summen(self.p))
            for k in kennzahlen.ZUSATZ_KENNZAHLEN
        }
        self.assertEqual(zusatz["break_even"], be)
        self.assertEqual(
            zusatz["sicherheitsspanne"], formeln.sicherheitsspanne(D("200"), be)
        )

    def test_vormonat_und_vorjahr(self):
        periode_mit(2026, 2, "100.00", "40.00", "50.00")
        periode_mit(2025, 3, "400.00", "100.00", "50.00")
        a = {x.kennzahl.schluessel: x for x in kennzahlen_der_periode(self.p)}
        self.assertEqual(a["umsatz"].vormonat, D("100"))
        self.assertEqual(a["umsatz"].vorjahr, D("400"))
        self.assertEqual(a["umsatz"].gegen_vormonat.absolut, D("100"))
        self.assertEqual(a["umsatz"].gegen_vormonat.relativ, D("1"))
        self.assertEqual(a["umsatz"].gegen_vorjahr.absolut, D("-200"))

    def test_jahreswechsel_findet_dezember(self):
        jan = periode_mit(2026, 1, "10.00", "1.00", "1.00")
        periode_mit(2025, 12, "20.00", "1.00", "1.00")
        a = {x.kennzahl.schluessel: x for x in kennzahlen_der_periode(jan)}
        self.assertEqual(a["umsatz"].vormonat, D("20"))

    def test_bezug_null_nur_absolut_und_nv_durchgereicht(self):
        abw = vergleich(D("5"), D("0"))
        self.assertEqual(abw.absolut, D("5"))
        self.assertIs(abw.relativ, NV)
        self.assertIs(vergleich(NV, D("1")).absolut, NV)
        self.assertIs(vergleich(D("1"), NV).absolut, NV)

    def test_ohne_erloese_nv_statt_fehler(self):
        p = periode_mit(2026, 4, "0.00", "0.00", "50.00")
        a = {x.kennzahl.schluessel: x for x in kennzahlen_der_periode(p)}
        self.assertIs(a["db_quote"].aktuell, NV)
        self.assertIs(a["db_je_beleg"].aktuell, NV)

    def test_liste_ist_konfigurierbar(self):
        nur = (Kennzahl("umsatz", "Nur Umsatz", "geld", lambda s: s.erloese),)
        with mock.patch.object(kennzahlen, "KENNZAHLEN", nur):
            self.assertEqual(
                [a.kennzahl.schluessel for a in kennzahlen_der_periode(self.p)],
                ["umsatz"],
            )
        self.assertEqual(Summen(D(1), D(2), D(3)).fixkosten, D(3))


class StartseiteTest(TestCase):
    def setUp(self):
        self.p = periode_mit(2026, 3, "200.00", "80.00", "50.00")
        periode_mit(2026, 2, "100.00", "40.00", "50.00")
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))

    def test_angezeigte_werte_gleich_rechenkern(self):
        r = self.client.get("/?periode=2026-03")
        html = r.content.decode()
        anzeige = {a.kennzahl.schluessel: a for a in r.context["kennzahlen"]}
        self.assertEqual(anzeige["db"].aktuell, D("120"))
        self.assertIn("200,00 €", html)  # Umsatz
        self.assertIn("120,00 €", html)  # DB
        self.assertIn("60,00 %", html)  # DB-Quote
        self.assertIn("70,00 €", html)  # Betriebsergebnis
        self.assertIn("100,00 €", html)  # Vormonat Umsatz
        self.assertIn("+100,00 € (+100,00 %)", html)  # Abweichung zum Vormonat
        self.assertIn("–", html)  # kein Vorjahr: Strich statt Fehlerwert
        self.assertEqual(html.count('data-kennzahl="'), len(KENNZAHLEN))

    def test_standardperiode_ist_die_juengste(self):
        self.assertEqual(self.client.get("/").context["periode"], self.p)

    def test_ohne_anmeldung_login(self):
        self.client.logout()
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_unbekannte_periode_leere_seite(self):
        self.assertEqual(self.client.get("/?periode=1999-01").status_code, 200)
