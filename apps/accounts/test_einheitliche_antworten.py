import re

from django.contrib.auth import get_user_model
from django.test import TestCase

from .test_bruteforce import FALSCH, LIMIT, RICHTIG, versuch


def meldung(response):
    html = response.content.decode()
    m = re.search(r'<ul class="errorlist nonfield">(.*?)</ul>', html, re.DOTALL)
    assert m, html
    return re.sub(r"\s+", " ", m.group(1)).strip()


class EinheitlicheAntwortenTest(TestCase):
    def setUp(self):
        get_user_model().objects.create_user("fuchs.k7", password=RICHTIG)

    def test_unbekannt_falsch_und_gesperrt_gleich(self):
        unbekannt = versuch(self.client, "gibt.es.nicht", FALSCH, ip="198.51.100.1")
        falsch = versuch(self.client, "fuchs.k7", FALSCH, ip="198.51.100.2")
        for _ in range(LIMIT):
            versuch(self.client, "fuchs.k7", FALSCH, ip="198.51.100.3")
        gesperrt = versuch(
            self.client, "fuchs.k7", RICHTIG, ip="198.51.100.3"
        )  # sogar richtiges PW
        self.assertEqual(
            {unbekannt.status_code, falsch.status_code, gesperrt.status_code}, {200}
        )
        self.assertEqual(meldung(unbekannt), meldung(falsch))
        self.assertEqual(meldung(falsch), meldung(gesperrt))
        self.assertNotIn("gesperrt", gesperrt.content.decode().lower())
        self.assertNotIn("locked", gesperrt.content.decode().lower())
