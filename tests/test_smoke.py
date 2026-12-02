import os
from decimal import Decimal

from django.conf import settings


def test_settings_geladen() -> None:
    assert settings.ROOT_URLCONF == "config.urls"


def test_geld_ist_decimal() -> None:
    assert Decimal("0.1") + Decimal("0.2") == Decimal("0.3")


def test_datenbank_passt_zur_umgebung(db: None) -> None:
    from django.db import connection

    erwartet = "postgresql" if os.environ.get("DATABASE_URL") else "sqlite"
    assert connection.vendor == erwartet
