#!/usr/bin/env python3
"""Go-live-Sicherheitsprüfung (T-095) gegen die EIGENE Installation.

Prüft nur lesend und nur das angegebene Ziel:
  1. Portscan (nmap, IPv4 und IPv6): offen darf nur 22, 80, 443 sein.
  2. TLS: nur 1.2 und 1.3, Zertifikat gültig und zum Namen passend.
  3. Security-Header gegen die Erwartungen aus T-038.
  4. Cookie-Flags gegen die Erwartungen aus T-034.
  5. Port 80 leitet auf https weiter.

Aufruf:   scripts/golive_check.py https://controlling.example.de [--bericht bericht.md]
Optional: GOLIVE_BENUTZER und GOLIVE_PASSWORT (Umgebung) für den Session-Cookie-Test; die Werte
          werden nie ausgegeben. Ohne sie wird der Session-Cookie als "nicht geprüft" gemeldet.
Ende 0 = keine Fehler (Warnungen und Übersprungenes zählen nicht), 1 = mindestens ein Fehler.
Nur Standardbibliothek, außer nmap für den Portscan.
"""

from __future__ import annotations

import argparse
import http.client
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import urllib.parse
import warnings
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

OK, FEHLER, WARNUNG, UEBERSPRUNGEN = "ok", "fehler", "warnung", "übersprungen"
ERLAUBTE_PORTS = {22, 80, 443}
HSTS_MINDEST = 31_536_000  # ein Jahr


@dataclass
class Pruefung:
    bereich: str
    name: str
    status: str
    detail: str = ""


# --- Header (T-038) ----------------------------------------------------------------------


