import http.server
import importlib.util
import shutil
import ssl
import subprocess
import sys
import threading
from pathlib import Path

import pytest

PFAD = Path(__file__).resolve().parent.parent / "scripts" / "golive_check.py"
spec = importlib.util.spec_from_file_location("golive_check", PFAD)
assert spec and spec.loader
gc = importlib.util.module_from_spec(spec)
sys.modules["golive_check"] = gc  # @dataclass braucht den Eintrag
spec.loader.exec_module(gc)

GUTE_HEADER = {
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Content-Security-Policy": "default-src 'self'; script-src 'self' 'nonce-abc'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Cache-Control": "no-store",
    "Server": "Caddy",
}
GUTES_SESSION_COOKIE = "__Host-sessionid=abc; Secure; HttpOnly; SameSite=Lax; Path=/"


def fehler(pruefungen):
    return [p.name for p in pruefungen if p.status == gc.FEHLER]


def test_gute_header_ohne_fehler():
    assert fehler(gc.bewerte_header(GUTE_HEADER)) == []


@pytest.mark.parametrize(
    "aenderung, erwartet",
    [
        (
            {"Strict-Transport-Security": "max-age=300"},
            "Strict-Transport-Security mindestens ein Jahr",
        ),
        (
            {
                "Content-Security-Policy": "script-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
            },
            "CSP: Skripte ohne 'unsafe-inline' und 'unsafe-eval'",
        ),
        (
            {
                "Content-Security-Policy": "script-src 'self'; base-uri 'none'; frame-ancestors 'none'"
            },
            "CSP: object-src 'none'",
        ),
        ({"X-Content-Type-Options": ""}, "X-Content-Type-Options: nosniff"),
        (
            {"Referrer-Policy": "no-referrer-when-downgrade"},
            "Referrer-Policy: strict-origin-when-cross-origin",
        ),
        ({"Cache-Control": "max-age=600"}, "Cache-Control: no-store"),
        ({"Server": "gunicorn/22.0.0"}, "Server-Header ohne Versionsangabe"),
    ],
)
def test_schlechte_header_werden_gefunden(aenderung, erwartet):
    assert erwartet in fehler(gc.bewerte_header({**GUTE_HEADER, **aenderung}))


def test_fehlende_header_sind_fehler():
    f = fehler(gc.bewerte_header({}))
    assert "Strict-Transport-Security mindestens ein Jahr" in f and "CSP vorhanden" in f


def test_csp_ueber_default_src_ohne_script_src():
    h = {
        **GUTE_HEADER,
        "Content-Security-Policy": "default-src 'self' 'unsafe-eval'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
    }
    assert "CSP: Skripte ohne 'unsafe-inline' und 'unsafe-eval'" in fehler(
        gc.bewerte_header(h)
    )


def test_gutes_cookie_ok_schlechte_gefunden():
    assert fehler(gc.bewerte_cookies([GUTES_SESSION_COOKIE], True)) == []
    schlecht = gc.bewerte_cookies(
        ["sessionid=abc; Path=/app; Domain=x.de; SameSite=None"], True
    )
    detail = next(p.detail for p in schlecht if p.status == gc.FEHLER)
    for teil in (
        "Secure fehlt",
        "HttpOnly fehlt",
        "SameSite",
        "Path=/",
        "Domain gesetzt",
        "__Host-",
    ):
        assert teil in detail


def test_session_cookie_fehlt():
    assert gc.bewerte_cookies([], True)[0].status == gc.FEHLER
    assert gc.bewerte_cookies([], False)[0].status == gc.UEBERSPRUNGEN


def test_nmap_parser():
    text = "Host: 203.0.113.5 ()\tPorts: 22/open/tcp//ssh///, 443/open/tcp//https///, 8080/open/tcp//http-proxy///, 53/open/udp//dns///\n"
    assert gc.parse_nmap_grep(text) == {22, 443, 8080}
    assert gc.parse_nmap_grep("# Nmap done") == set()


def test_url_muss_https_sein(capsys):
    assert gc.main(["http://example.invalid", "--ohne-ports"]) == 2


# --- Integration gegen einen lokalen TLS-Server mit eigener CA ------------------------------


