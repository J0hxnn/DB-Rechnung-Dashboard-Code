# T-090 Technische und organisatorische Maßnahmen (Art. 32) – Entwurf W5

Verweise auf Aufgaben; „Ist“ = am Server am 2026-12-02 lesend festgestellt, „Plan“ = Aufgabe noch nicht erledigt.

| Schutzziel (Art. 32 Abs. 1) | Maßnahme | Aufgabe | Stand |
|---|---|---|---|
| a) Pseudonymisierung/Verschlüsselung | TLS für die Plattform; Backups verschlüsselt | [T-Nummern ergänzen] | Plan |
| b) Vertraulichkeit, Integrität | SSH nur per Schlüssel (PasswordAuthentication no); Login der Plattform mit Passwort (bewusst ohne 2FA); Rechtekonzept | T-010 | Ist/Plan |
| b) Zugangskontrolle Netz | ufw: nur 22/80/443; Hostinger-Firewall | T-011, T-009 | ufw Ist, Hostinger offen |
| b) Missbrauchsschutz | fail2ban für SSH wurde verworfen (T-013) | – | verworfen |
| b) Aktualität | unattended-upgrades aktiv; Neustartregel | T-012 | Ist (Neustart offen) |
| b) Hosting-Konto | Passwort, 2FA-Entscheidung | T-016 | Plan |
| c) Verfügbarkeit, Wiederherstellung | Backups, Restore-Test | T-080ff. | Plan |
| d) Regelmäßige Prüfung | jährliche Durchsicht dieser Seite, Restore-Test | – | Plan |

Hinweis: Der Server wird mit weiteren Diensten geteilt (JoFlo/Claude Code, Container anderer Projekte). Trennung der Dienste (Docker-Netze, eigene Datenbank-Nutzer) ist hier gesondert zu beschreiben, sobald T-014/T-018 stehen.