def _csp_direktiven(csp: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for teil in csp.split(";"):
        woerter = teil.split()
        if woerter:
            out.setdefault(woerter[0].lower(), woerter[1:])
    return out


def bewerte_header(header: dict[str, str]) -> list[Pruefung]:
    """`header` mit kleingeschriebenen Namen. Prüft gegen die Kriterien aus T-038."""
    h = {k.lower(): v for k, v in header.items()}
    res: list[Pruefung] = []

    def add(name: str, ok: bool, detail: str = "", warnung: bool = False) -> None:
        res.append(
            Pruefung(
                "Header", name, OK if ok else (WARNUNG if warnung else FEHLER), detail
            )
        )

    hsts = h.get("strict-transport-security", "")
    m = re.search(r"max-age=(\d+)", hsts, re.IGNORECASE)
    add(
        "Strict-Transport-Security mindestens ein Jahr",
        bool(m and int(m.group(1)) >= HSTS_MINDEST),
        hsts or "fehlt",
    )

    csp = h.get("content-security-policy", "")
    d = _csp_direktiven(csp)
    skripte = d.get("script-src", d.get("default-src"))
    add("CSP vorhanden", bool(csp), csp or "fehlt")
    if csp:
        add(
            "CSP: Skripte ohne 'unsafe-inline' und 'unsafe-eval'",
            skripte is not None
            and not {"'unsafe-inline'", "'unsafe-eval'"} & set(skripte),
            " ".join(skripte)
            if skripte is not None
            else "weder script-src noch default-src",
        )
        for direktive in ("object-src", "base-uri", "frame-ancestors"):
            add(
                f"CSP: {direktive} 'none'",
                d.get(direktive) == ["'none'"],
                " ".join(d.get(direktive, [])) or "fehlt",
            )

    add(
        "X-Content-Type-Options: nosniff",
        h.get("x-content-type-options", "").lower() == "nosniff",
        h.get("x-content-type-options", "fehlt"),
    )
    add(
        "Referrer-Policy: strict-origin-when-cross-origin",
        h.get("referrer-policy", "").lower() == "strict-origin-when-cross-origin",
        h.get("referrer-policy", "fehlt"),
    )
    add(
        "Cache-Control: no-store",
        "no-store" in h.get("cache-control", "").lower(),
        h.get("cache-control", "fehlt"),
    )
    server = h.get("server", "")
    add(
        "Server-Header ohne Versionsangabe",
        not re.search(r"\d+\.\d+|/\d", server),
        server or "nicht gesendet",
    )
    add(
        "kein X-Powered-By",
        "x-powered-by" not in h,
        h.get("x-powered-by", ""),
        warnung=True,
    )
    return res


# --- Cookies (T-034) ---------------------------------------------------------------------


def bewerte_cookies(
    set_cookie_zeilen: list[str], session_erwartet: bool
) -> list[Pruefung]:
    res: list[Pruefung] = []
    session_gesehen = False
    for zeile in set_cookie_zeilen:
        name = zeile.split("=", 1)[0].strip()
        attr = {
            t.split("=", 1)[0].strip().lower(): (
                t.split("=", 1)[1].strip() if "=" in t else ""
            )
            for t in zeile.split(";")[1:]
        }
        ist_session = "session" in name.lower()
        session_gesehen = session_gesehen or ist_session
        bereich = f"Cookie {name}"
        fehler = []
        if "secure" not in attr:
            fehler.append("Secure fehlt")
        if "httponly" not in attr and ist_session:
            fehler.append("HttpOnly fehlt")
        if attr.get("samesite", "").lower() not in ("lax", "strict"):
            fehler.append("SameSite Lax/Strict fehlt")
        if attr.get("path") != "/":
            fehler.append("Path=/ fehlt")
        if "domain" in attr:
            fehler.append("Domain gesetzt")
        if ist_session and not name.startswith("__Host-"):
            fehler.append("Präfix __Host- fehlt")
        res.append(
            Pruefung(
                bereich,
                "Attribute nach T-034",
                FEHLER if fehler else OK,
                ", ".join(fehler),
            )
        )
    if not session_gesehen:
        res.append(
            Pruefung(
                "Cookie",
                "Session-Cookie",
                FEHLER if session_erwartet else UEBERSPRUNGEN,
                "nach Login nicht gesetzt"
                if session_erwartet
                else "nicht geprüft (kein Login mit GOLIVE_BENUTZER/GOLIVE_PASSWORT)",
            )
        )
    return res


# --- Portscan ----------------------------------------------------------------------------


def parse_nmap_grep(text: str) -> set[int]:
    """Offene TCP-Ports aus `nmap -oG -`."""
    offen: set[int] = set()
    for zeile in text.splitlines():
        if "Ports:" not in zeile:
            continue
        for eintrag in zeile.split("Ports:", 1)[1].split(","):
            teile = eintrag.strip().split("/")
            if len(teile) >= 3 and teile[1] == "open" and teile[2] == "tcp":
                offen.add(int(teile[0]))
    return offen


def pruefe_ports(host: str) -> list[Pruefung]:
    if shutil.which("nmap") is None:
        return [
            Pruefung(
                "Ports",
                "nmap",
                FEHLER,
                "nmap nicht installiert, Portscan nicht ausgeführt",
            )
        ]
    res: list[Pruefung] = []
    for familie, flag in (("IPv4", "-4"), ("IPv6", "-6")):
        try:
            socket.getaddrinfo(
                host, None, socket.AF_INET if flag == "-4" else socket.AF_INET6
            )
        except socket.gaierror:
            res.append(
                Pruefung(
                    "Ports",
                    familie,
                    UEBERSPRUNGEN,
                    "keine Adresse dieser Familie (A/AAAA fehlt)",
                )
            )
            continue
        proc = subprocess.run(
            ["nmap", flag, "-Pn", "-p-", "--open", "-T4", "-oG", "-", host],
            capture_output=True,
            text=True,
            timeout=1800,
            check=False,
        )
        if proc.returncode != 0:
            res.append(
                Pruefung(
                    "Ports",
                    familie,
                    UEBERSPRUNGEN,
                    f"nmap-Fehler: {proc.stderr.strip()[:200]}",
                )
            )
            continue
        zu_viel = sorted(parse_nmap_grep(proc.stdout) - ERLAUBTE_PORTS)
        res.append(
            Pruefung(
                "Ports",
                f"{familie}: nur 22/80/443 offen",
                FEHLER if zu_viel else OK,
                f"zusätzlich offen: {zu_viel}" if zu_viel else "",
            )
        )
    return res


# --- TLS ---------------------------------------------------------------------------------


def _handshake(
    host: str, port: int, version: ssl.TLSVersion, cafile: str | None, pruefen: bool
) -> tuple[bool, str, Mapping[str, Any]]:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter(
                "ignore", DeprecationWarning
            )  # TLS 1.0/1.1 sind absichtlich Testfälle
            ctx.minimum_version = version
            ctx.maximum_version = version
    except ValueError as fehler:  # lokale OpenSSL kann diese Version nicht anbieten
        return False, f"lokal nicht anbietbar: {fehler}", {}
    ctx.set_ciphers("ALL:@SECLEVEL=0")
    if pruefen:
        ctx.load_default_certs()
        if cafile:
            ctx.load_verify_locations(cafile)
    else:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    try:
        with (
            socket.create_connection((host, port), timeout=10) as roh,
            ctx.wrap_socket(roh, server_hostname=host) as s,
        ):
            return True, s.version() or "", s.getpeercert() or {}
    except ssl.SSLCertVerificationError as fehler:
        return False, f"Zertifikat: {fehler.verify_message}", {}
    except (ssl.SSLError, OSError) as fehler:
        return False, str(fehler), {}


def pruefe_tls(host: str, port: int = 443, cafile: str | None = None) -> list[Pruefung]:
    res: list[Pruefung] = []
    for name, v in (("1.3", ssl.TLSVersion.TLSv1_3), ("1.2", ssl.TLSVersion.TLSv1_2)):
        ok, detail, _ = _handshake(host, port, v, cafile, pruefen=False)
        res.append(
            Pruefung(
                "TLS",
                f"TLS {name} angeboten",
                OK if ok else (FEHLER if name == "1.2" else WARNUNG),
                "" if ok else detail,
            )
        )
    for name, v in (("1.1", ssl.TLSVersion.TLSv1_1), ("1.0", ssl.TLSVersion.TLSv1)):
        ok, detail, _ = _handshake(host, port, v, cafile, pruefen=False)
        if not ok and detail.startswith("lokal nicht anbietbar"):
            res.append(Pruefung("TLS", f"TLS {name} abgelehnt", UEBERSPRUNGEN, detail))
        else:
            res.append(
                Pruefung(
                    "TLS",
                    f"TLS {name} abgelehnt",
                    FEHLER if ok else OK,
                    "Server akzeptiert die veraltete Version" if ok else "",
                )
            )
    ok, detail, cert = _handshake(
        host, port, ssl.TLSVersion.TLSv1_2, cafile, pruefen=True
    )
    res.append(
        Pruefung(
            "TLS",
            "Zertifikat gültig, Kette und Name stimmen",
            OK if ok else FEHLER,
            "" if ok else detail,
        )
    )
    if ok and cert.get("notAfter"):
        ende = datetime.fromtimestamp(
            ssl.cert_time_to_seconds(str(cert["notAfter"])), UTC
        )
        tage = (ende - datetime.now(UTC)).days
        res.append(
            Pruefung(
                "TLS",
                "Zertifikat läuft nicht in 14 Tagen ab",
                OK if tage >= 14 else FEHLER,
                f"noch {tage} Tage",
            )
        )
    return res


# --- HTTP ---------------------------------------------------------------------------------


def _verbindung(
    host: str, port: int, https: bool, cafile: str | None
) -> http.client.HTTPConnection:
    if not https:
        return http.client.HTTPConnection(host, port, timeout=15)
    ctx = ssl.create_default_context(cafile=cafile)
    return http.client.HTTPSConnection(host, port, timeout=15, context=ctx)


def hole(
    host: str,
    port: int,
    pfad: str,
    cafile: str | None,
    methode: str = "GET",
    body: bytes | None = None,
    header: dict[str, str] | None = None,
    https: bool = True,
) -> tuple[int, dict[str, str], list[str], bytes]:
    """Eine Anfrage ohne Weiterleitung. Gibt Status, Header (klein), Set-Cookie-Zeilen und Inhalt zurück."""
    c = _verbindung(host, port, https, cafile)
    try:
        c.request(methode, pfad, body=body, headers=header or {})
        r = c.getresponse()
        inhalt = r.read()
        kopf = {k.lower(): v for k, v in r.getheaders()}
        return r.status, kopf, r.headers.get_all("Set-Cookie") or [], inhalt
    finally:
        c.close()


def pruefe_weiterleitung(host: str) -> list[Pruefung]:
    try:
        status, kopf, _, _ = hole(host, 80, "/login/", None, https=False)
    except OSError as fehler:
        return [
            Pruefung("HTTP", "Port 80 leitet auf https weiter", FEHLER, str(fehler))
        ]
    ziel = kopf.get("location", "")
    ok = status in (301, 302, 307, 308) and ziel.startswith("https://")
    return [
        Pruefung(
            "HTTP",
            "Port 80 leitet auf https weiter",
            OK if ok else FEHLER,
            f"{status} {ziel}",
        )
    ]


def _login(
    host: str, port: int, cafile: str | None, benutzer: str, passwort: str, pfad: str
) -> list[str]:
    _status, _, cookies, seite = hole(host, port, pfad, cafile)
    token = re.search(rb'name="csrfmiddlewaretoken" value="([^"]+)"', seite)
    csrf_cookie = next(
        (c.split(";")[0] for c in cookies if "csrftoken" in c.split("=")[0].lower()), ""
    )
    if not token or not csrf_cookie:
        return []
    daten = urllib.parse.urlencode(
        {
            "csrfmiddlewaretoken": token.group(1).decode(),
            "username": benutzer,
            "password": passwort,
        }
    ).encode()
    herkunft = f"https://{host}" + (f":{port}" if port != 443 else "")
    _, _, antwort_cookies, _ = hole(
        host,
        port,
        pfad,
        cafile,
        "POST",
        daten,
        {
            "Cookie": csrf_cookie,
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": herkunft,
            "Referer": herkunft + pfad,
        },
    )
    return antwort_cookies


def pruefe_web(host: str, port: int, cafile: str | None, pfad: str) -> list[Pruefung]:
    try:
        status, kopf, cookies, _ = hole(host, port, pfad, cafile)
    except (OSError, ssl.SSLError) as fehler:
        return [Pruefung("HTTP", f"GET {pfad}", FEHLER, str(fehler))]
    res = [
        Pruefung(
            "HTTP",
            f"GET {pfad} antwortet",
            OK if status < 500 else FEHLER,
            f"Status {status}",
        )
    ]
    res += bewerte_header(kopf)
    benutzer, passwort = (
        os.environ.get("GOLIVE_BENUTZER", ""),
        os.environ.get("GOLIVE_PASSWORT", ""),
    )
    if benutzer and passwort:
        cookies = cookies + _login(host, port, cafile, benutzer, passwort, pfad)
    res += bewerte_cookies(cookies, session_erwartet=bool(benutzer and passwort))
    return res


# --- Bericht ------------------------------------------------------------------------------


def bericht(ziel: str, pruefungen: list[Pruefung]) -> str:
    zeichen = {OK: "✅", FEHLER: "❌", WARNUNG: "⚠️", UEBERSPRUNGEN: "➖"}
    zeilen = [
        f"# Go-live-Check {ziel}",
        f"Stand: {datetime.now(UTC):%Y-%m-%d %H:%M} UTC",
        "",
        "| Bereich | Prüfung | Ergebnis | Detail |",
        "|---|---|---|---|",
    ]
    for p in pruefungen:
        zeilen.append(
            f"| {p.bereich} | {p.name} | {zeichen[p.status]} {p.status} | {p.detail.replace('|', '/')} |"
        )
    anzahl = {
        s: sum(p.status == s for p in pruefungen)
        for s in (OK, FEHLER, WARNUNG, UEBERSPRUNGEN)
    }
    zeilen += [
        "",
        f"Ok: {anzahl[OK]}, Fehler: {anzahl[FEHLER]}, Warnungen: {anzahl[WARNUNG]}, übersprungen: {anzahl[UEBERSPRUNGEN]}",
    ]
    return "\n".join(zeilen) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("url", help="https://host[:port] der eigenen Installation")
    ap.add_argument(
        "--pfad", default="/login/", help="Seite für Header- und Cookie-Prüfung"
    )
    ap.add_argument("--cafile", help="zusätzliche CA (nur für Tests mit eigener CA)")
    ap.add_argument("--ohne-ports", action="store_true", help="Portscan auslassen")
    ap.add_argument("--bericht", help="Markdown-Bericht in diese Datei schreiben")
    a = ap.parse_args(argv)

    u = urllib.parse.urlparse(a.url)
    if u.scheme != "https" or not u.hostname:
        print("Die URL muss mit https:// beginnen.", file=sys.stderr)
        return 2
    host, port = u.hostname, u.port or 443

    pruefungen: list[Pruefung] = []
    if not a.ohne_ports:
        pruefungen += pruefe_ports(host)
    else:
        pruefungen.append(
            Pruefung("Ports", "Portscan", UEBERSPRUNGEN, "mit --ohne-ports ausgelassen")
        )
    pruefungen += pruefe_tls(host, port, a.cafile)
    pruefungen += pruefe_web(host, port, a.cafile, a.pfad)
    if port == 443:
        pruefungen += pruefe_weiterleitung(host)

    text = bericht(a.url, pruefungen)
    print(text)
    if a.bericht:
        with open(a.bericht, "w", encoding="utf-8") as f:
            f.write(text)
    return 1 if any(p.status == FEHLER for p in pruefungen) else 0


if __name__ == "__main__":
    sys.exit(main())
