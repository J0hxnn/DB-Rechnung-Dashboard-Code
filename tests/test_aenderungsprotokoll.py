from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.imports.middleware import AktuellerNutzerMiddleware
from apps.imports.models import Aenderung, Artikel, Kanal, Kostenart, Stufe
from apps.imports.protokoll import PROTOKOLLIERTE_MODELLE, aktueller_nutzer


def stufe(name="DB I", nummer=1):
    return Stufe.objects.get_or_create(
        name=name, defaults={"reihenfolge": nummer, "bezugsobjekt": "artikel"}
    )[0]


def zeilen(**filter):
    return list(Aenderung.objects.filter(**filter).order_by("id"))


class ProtokollTest(TestCase):
    def test_anlegen_wird_je_feld_protokolliert(self):
        Kostenart.objects.create(name="Verpackung", stufe=stufe())
        z = {a.feld: a for a in zeilen(modell="imports.kostenart")}
        self.assertEqual(z["name"].neu, "Verpackung")
        self.assertEqual(z["name"].alt, "")
        self.assertEqual(z["stufe"].neu, "DB I")
        self.assertTrue(all(a.aktion == Aenderung.Aktion.ANGELEGT for a in z.values()))
        self.assertNotIn("id", z)

    def test_aenderung_speichert_alt_und_neu(self):
        k = Kostenart.objects.create(name="Verpackung")
        Aenderung.objects.all().delete()
        k.stufe = stufe()
        k.save()
        (a,) = zeilen(modell="imports.kostenart")
        self.assertEqual((a.feld, a.alt, a.neu), ("stufe", "", "DB I"))
        self.assertEqual(a.aktion, Aenderung.Aktion.GEAENDERT)
        self.assertEqual(a.objekt_id, str(k.pk))
        self.assertEqual(a.objekt_text, "Verpackung")

    def test_zeitpunkt_ist_gesetzt_und_zeitzonenbewusst(self):
        k = Kanal.objects.create(name="A")
        a = zeilen(modell="imports.kanal")[0]
        self.assertTrue(timezone.is_aware(a.zeitpunkt))
        self.assertLess((timezone.now() - a.zeitpunkt).total_seconds(), 60)
        self.assertEqual(k.name, "A")

    def test_nur_geaenderte_felder_werden_protokolliert(self):
        k = Kostenart.objects.create(name="Verpackung", stufe=stufe())
        Aenderung.objects.all().delete()
        k.begruendung = "Fällt mit dem Artikel weg."
        k.save()
        self.assertEqual(
            [a.feld for a in zeilen(modell="imports.kostenart")], ["begruendung"]
        )

    def test_speichern_ohne_aenderung_schreibt_nichts(self):
        k = Kostenart.objects.create(name="Verpackung")
        Aenderung.objects.all().delete()
        k.save()
        self.assertEqual(Aenderung.objects.count(), 0)

    def test_decimal_alt_und_neu_exakt(self):
        a = Artikel.objects.create(
            artikelnummer="A-1", bezeichnung="Seife", einstandspreis=Decimal("1.2345")
        )
        Aenderung.objects.all().delete()
        a.einstandspreis = Decimal("1.5000")
        a.save()
        (z,) = zeilen(modell="imports.artikel")
        self.assertEqual((z.feld, z.alt, z.neu), ("einstandspreis", "1.2345", "1.5000"))

    def test_loeschen_speichert_alte_werte(self):
        k = Kostenart.objects.create(name="Porto", stufe=stufe("DB II", 2))
        Aenderung.objects.all().delete()
        k.delete()
        z = {a.feld: a for a in zeilen(modell="imports.kostenart")}
        self.assertEqual(z["stufe"].alt, "DB II")
        self.assertEqual(z["stufe"].neu, "")
        self.assertTrue(all(a.aktion == Aenderung.Aktion.GELOESCHT for a in z.values()))

    def test_protokoll_protokolliert_sich_nicht_selbst(self):
        Kanal.objects.create(name="A")
        self.assertEqual(
            Aenderung.objects.filter(modell="imports.aenderung").count(), 0
        )

    def test_alle_stammdatenmodelle_sind_registriert(self):
        self.assertTrue({Kanal, Artikel, Kostenart} <= set(PROTOKOLLIERTE_MODELLE))


