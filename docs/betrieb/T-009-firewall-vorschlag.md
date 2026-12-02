# T-009 Hostinger-Firewall – Regelvorschlag (nur Vorschlag, nichts aktiviert)

Befund 2026-12-02 (lesend):
- Docker veröffentlicht nur Caddy auf 80/443 (TCP). Alle anderen Container ohne Host-Port; gb-cart-test (beendet) nur auf 127.0.0.1:8094. Der Docker-umgeht-ufw-Effekt trifft heute also nur 80/443, die ohnehin offen sein sollen.
- Python-Dienste auf 0.0.0.0:8765/8766/8871/8872 sind Host-Prozesse (Arbeitsordner unter /tmp/claude-1000/…, also Betreibers Claude-Code-Tests). Nur durch ufw geschützt. Hostinger-Firewall wäre hier die zweite Schicht.
- Tailscale lauscht auf UDP 41641 (direkte Verbindungen); ohne die Regel läuft es über Relay.

Regeln (eingehend, sonst alles verwerfen):
1. TCP 22 von überall (Johann/Betreiber haben wechselnde IPs). Schlüssel-Login only.
2. TCP 80 von überall.
3. TCP 443 von überall.
4. UDP 41641 von überall (Tailscale, optional; ohne = langsamer über Relay).
5. Nicht freigeben: UDP 443 (Caddy-HTTP/3 ist nicht veröffentlicht), 8765-8872, 2019.
Vor dem Zuweisen: Betreiber informieren (Server ist geteilt); danach Test von außen (SSH, https der Seiten, Tailscale-Status). Rückweg: Zuweisung im hPanel/API wieder lösen.
