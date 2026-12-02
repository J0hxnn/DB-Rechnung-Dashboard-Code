# Go-live-Check (T-095)

Prüft die eigene Installation vor dem Go-live. Nur lesend, nur gegen den angegebenen Host.

## Was geprüft wird

| Bereich | Erwartung | Quelle |
|---|---|---|
| Ports (nmap, IPv4 und IPv6, alle 65535) | offen nur 22, 80, 443 | T-095 |
| TLS | 1.2 und 1.3 angeboten, 1.0 und 1.1 abgelehnt, Zertifikat gültig, Name passt, mindestens 14 Tage Restlaufzeit | T-095 |
| Header | HSTS mindestens ein Jahr, CSP ohne `unsafe-inline`/`unsafe-eval` bei Skripten mit `object-src`, `base-uri`, `frame-ancestors` auf `'none'`, `nosniff`, Referrer-Policy, `no-store`, Server ohne Version | T-038 |
| Cookies | `__Host-`-Präfix beim Session-Cookie, `Secure`, `HttpOnly`, `SameSite=Lax/Strict`, `Path=/`, kein `Domain` | T-034 |
| Weiterleitung | Port 80 leitet auf https | T-039 |
| ZAP-Baseline (Soll) | Funde dokumentieren und abarbeiten, jährlich wiederholen | T-095 |

Hinweis: Die Note von SSL Labs (mindestens A) ersetzt dieses Skript nicht; sie wird zusätzlich einmal von Hand
auf ssllabs.com geprüft.

## Einmalig einrichten (GitHub)

1. Repository-Variable `GOLIVE_HOSTS` anlegen (Settings, Secrets and variables, Actions, Variables), z. B.
   `controlling.example.de`. Nur diese Hosts lassen sich prüfen; ohne die Variable bricht der Lauf ab.
2. Optional zwei Secrets `GOLIVE_BENUTZER` und `GOLIVE_PASSWORT` für ein Konto, das nur für diese Prüfung
   existiert. Dann wird auch der Session-Cookie nach einem Login geprüft. Das Konto danach sperren oder
   löschen. Ohne die Secrets steht der Session-Cookie als „übersprungen“ im Bericht.

## Ausführen

- GitHub: Actions, „golive-check“, Run workflow, URL eintragen (`https://...`). Der Bericht steht in der
  Zusammenfassung des Laufs und als Artefakt `golive-check-bericht` (inklusive ZAP-Bericht).
- Lokal: `python3 scripts/golive_check.py https://controlling.example.de --bericht bericht.md`
  (nmap muss installiert sein; ohne Portscan: `--ohne-ports`). Konto-Zugangsdaten nur über die Umgebung
  (`GOLIVE_BENUTZER`, `GOLIVE_PASSWORT`), nie als Argument.

Ende 0 = keine Fehler. Warnungen und übersprungene Prüfungen (z. B. kein IPv6-Eintrag) sind im Bericht
sichtbar und müssen vor dem Go-live bewertet werden.

## Grenzen

- Der Portscan läuft vom GitHub-Runner aus; IPv6 steht dort nicht immer zur Verfügung. Dann meldet der
  Bericht „keine Adresse dieser Familie“ oder einen nmap-Fehler als übersprungen; der IPv6-Scan wird dann von
  einem anderen Netz aus wiederholt.
- Die Prüfung von TLS 1.0/1.1 hängt davon ab, ob die lokale OpenSSL-Version sie anbieten kann; sonst steht
  „übersprungen“.
- ZAP läuft passiv (Baseline) und ersetzt keinen Penetrationstest.
