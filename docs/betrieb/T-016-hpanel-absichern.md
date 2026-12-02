# T-016 Hostinger-Konto (hPanel) absichern – Entwurf W5

Stand: Entwurf, nichts am Konto geändert.

## Warum
Über das hPanel lassen sich Server, Snapshots und Backups löschen. Wer das Konto übernimmt, kann alles löschen. Der Plattform-Login (bewusst ohne 2FA) ist davon getrennt.

## Maßnahmen
1. Passwort: lang (mind. 20 Zeichen, zufällig), nur für Hostinger, im gemeinsamen Passwortmanager.
2. 2FA fürs hPanel: **Empfehlung ein.** Begründung: Konto kann alles löschen, Aufwand gering. Das widerspricht nicht der Entscheidung „kein 2FA“ für die Plattform.
3. Wiederherstellung: Wiederherstellungscodes im Passwortmanager, nicht im selben Eintrag wie das Passwort.
4. API-Token (wird für die Hostinger-Werkzeuge genutzt): nur bei Bedarf, Ablaufdatum setzen, nicht im Repo.
5. Zugriff: nur die zwei Nutzer, Mitgliederliste einmal im Jahr prüfen.

## Zu entscheiden (Johann)
- OFFEN (Johann): 2FA fürs hPanel ja/nein (Empfehlung: ja). Entscheidung mit Datum eintragen: ________
- OFFEN (Johann): Welcher Passwortmanager ist „der gemeinsame“?

## Prüfkriterien
- [ ] Passwort im Passwortmanager (Eintrag existiert, Johann bestätigt)
- [ ] 2FA-Entscheidung dokumentiert
