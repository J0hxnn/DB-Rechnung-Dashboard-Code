from django.http import HttpRequest
from django.test import Client, RequestFactory, override_settings

from config.middleware import ClientIpMiddleware

PROD = {"DEBUG": False, "ALLOWED_HOSTS": ["testserver"], "SECURE_SSL_REDIRECT": False}


@override_settings(**PROD)
def test_git_und_env_liefern_404() -> None:
    c = Client()
    for pfad in ("/.git/config", "/.env", "/.git/", "/.env.example"):
        r = c.get(pfad)
        assert r.status_code == 404, pfad
        assert "Seite nicht gefunden" in r.content.decode()


@override_settings(ROOT_URLCONF="tests.urls_fehler", **PROD)
def test_provozierter_fehler_ohne_stacktrace() -> None:
    c = Client(raise_request_exception=False)
    r = c.get("/boom/")
    assert r.status_code == 500
    text = r.content.decode()
    for verboten in (
        "Traceback",
        "SELECT",
        "RuntimeError",
        "/Users/",
        "/site-packages/",
        ".py",
    ):
        assert verboten not in text
    assert "Fehler 500" in text


def _req(remote: str, xff: str) -> HttpRequest:
    return RequestFactory().get("/", REMOTE_ADDR=remote, HTTP_X_FORWARDED_FOR=xff)


@override_settings(TRUSTED_PROXIES=("172.18.0.2",))
def test_client_ip_vom_vertrauten_proxy() -> None:
    seen: dict[str, str] = {}

    def view(request):
        seen["ip"] = request.META["REMOTE_ADDR"]

    # Client schickt gefälschten Eintrag mit, Caddy hängt die echte Adresse hinten an.
    ClientIpMiddleware(view)(_req("172.18.0.2", "6.6.6.6, 203.0.113.9"))
    assert seen["ip"] == "203.0.113.9"


@override_settings(TRUSTED_PROXIES=("172.18.0.2",))
def test_header_von_fremder_quelle_wird_ignoriert() -> None:
    seen: dict[str, str] = {}

    def view(request):
        seen["ip"] = request.META["REMOTE_ADDR"]

    ClientIpMiddleware(view)(_req("198.51.100.4", "6.6.6.6"))
    assert seen["ip"] == "198.51.100.4"
