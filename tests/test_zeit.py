from datetime import UTC, datetime, timedelta
from unittest import TestCase
from zoneinfo import ZoneInfo

from django.conf import settings
from django.test import SimpleTestCase
from django.utils import timezone

from calc.zeit import ZEITZONE, lokalisiere, periode_von

BERLIN = ZoneInfo("Europe/Berlin")


class EinstellungenTest(SimpleTestCase):
    def test_zeitzone_und_use_tz(self):
        self.assertEqual(settings.TIME_ZONE, "Europe/Berlin")
        self.assertIs(settings.USE_TZ, True)

    def test_calc_und_django_nutzen_dieselbe_zeitzone(self):
        self.assertEqual(str(ZEITZONE), settings.TIME_ZONE)
        self.assertEqual(str(timezone.get_current_timezone()), settings.TIME_ZONE)


class PeriodeTest(TestCase):
    def test_bestellung_am_31_um_2330_landet_im_richtigen_monat(self):
        # Ohne Zeitzone: Ortszeit Berlin, also Januar.
        self.assertEqual(periode_von(datetime(2026, 1, 31, 23, 30)), (2026, 1))
        # Mit Zeitzone Berlin: ebenfalls Januar.
        self.assertEqual(
            periode_von(datetime(2026, 1, 31, 23, 30, tzinfo=BERLIN)), (2026, 1)
        )

    def test_utc_zeitstempel_wird_nach_berlin_umgerechnet(self):
        # 31.01. 23:30 UTC ist in Berlin schon der 01.02. 00:30.
        self.assertEqual(
            periode_von(datetime(2026, 1, 31, 23, 30, tzinfo=UTC)), (2026, 2)
        )
        # Sommerzeit (UTC+2): 30.06. 22:30 UTC ist 01.07. 00:30.
        self.assertEqual(
            periode_von(datetime(2026, 6, 30, 22, 30, tzinfo=UTC)), (2026, 7)
        )

    def test_jahreswechsel(self):
        self.assertEqual(periode_von(datetime(2026, 12, 31, 23, 59, 59)), (2026, 12))
        self.assertEqual(
            periode_von(datetime(2026, 12, 31, 23, 0, tzinfo=UTC)), (2027, 1)
        )

    def test_monatsgrenze_mitternacht(self):
        self.assertEqual(periode_von(datetime(2026, 3, 1, 0, 0)), (2026, 3))
        self.assertEqual(periode_von(datetime(2026, 2, 28, 23, 59, 59)), (2026, 2))


class LokalisiereTest(TestCase):
    def test_ohne_zeitzone_wird_als_berlin_gelesen(self):
        d = lokalisiere(datetime(2026, 1, 31, 23, 30))
        self.assertEqual(d.utcoffset(), timedelta(hours=1))
        self.assertEqual(d.astimezone(UTC), datetime(2026, 1, 31, 22, 30, tzinfo=UTC))

    def test_sommerzeit_offset(self):
        d = lokalisiere(datetime(2026, 7, 1, 12, 0))
        self.assertEqual(d.utcoffset(), timedelta(hours=2))

    def test_mit_zeitzone_bleibt_der_zeitpunkt_gleich(self):
        d = datetime(2026, 1, 31, 23, 30, tzinfo=UTC)
        self.assertEqual(lokalisiere(d), d)
        self.assertEqual(lokalisiere(d).tzinfo, ZEITZONE)

    def test_doppelte_stunde_im_herbst_nimmt_erste_sommerzeit(self):
        # 25.10.2026 02:30 kommt zweimal vor; Regel: erstes Vorkommen (Sommerzeit).
        d = lokalisiere(datetime(2026, 10, 25, 2, 30))
        self.assertEqual(d.utcoffset(), timedelta(hours=2))

    def test_nicht_existierende_stunde_im_fruehjahr_wird_abgelehnt(self):
        # 29.03.2026 02:30 gibt es in Berlin nicht.
        with self.assertRaises(ValueError):
            lokalisiere(datetime(2026, 3, 29, 2, 30))

    def test_django_make_aware_folgt_derselben_regel(self):
        naiv = datetime(2026, 1, 31, 23, 30)
        self.assertEqual(timezone.make_aware(naiv), lokalisiere(naiv))
