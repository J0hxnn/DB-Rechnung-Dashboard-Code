# Abnahme-Pilot: Checkliste für Johann (A96, T-096)

Ziel: Einmal den ganzen Weg vom Nutzer bis zum Monatsabschluss auf dem **echten Server** gehen und prüfen,
ob die Zahlen mit deiner Excel übereinstimmen (centgenau). Derselbe Weg läuft als automatischer Test
(`tests/test_abnahme_pilot.py`, synthetische Daten); diese Liste macht ihn mit deinen echten Dateien.

Adresse der Plattform: `https://controlling.greenbomb.shop`. Nimm für den Pilot **einen abgeschlossenen
Monat**, dessen Excel du kennst (die Excel bleibt die Referenz). Vor dem Pilot ein Backup ziehen
(`docs/betrieb/`), damit du alles zurückdrehen kannst.

Kästchen abhaken, Abweichungen in die Spalte „Notiz“ schreiben. Bricht ein Schritt ab, stopp und melde dich
mit der Schrittnummer und dem Text auf dem Bildschirm.

## 0. Vorbereitung (einmal)

| ☐ | Was | Erwartung | Notiz |
|---|---|---|---|
| ☐ | `https://controlling.greenbomb.shop` öffnen | Anmeldeseite, Schloss im Browser (HTTPS) | |
| ☐ | Datenschutzseite `/datenschutz/` lesen | Seite öffnet ohne Anmeldung | |
| ☐ | Deploy lief (`scripts/deploy.sh`), Standardstufen DB1 und DB2 sind angelegt | Seite `/pflege/stufen/` zeigt „DB1“ und „DB2 (nach Ads)“ | |

### Kanäle: die Namen müssen genau stimmen
Die Plattform kennt die Excel-Kürzel nur über **eine feste Zuordnung** (`calc/kanaele.py`). Die Kanäle in der
Datenbank müssen deshalb genau so heißen, sonst werden Werbekosten nicht dem richtigen Kanal zugeordnet:

| Excel | Kanalname in der Plattform |
|---|---|
| OTT | `Otto` |
| AY | `About You` |
| AVO | `Avocado Store` |
| LIM | `Limango` |
| GAL | `Galeria` |
| BOL | `Bol` |
| Shopify | `Shopify` |

Der WaWi-Import legt die Namen selbst so fest (aus „Art des Vorganges“). Fehlt ein Kanal, zeigt die Vorschau
„Kanal ist unbekannt“ mit **jetzt anlegen**; das darfst du anklicken, der Name stimmt dann.
Zusätzlich braucht der Import einen Kanal für die Quelle selbst, z. B. `Warenwirtschaft`.

| ☐ | Prüfung | Erwartung | Notiz |
|---|---|---|---|
| ☐ | Die Kanalnamen oben stimmen (Admin → Kanäle oder in der ersten Vorschau) | genau die Schreibweise der Tabelle | |

## 1. Nutzer anlegen (als Admin)

| ☐ | Schritt | Erwartung | Notiz |
|---|---|---|---|
| ☐ | Als Admin anmelden, `/admin/` öffnen | Admin-Seite | |
| ☐ | Nutzer → „Nutzer hinzufügen“, Benutzername und Startpasswort, speichern | Nutzer erscheint in der Liste; „Mitarbeiterstatus“ **nicht** gesetzt | |

## 2. Anmelden und Passwort ändern (als der neue Nutzer, privates Fenster)

| ☐ | Schritt | Erwartung | Notiz |
|---|---|---|---|
| ☐ | Mit dem Startpasswort anmelden | Weiterleitung auf „Passwort ändern“ | |
| ☐ | Neues, langes Passwort setzen | Meldung „Passwort geändert“; danach erneut mit dem neuen Passwort anmelden | |
| ☐ | `/admin/` öffnen | Der normale Nutzer kommt **nicht** hinein | |
| ☐ | 10-mal falsches Passwort eingeben (zum Test mit einem Testnutzer) | Immer dieselbe Meldung, danach Sperre für 30 Minuten; Einträge im Sicherheitslog | |

## 3. WaWi-Import (`/import/`)

| ☐ | Schritt | Erwartung | Notiz |
|---|---|---|---|
| ☐ | Datei der Warenwirtschaft (Blatt „Vorgänge“) hochladen: Jahr, Monat, Kanal `Warenwirtschaft` | Vorschau mit „Kanal je Zeile“; **keine** roten Zeilen (bei unbekannten Artikeln/Kanälen „jetzt anlegen“) | |
| ☐ | Zeilenzahl der Vorschau | = Zeilenzahl der Datei (Artikel 1000 mitgezählt) | |
| ☐ | Summe „Betrag“ der Vorschau | = Summe brutto der Excel-Spalte SUMME (Artikel 1000 zählt 0) | |
| ☐ | „Übernehmen“ | Meldung „… Zeilen übernommen“; Import-Protokoll `/import/protokoll/` zeigt den Lauf mit deinem Nutzernamen und Dateihash | |
| ☐ | Datei **noch einmal** hochladen | Alle Zeilen als Dubletten markiert; nichts wird doppelt übernommen | |

