# Datenquellen und monatlicher Ablauf

Was in die Plattform hineinkommt, woher es stammt und was du jeden Monat tun musst. Es gibt keine
automatische Schnittstelle: Alle Dateien lädst du von Hand hoch. Zuerst kommt immer eine **Vorschau**;
erst „Übernehmen“ schreibt in die Auswertung. Jeder Import lässt sich wieder zurücknehmen.

**Stand der Seiten:** Was noch nicht freigeschaltet ist, steht in der Tabelle „Stand“ (Abschnitt 1).

## 1. Die Quellen auf einen Blick

| Quelle | Wofür | Wo hochladen | Stand |
|---|---|---|---|
| WaWi-Vorgänge und Retouren | Umsatz, Menge, Retouren | „Import“ (`/import/`) | fertig |
| Artikelstamm (Einkaufspreise) | Wareneinsatz | Pflegeseite „Einstandspreise“ (`/pflege/`); Dateiimport kommt (T-132) | Handpflege fertig, Datei offen |
| SLS-Versandrechnung | Land und Versandkosten je Paket | „Import“ | in Prüfung (T-133, PR #153) |
| Otto Product Ads | Werbekosten Otto | „Ads-Import“ (`/ads/import/`) | fertig |
| About You Sponsored Products | Werbekosten About You | „Ads-Import“ | in Prüfung (T-126, PR #150) |
| Avocado-Provisionsabrechnung (Stripe) | tatsächliche Provision, Vergleich mit der Pauschale | „Provisionsabrechnungen“ (`/provision/`) | in Prüfung (T-099, PR #148) |
| Standard-Eingangsformat (Ads) | Werbekosten aus deiner eigenen Automatisierung | „Ads-Import“ | fertig |

## 2. Je Quelle

### WaWi-Vorgänge und Retouren
- **Inhalt:** Eine Zeile je Artikelposition eines Belegs (Vorgänge) und je zurückgeschickter Position
  (Retouren). Daraus entstehen Umsatz, Menge und Retourenmenge je Bestellung.
- **Format:** Excel-Datei aus der Warenwirtschaft mit den Blättern „Vorgänge“ und „Retouren“. Erkannt
  wird die Datei an Spalten wie Belegnummer, Auftragsnummer, Artikelnummer, Menge und „Art des
  Vorganges“ (daraus wird der Kanal: Avocado Store, Shopify, About You, Otto, Limango, Galeria, Bol).
  Retouren haben eine negative Menge.
- **Upload:** „Import“, Kanal wählen, Datei hochladen.
- **Monatsbezug:** Das Belegdatum der Zeile. Eine Retoure zählt im Monat der Ursprungsbestellung.
- **Kontrollsumme:** Die Vorschau zeigt Zeilenzahl, Umsatz und Menge. Sie müssen zu deiner Datei
  passen (Summe der Spalte SUMME bzw. der Liefermenge in Excel).
- **Datenschutz:** Die Adressnummer (Kunde) wird nicht gespeichert. Die Versandposition (Artikel
  1000) zählt wie in deiner Excel nicht im Umsatz.

### Artikelstamm (Einkaufspreise)
- **Inhalt:** Artikelnummer, Gruppe und Einkaufspreis (EK) je Artikel. Ohne EK gibt es keinen
  Deckungsbeitrag.
- **Format:** Wie dein Excel-Blatt „tbl_Artikeldaten“ (Artikelnummer, Größe, Style, Motiv, Farbe,
  Saison, Preise, Type, EK).
- **Upload:** Bisher von Hand auf der Pflegeseite „Einstandspreise“, jeder Preis mit „gültig ab“.
  Der Dateiimport ist als T-132 geplant.
- **Monatsbezug:** „Gültig ab“. Eine Preisänderung gilt ab dem Datum und verändert alte Monate nicht.
- **Kontrollsumme:** Zeilenzahl der Datei gleich Zahl der angelegten Preise (beim Dateiimport).

### SLS-Versandrechnung
- **Inhalt:** Je Paket Belegnummer, Land, Versandart, Gewicht und Versandpreis. Die Plattform teilt die
  Kosten durch die Zahl der Artikel im Paket und ordnet sie über die Belegnummer zu.
- **Format:** Wie dein Excel-Blatt „tbl_SLS Rechnungen“ (Historydatum, Belegnummer, Auftragsnummer,
  Länderbezeichnung, Versandart, Gewicht, Pick/Pack, Versandpreis, Gesamt).
- **Upload:** „Import“ (sobald T-133 freigeschaltet ist).
- **Monatsbezug:** Über die Belegnummer zum Monat des Vorgangs.
- **Kontrollsumme:** Summe „Gesamt“ der Datei gleich Summe in der Vorschau.

### Otto Product Ads
- **Inhalt:** Werbekosten je Kampagne und Artikel, dazu Klicks und Impressionen. Umsatz und ROAS der
  Plattform werden nur angezeigt, nie in den Deckungsbeitrag eingerechnet.
- **Format:** CSV mit Semikolon. Zeile 1 ist ein Kommentar, dann eine Leerzeile, dann die
  Kopfzeile (Kampagnentyp & -name, Artikelnummer, SKU, Ausgaben …). Die Datei hat kein Datum.
- **Upload:** „Ads-Import“. **Kalendermonat selbst eintragen** (JJJJ-MM).
- **Monatsbezug:** Der eingetragene Monat. Ein Export je Kalendermonat.
- **Kontrollsumme:** „Kosten netto“ in der Vorschau gleich „Kosten laut Datei“. Zeilen ohne
  Ausgaben werden ignoriert und gezählt. Ab 30.000 Zeilen warnt die Vorschau, dass der Export
  abgeschnitten sein könnte.

### About You Sponsored Products
- **Inhalt:** Werbekosten (Ad Spend) je Produkt und Kampagne; Umsatz und ROAS der Plattform nur zur
  Information.
- **Format:** Excel-Export von About You (Sponsored Products), Kopfzeile mit Product ID, Ad Spend,
  Klicks, Impressionen. Wird automatisch erkannt.
- **Upload:** „Ads-Import“, Kalendermonat eintragen.
- **Monatsbezug:** Der eingetragene Monat. Ein Export je Kalendermonat.
- **Kontrollsumme:** Summe Ad Spend der Datei gleich „Kosten laut Datei“ in der Vorschau. Produkte
  ohne Zuordnung zu einer Artikelnummer meldet die Vorschau; sie lassen sich dort zuordnen.

### Avocado-Provisionsabrechnung (Stripe)
- **Inhalt:** Die tatsächliche Provision je Bestellung. Drei Abschnitte: Versendete Artikel,
  Rückabgewickelte Artikel (Erstattungen, mindern die Kosten) und Nicht verfügbare Artikel
  (Händlerstorno, in der Vorschau als „Auffällig“ markiert).
- **Format:** Excel, Blatt „Provisionsabrechnung“, Zeitraum steht im Titel.
- **Upload:** „Provisionsabrechnungen“, Datei hochladen, Vorschau prüfen, übernehmen.
- **Monatsbezug:** Der Zeitraum der Abrechnung (ein Kalendermonat).
- **Kontrollsumme:** Zwischensummen, Gesamt, „Abgezogene Provision“ und Rechnungsbetrag werden auf den
  Cent gegen die Zeilen geprüft. Stimmt etwas nicht, lässt sich die Datei nicht übernehmen.
- **Wirkung:** Die Abrechnung wird nur **gegen die Pauschale gehalten** (Seite „Pauschale gegen Ist“,
  `/provision/abgleich/`). Der Deckungsbeitrag rechnet weiter mit der Pauschale. Ein Monat ohne
  Abrechnung steht dort als „geschätzt“.
- **Datenschutz:** Die Spalte „Kunde“ wird nicht gelesen. Die Originaldatei wird nicht gespeichert.

### Standard-Eingangsformat (Ads)
- **Inhalt:** Werbekosten aus deiner eigenen Automatisierung, für jede Plattform.
- **Format:** CSV mit der Kopfzeile `Monat; Plattform; Kampagne; Plattform-ID; SKU; Kosten netto`
  (Plattform-ID und SKU optional). Beschreibung und Beispiel: `docs/ads-eingangsformat.md`.
- **Upload:** „Ads-Import“. Der Monat steht in der Datei, kein Monat im Formular nötig.
- **Monatsbezug:** Die Spalte „Monat“.
- **Kontrollsumme:** „Kosten netto“ gleich „Kosten laut Datei“.

## 3. Monatlicher Ablauf für Johann

Voraussetzung: Der Monat ist vorbei und alle Exporte liegen bereit.

1. **Einkaufspreise prüfen.** Gibt es neue Artikel oder neue Preise? Dann zuerst anlegen
   (Pflegeseite „Einstandspreise“, mit „gültig ab“). Sonst fehlt später der Wareneinsatz.
2. **WaWi-Vorgänge und Retouren hochladen** („Import“). Vorschau lesen: Zeilenzahl und Summen
   mit der Datei vergleichen, Warnungen anschauen, dann „Übernehmen“.
3. **SLS-Versandrechnung hochladen** („Import“), sobald die Seite freigeschaltet ist.
   Gleiches Vorgehen: Vorschau, Summe vergleichen, übernehmen.
4. **Werbekosten hochladen** („Ads-Import“): je Plattform eine Datei. Bei Otto und About You den
   **Kalendermonat eintragen** und darauf achten, dass die Datei genau diesen Monat enthält:
   **ein Export je Kalendermonat**, nicht mehrere Monate in einer Datei. Unbekannte Produkte
   zuordnen, wenn die Vorschau danach fragt.
5. **Avocado-Provisionsabrechnung hochladen** („Provisionsabrechnungen“), Vorschau prüfen,
   übernehmen. Danach „Pauschale gegen Ist“ ansehen: große Abweichungen je Bestellung klären.
6. **Auswertung prüfen.** Monatsreview und Abstimmung anschauen: Stimmen die Summen mit deiner
   Excel überein? Fehlen Kosten (Hinweise in der Auswertung)?
7. **Monat abschließen** („Perioden“, „Abschließen“). Danach nimmt der Monat keine Importe und keine
   Rücknahmen mehr an. Ein Fehler später? „Wiederöffnen“ geht nur mit Begründung und wird
   protokolliert.

**Worauf du achten musst**
- Die Reihenfolge ist wichtig: erst Einkaufspreise und WaWi, dann Versand, Werbung und Provision.
- Dieselbe Datei zweimal hochladen wird als Dublette erkannt und blockiert. Lädst du einen Monat
  neu hoch, zuerst den alten Import zurücknehmen („ersetzen“ bei Ads).
- Fehler in der Vorschau (rot) sperren das Übernehmen. Die Fehlerliste lässt sich als Excel laden.
- Nach dem Abschluss ändert sich nichts mehr am Monat, außer du öffnest ihn wieder.
- Echte Dateien liegen nur auf deinem Rechner, nie im Repository.

## 4. Noch offen

- Datei-Import der Einkaufspreise (T-132) und SLS-Import (T-133): Abschnitte oben beschreiben den
  geplanten Stand und werden mit der Freigabe geprüft.
- Schnittstellen (API) zu den Quellen gibt es nicht; alle Exporte macht Johann von Hand.
