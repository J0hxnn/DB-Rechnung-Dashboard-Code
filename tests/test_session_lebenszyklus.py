import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, override_settings

from config import middleware

COOKIE = settings.SESSION_COOKIE_NAME
MW = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "config.middleware.SessionLifetimeMiddleware",
]
EINSTELLUNGEN = {"ROOT_URLCONF": "tests.urls_session", "MIDDLEWARE": MW}


@pytest.fixture
def nutzer(db: None) -> None:
    get_user_model().objects.create_user("anna", password="pw-Test-12345")


def _anmelden(c: Client) -> None:
    assert c.post("/anmelden/", {"u": "anna", "p": "pw-Test-12345"}).status_code == 200


@override_settings(**EINSTELLUNGEN)
def test_session_id_wechselt_beim_login(nutzer: None) -> None:
    c = Client()
    sitzung = c.session
    sitzung["x"] = 1  # Session vor dem Login (z. B. Login-Seite besucht)
    sitzung.save()
    vorher = str(sitzung.session_key)
    c.cookies[COOKIE] = vorher
    _anmelden(c)
    assert c.cookies[COOKIE].value != vorher


@override_settings(**EINSTELLUNGEN)
def test_altes_cookie_nach_logout_ungueltig(nutzer: None) -> None:
    c = Client()
    _anmelden(c)
    altes = c.cookies[COOKIE].value
    assert c.get("/daten/").content == b"daten"
    c.get("/abmelden/")
    fremd = Client()
    fremd.cookies[COOKIE] = altes
    assert fremd.get("/daten/").status_code == 302


@override_settings(**EINSTELLUNGEN)
def test_inaktivitaet_30_minuten(nutzer: None, monkeypatch: pytest.MonkeyPatch) -> None:
    c = Client()
    jetzt = 1_000_000.0
    monkeypatch.setattr(middleware.time, "time", lambda: jetzt)
    _anmelden(c)
    assert (
        c.get("/daten/").content == b"daten"
    )  # erste Anfrage setzt den Anmeldezeitpunkt
    monkeypatch.setattr(middleware.time, "time", lambda: jetzt + 29 * 60)
    assert c.get("/daten/").content == b"daten"
    monkeypatch.setattr(middleware.time, "time", lambda: jetzt + 29 * 60 + 31 * 60)
    assert c.get("/daten/").status_code == 302


@override_settings(**EINSTELLUNGEN)
def test_hoechstdauer_10_stunden_trotz_aktivitaet(
    nutzer: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = Client()
    t = 2_000_000.0
    monkeypatch.setattr(middleware.time, "time", lambda: t)
    _anmelden(c)
    assert c.get("/daten/").content == b"daten"
    # alle 20 Minuten aktiv, also nie 30 Minuten still
    for minute in range(20, 10 * 60, 20):
        monkeypatch.setattr(middleware.time, "time", lambda m=minute: t + m * 60)
        assert c.get("/daten/").content == b"daten"
    monkeypatch.setattr(middleware.time, "time", lambda: t + 10 * 3600 + 60)
    assert c.get("/daten/").status_code == 302
