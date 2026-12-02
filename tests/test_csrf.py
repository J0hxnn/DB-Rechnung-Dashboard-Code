import pytest
from django.conf import settings
from django.middleware.csrf import _get_new_csrf_string
from django.test import Client, override_settings

from tests import urls_csrf

PROD = {
    "ROOT_URLCONF": "tests.urls_csrf",
    "ALLOWED_HOSTS": ["testserver"],
    "CSRF_TRUSTED_ORIGINS": ["https://testserver"],
    "MIDDLEWARE": ["django.middleware.csrf.CsrfViewMiddleware"],
}
PFADE = ("/login/", "/upload/", "/logout/")


@pytest.fixture(autouse=True)
def _zurueck() -> None:
    urls_csrf.zaehler["n"] = 0


@override_settings(**PROD)
@pytest.mark.parametrize("pfad", PFADE)
def test_post_ohne_token_403(pfad: str) -> None:
    c = Client(enforce_csrf_checks=True)
    assert c.post(pfad, {"a": "1"}, secure=True).status_code == 403
    assert urls_csrf.zaehler["n"] == 0


@override_settings(**PROD)
@pytest.mark.parametrize("pfad", PFADE)
def test_post_mit_token_gleicher_origin_ok(pfad: str) -> None:
    c = Client(enforce_csrf_checks=True)
    token = _get_new_csrf_string()
    c.cookies[settings.CSRF_COOKIE_NAME] = token
    r = c.post(
        pfad,
        {"csrfmiddlewaretoken": token},
        secure=True,
        HTTP_ORIGIN="https://testserver",
    )
    assert r.status_code == 200


@override_settings(**PROD)
@pytest.mark.parametrize("pfad", PFADE)
def test_fremder_origin_403_trotz_token(pfad: str) -> None:
    c = Client(enforce_csrf_checks=True)
    token = _get_new_csrf_string()
    c.cookies[settings.CSRF_COOKIE_NAME] = token
    r = c.post(
        pfad,
        {"csrfmiddlewaretoken": token},
        secure=True,
        HTTP_ORIGIN="https://boese.example",
    )
    assert r.status_code == 403
    assert urls_csrf.zaehler["n"] == 0


@override_settings(**PROD)
@pytest.mark.parametrize("pfad", PFADE)
def test_get_aendert_nichts(pfad: str) -> None:
    r = Client().get(pfad, secure=True)
    assert r.status_code == 405
    assert urls_csrf.zaehler["n"] == 0