class WerTest(TestCase):
    def test_ohne_anfrage_ist_der_nutzer_leer(self):
        Kanal.objects.create(name="A")
        a = zeilen(modell="imports.kanal")[0]
        self.assertIsNone(a.nutzer)
        self.assertEqual(a.nutzer_name, "")

    def test_middleware_setzt_und_entfernt_den_nutzer(self):
        user = get_user_model().objects.create_user("anna", password="x")
        gesehen = []

        def antwort(request):
            gesehen.append(aktueller_nutzer())
            Kanal.objects.create(name="B")
            return object()

        anfrage = RequestFactory().get("/")
        anfrage.user = user
        AktuellerNutzerMiddleware(antwort)(anfrage)
        self.assertEqual(gesehen, [user])
        self.assertIsNone(aktueller_nutzer())
        a = zeilen(modell="imports.kanal")[0]
        self.assertEqual(a.nutzer, user)
        self.assertEqual(a.nutzer_name, "anna")

    def test_anonymer_nutzer_wird_nicht_gespeichert(self):
        from django.contrib.auth.models import AnonymousUser

        def antwort(request):
            Kanal.objects.create(name="C")
            return object()

        anfrage = RequestFactory().get("/")
        anfrage.user = AnonymousUser()
        AktuellerNutzerMiddleware(antwort)(anfrage)
        self.assertIsNone(zeilen(modell="imports.kanal")[0].nutzer)

    def test_nutzer_wird_auch_bei_fehler_entfernt(self):
        user = get_user_model().objects.create_user("bernd", password="x")

        def antwort(request):
            raise RuntimeError("kaputt")

        anfrage = RequestFactory().get("/")
        anfrage.user = user
        with self.assertRaises(RuntimeError):
            AktuellerNutzerMiddleware(antwort)(anfrage)
        self.assertIsNone(aktueller_nutzer())

    def test_aenderung_ueber_die_oberflaeche_traegt_den_nutzer(self):
        admin = get_user_model().objects.create_superuser("chef", password="x")
        k = Kostenart.objects.create(name="Verpackung")
        Aenderung.objects.all().delete()
        self.client.force_login(admin)
        url = reverse("admin:imports_kostenart_change", args=[k.pk])
        r = self.client.post(
            url, {"name": "Verpackung", "stufe": stufe().pk, "begruendung": "x"}
        )
        self.assertEqual(r.status_code, 302)
        z = {a.feld: a for a in zeilen(modell="imports.kostenart")}
        self.assertEqual(z["stufe"].nutzer, admin)
        self.assertEqual(z["stufe"].nutzer_name, "chef")
        self.assertEqual((z["stufe"].alt, z["stufe"].neu), ("", "DB I"))

    def test_nutzername_bleibt_nach_loeschen_des_nutzers(self):
        user = get_user_model().objects.create_user("carla", password="x")

        def antwort(request):
            Kanal.objects.create(name="D")
            return object()

        anfrage = RequestFactory().get("/")
        anfrage.user = user
        AktuellerNutzerMiddleware(antwort)(anfrage)
        user.delete()
        a = zeilen(modell="imports.kanal")[0]
        self.assertIsNone(a.nutzer)
        self.assertEqual(a.nutzer_name, "carla")


class OberflaecheTest(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("chef", password="x")
        self.client.force_login(self.admin)
        Kostenart.objects.create(name="Verpackung", stufe=stufe())

    def test_protokoll_ist_einsehbar(self):
        r = self.client.get(reverse("admin:imports_aenderung_changelist"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Verpackung")

    def test_protokoll_ist_nicht_aenderbar(self):
        self.assertEqual(
            self.client.get(reverse("admin:imports_aenderung_add")).status_code, 403
        )
        a = Aenderung.objects.first()
        assert a is not None
        self.assertEqual(
            self.client.post(
                reverse("admin:imports_aenderung_delete", args=[a.pk]), {"post": "yes"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("admin:imports_aenderung_change", args=[a.pk]), {"neu": "x"}
            ).status_code,
            403,
        )
