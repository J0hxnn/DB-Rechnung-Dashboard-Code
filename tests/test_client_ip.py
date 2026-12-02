import pytest
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpRequest, HttpResponse
from django.test import RequestFactory, override_settings

from config.middleware import ClientIpMiddleware


def ermittle(remote: str, xff: str | None) -> str:
    request = RequestFactory().get("/", REMOTE_ADDR=remote)
    if xff is not None:
        request.META["HTTP_X_FORWARDED_FOR"] = xff
    seen: dict[str, str] = {}

    def view(r: HttpRequest) -> HttpResponse:
        seen["ip"] = r.META["REMOTE_ADDR"]
        return HttpResponse()

    ClientIpMiddleware(view)(request)
    return seen["ip"]


@override_settings(TRUSTED_PROXIES=("172.16.0.0/12",))
def test_cidr_netz_wird_erkannt() -> None:
    for proxy in ("172.16.0.1", "172.18.0.5", "172.31.255.254"):
        assert ermittle(proxy, "203.0.113.9") == "203.0.113.9", proxy
    # knapp außerhalb des Netzes: Header wird nicht gelesen
    assert ermittle("172.32.0.1", "203.0.113.9") == "172.32.0.1"
    assert ermittle("172.15.255.255", "203.0.113.9") == "172.15.255.255"


@override_settings(TRUSTED_PROXIES=("172.18.0.2", "10.0.0.0/8"))
def test_einzelne_adresse_und_netz_gemischt() -> None:
    assert ermittle("172.18.0.2", "203.0.113.9") == "203.0.113.9"
    assert ermittle("172.18.0.3", "203.0.113.9") == "172.18.0.3"
    assert ermittle("10.9.8.7", "203.0.113.9") == "203.0.113.9"


@override_settings(TRUSTED_PROXIES=("172.16.0.0/12",))
def test_gefaelschter_eintrag_vorn_zaehlt_nie() -> None:
    # Client schickt 198.51.100.66 mit; Caddy hängt die echte Adresse hinten an.
    assert ermittle("172.18.0.2", "198.51.100.66, 203.0.113.9") == "203.0.113.9"


@override_settings(TRUSTED_PROXIES=("172.16.0.0/12",))
def test_mehrere_proxys_hintereinander_werden_uebersprungen() -> None:
    # Client 203.0.113.9 -> äußerer Caddy 172.17.0.9 -> innerer Caddy 172.18.0.2 -> App
    assert (
        ermittle("172.18.0.2", "198.51.100.66, 203.0.113.9, 172.17.0.9")
        == "203.0.113.9"
    )


@override_settings(TRUSTED_PROXIES=("172.16.0.0/12",))
def test_ipv6_client_hinter_ipv4_proxy() -> None:
    assert ermittle("172.18.0.2", "2001:db8::5") == "2001:db8::5"


@override_settings(TRUSTED_PROXIES=("fd00::/8", "172.16.0.0/12"))
def test_ipv6_proxy_netz() -> None:
    assert ermittle("fd00::2", "203.0.113.9") == "203.0.113.9"
    assert ermittle("fe80::2", "203.0.113.9") == "fe80::2"  # nicht vertraut


@override_settings(TRUSTED_PROXIES=("172.16.0.0/12",))
def test_ungueltige_eintraege_im_header_werden_ignoriert() -> None:
    assert ermittle("172.18.0.2", "203.0.113.9, murks") == "203.0.113.9"
    assert ermittle("172.18.0.2", "murks") == "172.18.0.2"  # nichts verwertbar
    assert ermittle("172.18.0.2", "") == "172.18.0.2"
    assert ermittle("172.18.0.2", None) == "172.18.0.2"
    assert (
        ermittle("172.18.0.2", "172.17.0.1, 172.19.0.1") == "172.18.0.2"
    )  # nur Proxys


@override_settings(TRUSTED_PROXIES=("172.16.0.0/12",))
def test_ungueltige_verbindungsadresse() -> None:
    assert ermittle("kein-ip", "203.0.113.9") == "kein-ip"


@override_settings(TRUSTED_PROXIES=())
def test_ohne_konfiguration_bleibt_alles_wie_es_ist() -> None:
    assert ermittle("172.18.0.2", "203.0.113.9") == "172.18.0.2"


@override_settings(TRUSTED_PROXIES=("172.16.0.0/12", "nicht-gueltig"))
def test_ungueltige_konfiguration_bricht_den_start_ab() -> None:
    with pytest.raises(ImproperlyConfigured, match="nicht-gueltig"):
        ClientIpMiddleware(lambda r: HttpResponse())