@pytest.fixture(scope="module")
def zertifikat(tmp_path_factory):
    if shutil.which("openssl") is None:
        pytest.skip("openssl fehlt")
    d = tmp_path_factory.mktemp("zert")
    r = subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(d / "k.pem"),
            "-out",
            str(d / "c.pem"),
            "-days",
            "30",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=IP:127.0.0.1,DNS:localhost",
        ],
        capture_output=True,
        check=False,
    )
    if r.returncode != 0:
        pytest.skip("openssl kann kein SAN-Zertifikat erzeugen")
    return d / "c.pem", d / "k.pem"


def starte_server(zertifikat, header, cookies):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            for k, v in header.items():
                self.send_header(k, v)
            for c in cookies:
                self.send_header("Set-Cookie", c)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(zertifikat[0], zertifikat[1])
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_lokaler_server_gut(zertifikat):
    srv = starte_server(zertifikat, GUTE_HEADER, [GUTES_SESSION_COOKIE])
    try:
        port = srv.server_address[1]
        tls = gc.pruefe_tls("127.0.0.1", port, str(zertifikat[0]))
        web = gc.pruefe_web("127.0.0.1", port, str(zertifikat[0]), "/login/")
        assert fehler(tls) == [] and fehler(web) == []
        assert any(
            p.name == "Zertifikat gültig, Kette und Name stimmen" and p.status == gc.OK
            for p in tls
        )
    finally:
        srv.shutdown()


def test_lokaler_server_schlecht(zertifikat):
    srv = starte_server(
        zertifikat, {"Server": "gunicorn/22.0.0"}, ["sessionid=abc; Path=/"]
    )
    try:
        port = srv.server_address[1]
        web = gc.pruefe_web("127.0.0.1", port, str(zertifikat[0]), "/login/")
        assert len(fehler(web)) >= 6
    finally:
        srv.shutdown()


def test_unbekannte_ca_ist_zertifikatsfehler(zertifikat):
    srv = starte_server(zertifikat, GUTE_HEADER, [])
    try:
        tls = gc.pruefe_tls(
            "127.0.0.1", srv.server_address[1], None
        )  # ohne die eigene CA
        assert "Zertifikat gültig, Kette und Name stimmen" in fehler(tls)
    finally:
        srv.shutdown()


def test_ablaufendes_zertifikat_ist_fehler(tmp_path):
    if shutil.which("openssl") is None:
        pytest.skip("openssl fehlt")
    r = subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(tmp_path / "k.pem"),
            "-out",
            str(tmp_path / "c.pem"),
            "-days",
            "3",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
        ],
        capture_output=True,
        check=False,
    )
    if r.returncode != 0:
        pytest.skip("openssl kann kein SAN-Zertifikat erzeugen")
    srv = starte_server((tmp_path / "c.pem", tmp_path / "k.pem"), GUTE_HEADER, [])
    try:
        tls = gc.pruefe_tls("127.0.0.1", srv.server_address[1], str(tmp_path / "c.pem"))
        assert fehler(tls) == ["Zertifikat läuft nicht in 14 Tagen ab"]
    finally:
        srv.shutdown()


def test_kommandozeile_ende_to_ende_ohne_portscan(zertifikat, tmp_path, capsys):
    srv = starte_server(zertifikat, GUTE_HEADER, [GUTES_SESSION_COOKIE])
    try:
        ziel = f"https://127.0.0.1:{srv.server_address[1]}"
        bericht = tmp_path / "b.md"
        code = gc.main(
            [
                ziel,
                "--cafile",
                str(zertifikat[0]),
                "--ohne-ports",
                "--bericht",
                str(bericht),
            ]
        )
        assert code == 0
        assert "Fehler: 0" in bericht.read_text(encoding="utf-8")
    finally:
        srv.shutdown()


def test_bericht_enthaelt_zusammenfassung():
    text = gc.bericht(
        "https://x.invalid",
        [gc.Pruefung("TLS", "a", gc.OK), gc.Pruefung("Header", "b", gc.FEHLER, "x|y")],
    )
    assert "Fehler: 1" in text and "x/y" in text
