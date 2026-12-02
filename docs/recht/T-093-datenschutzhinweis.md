# T-093 Datenschutzhinweis, Impressum-Link, kein Cookie-Banner – Entwurf W5

**Kein Rechtstext, nur Gerüst.** OFFEN (Johann): Fertigen Text prüft Johann bzw. ein Jurist/Datenschutzgenerator; Anschrift und Impressum-URL ergänzen.

## Inhalte (ohne Login erreichbar, z. B. /datenschutz)
- Verantwortlicher: Liebegott GbR [Anschrift, Kontakt].
- Server-Logs: IP-Adresse, Zeit, aufgerufene Adresse. Zweck: Betrieb und Sicherheit. Rechtsgrundlage: Art. 6 Abs. 1 lit. f DSGVO. Dauer: [14 Tage, siehe T-091].
- Cookies: nur technisch notwendiges Session- und CSRF-Cookie, nach Schließen/Ablauf ungültig. Keine Analyse, keine Werbung.
- Hosting: Hostinger als Auftragsverarbeiter [Standort nach T-088].
- Rechte der Betroffenen (Auskunft, Löschung …) und Beschwerderecht bei der Aufsichtsbehörde.

## Footer der Login-Seite
Links „Datenschutz“ und „Impressum“ (Impressum = Firmen-Impressum der Liebegott GbR, [URL eintragen]).

## Technische Prüfung (Browser-Entwicklertools)
- [ ] Application > Cookies: nur Session und CSRF
- [ ] Network: keine Anfragen an fremde Domains (Schriften, Analytics, CDN) → deshalb Schriften selbst ausliefern
- [ ] Dann ist kein Cookie-Banner nötig
