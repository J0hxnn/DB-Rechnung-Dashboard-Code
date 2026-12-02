# T-104 Mailversand – Vorschlag, Entwurf W5

Bedarf: wenige Systemmails (Fehlermails an ADMINS, Zertifikatsablauf, Backup-Lebenszeichen, Passwort-Zurücksetzen). Geschätzt unter 100 Mails/Monat, 2 Empfänger.

| Option | Pro | Contra | Kosten (Richtwert, **vor Entscheidung beim Anbieter prüfen**) |
|---|---|---|---|
| A: Hostinger-Mailbox der eigenen Domain (SMTP) | Domain, SPF/DKIM meist schon im hPanel einrichtbar; ein Anbieter; keine zusätzliche Verarbeitung | Mailbox-Tarif nötig; Versandlimits pro Stunde; Postfach-Passwort als Secret | Mailbox-Paket oft ab wenigen €/Monat; bei bestehender Domain/Mail-Plan evtl. 0 € zusätzlich |
| B: Transaktionsdienst mit EU-Rechenzentrum (z. B. Brevo, Mailjet) | Zustellbarkeit, Logs; Gratis-Stufe reicht | Weiterer Auftragsverarbeiter (AV-Vertrag, T-088/T-089 ergänzen); Anbieter-Konto mehr | Gratis-Stufe meist ausreichend (Kontingent prüfen) |

**Empfehlung A**, falls die Firmendomain schon bei Hostinger liegt und eine Mailbox existiert oder günstig dazukommt: weniger Anbieter, weniger Datenschutzaufwand. Sonst B.

## Umsetzung (nach Entscheidung)
1. Absender festlegen, z. B. `controlling@<firmendomain>`.
2. SPF- und DKIM-Eintrag in der DNS-Zone der Absenderdomain setzen (DMARC auf `p=none` starten).
3. Zugangsdaten nur als Secret (T-041), nicht im Repo.
4. Testmail aus der App, Eingang und Header (SPF/DKIM = pass) prüfen.

## Fragen an Johann (über Orchestrator)
- OFFEN (Johann): Welche Domain als Absender? Liegt sie bei Hostinger?
- OFFEN (Johann): Gibt es schon eine Mailbox/einen Mail-Plan dort?