## 4. Werbekosten-Import (`/ads/import/`)

**Otto (Product Ads):**

| ☐ | Schritt | Erwartung | Notiz |
|---|---|---|---|
| ☐ | Otto-Export hochladen: Kanal `Otto`, Kalendermonat `JJJJ-MM`, Vorlage „Automatisch erkennen“, Kosten **netto** | Vorlage „Otto Product Ads“ erkannt; Summe der Ausgaben = Summe in Ottos Bericht | |
| ☐ | „Übernehmen“ | Kosten stehen im gewählten Monat (keine Tagesaufteilung) | |

**About You (Standardformat):**

| ☐ | Schritt | Erwartung | Notiz |
|---|---|---|---|
| ☐ | AY-Datei im Standardformat (`docs/ads-eingangsformat.md`): Kanal `About You`, Monat, netto | Summe „Kosten netto“ stimmt mit deiner Datei | |
| ☐ | Fehlerliste „Item-/Produkt-ID ohne SKU“ (`/ads/zuordnung/items/`) | Nicht zugeordnete AY-IDs sind aufgelistet; SKU eintragen und „Jetzt zuordnen“ | |

Werbung läuft nur bei About You und Otto. Kosten ohne Produkt-ID bleiben im **Kanal des Uploads** und werden
dort nach Nettoumsatz der Produkte im Monat verteilt; die Produktansicht nennt sie „ohne Mapping“.

## 5. Produktansicht DB1/DB2 (`/auswertung/produkte/`)

| ☐ | Prüfung | Erwartung | Notiz |
|---|---|---|---|
| ☐ | Periode wählen | Tabelle mit Nettoumsatz, DB1, Ads direkt, Ads geschlüsselt, DB2 | |
| ☐ | Nettoumsatz und DB1 je Produkt gegen die Excel (3 Stichproben) | **centgenau** gleich | |
| ☐ | Ein Produkt, das **nur über Avocado** verkauft wurde | Ads direkt = 0, Ads geschlüsselt = 0, DB2 = DB1 | |
| ☐ | Artikel 1000 | Als „Versand“ gekennzeichnet, bekommt keine Ads | |
| ☐ | Summe aller Ads (Produkte + Firmenebene) | = Summe der beiden Ads-Dateien | |
| ☐ | Hinweise über der Tabelle | Nennen den Betrag „ohne Mapping“ und alle Warnungen; nichts Unerklärtes | |

## 6. Excel-Export

| ☐ | Prüfung | Erwartung | Notiz |
|---|---|---|---|
| ☐ | „Excel herunterladen“ in der Produktansicht | Datei öffnet in Excel; dieselben Zahlen wie auf dem Bildschirm; Beträge als Zahlen, nicht als Text | |

## 7. Monatsabschluss (`/perioden/`)

| ☐ | Schritt | Erwartung | Notiz |
|---|---|---|---|
| ☐ | „abschließen“ für den Pilotmonat | Meldung „… ist abgeschlossen“. Blockiert der Abschluss, steht der Grund da (z. B. Werbekosten ohne Zuordnung, Abstimmung) | |
| ☐ | Erneut hochladen (WaWi-Datei) | Wird abgelehnt: Periode ist abgeschlossen | |
| ☐ | „wiederöffnen“ nur mit Begründung | Begründung ist Pflicht; der Vorgang steht im Protokoll | |

## Bekannte Lücken (Stand der Abnahme)

- **Otto-Ads mit mehreren Varianten-SKUs:** Die SKU-Liste wird gespeichert und die Verteilung auf Varianten
  ist programmiert, die Ads-Einordnung ruft sie aber noch nicht auf. Die Otto-Ads laufen deshalb über den
  Rückfall „ohne Mapping“ im Kanal Otto (nach Nettoumsatz geschlüsselt) statt direkt auf die Varianten.
  Die Beträge stimmen bei gleichen Gewichten, die Kennzeichnung und die Fehlerliste nicht. Offener Test:
  `test_otto_ads_mit_sku_liste_gehen_direkt_auf_die_varianten` (erwarteter Fehlschlag).
- **About-You-Product-ID → SKU:** Es gibt noch keine Quelle für die Zuordnung (rund 77 % der Ads). Bis dahin gilt
  der Rückfall „ohne Mapping“ im Kanal About You.
- Die kanonischen Kanalnamen oben (z. B. `Galeria`) sind aus dem WaWi-Import abgeleitet; weicht dein Excel-Kürzel
  GAL von Galeria ab, bitte melden (eine Zeile in `calc/kanaele.py`).

## Ergebnis

| Abgenommen am | von | Offene Punkte |
|---|---|---|
| | | |
