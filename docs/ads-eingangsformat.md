# Ads-Eingangsformat (Standard-CSV)

Das Standardformat für Werbekosten aus Johanns eigener Ads-Automatisierung. Der generische Ads-Import
(T-110, Seite „Ads-Import“) liest es **ohne Spaltenzuordnung**: Kopfzeile genau wie unten, Import
starten, Vorschau prüfen, übernehmen. Ein Upload-Endpunkt für die Automatisierung ist bewusst nicht Teil
dieses Formats; die Datei geht von Hand über die Importseite.

Beispiel: `tests/fixtures/ads/standard-eingangsformat.csv` (erfunden, keine echten Daten).

## Spalten

| Spalte (Kopfzeile) | Pflicht | Inhalt |
|---|---|---|
| `Monat` | ja | Berichtsmonat als `JJJJ-MM`, z. B. `2026-03` (auch `03/2026` und `03.2026` werden gelesen). Ein volles Datum (`2026-03-15`) geht ebenfalls; die Kosten zählen dann an diesem Tag. |
| `Plattform` | ja | Name der Plattform, z. B. `Otto`, `AY`, `Google`. Schreibweise gleich lassen: Item-Zuordnung, Kampagnenzuordnung und Dublettenprüfung gehen nach diesem Namen. |
| `Kampagne` | ja | Kampagnenname wie in der Plattform. Über ihn läuft die Kampagnenzuordnung (Kanal, Produktgruppe, Produkt). |
| `Plattform-ID` | nein | Die Artikel-/Produkt-ID der Plattform (Item-ID). Leer, wenn die Kosten keinem einzelnen Produkt gehören. |
| `SKU` | nein | Artikelnummer der Warenwirtschaft. Siehe unten. |
| `Kosten netto` | ja | Werbekosten netto in Euro, Dezimalpunkt (`123.45`) oder Dezimalkomma (`123,45`), ohne Tausenderpunkt. Umsatzsteuer auf Ads gehört nicht in den Deckungsbeitrag. |

Zusatzspalten (z. B. `Konto`, `Klicks`, `Impressionen`, `Conversion-Wert`) sind erlaubt und werden
erkannt; das Standardformat braucht sie nicht. Ohne `Konto` bleibt das Konto leer.

## Datei

UTF-8 (oder Windows-1252), Trennzeichen `;` oder `,` (wird erkannt), eine Kopfzeile, eine Zeile je
Monat, Plattform, Kampagne und Plattform-ID. Beim Import wird „Kosten netto“ als **netto** festgelegt.

## So werden die Kosten zugeordnet

1. **Plattform-ID und SKU**: Die Datei sagt selbst, welcher Artikel gemeint ist. Beim Übernehmen legt
   der Import die Item-Zuordnung (Plattform + Plattform-ID → SKU) an, falls es sie noch nicht gibt; sie
   steht im Änderungsprotokoll. Die Kosten gehören dem Produkt direkt („Ads direkt“).
2. **Nur SKU** (Plattform-ID leer): Die SKU dient als Kennung (Plattform + SKU → Artikel), die Kosten
   gehören dem Produkt direkt.
3. **Nur Plattform-ID** (SKU leer): Es gilt die vorhandene Item-Zuordnung. Fehlt sie, meldet die Vorschau
   „Item-/Produkt-ID ist keiner SKU zugeordnet“ und bietet „jetzt zuordnen“ an.
4. **Beides leer**: Die Kosten gehören der Kampagne; sie landen in dem Kostentopf, den die
   Kampagnenzuordnung festlegt (verteilt nach Verteilschlüssel), sonst auf der Firmenebene.

## Was die Vorschau blockiert

- Pflichtfeld leer oder `Monat` nicht lesbar.
- `SKU` kennt kein Artikel der Stammdaten (Artikel zuerst anlegen).
- Widerspruch: Die Plattform-ID ist schon einer **anderen** SKU zugeordnet. Zuordnung bewusst ändern
  (Pflegeseite), nicht über die Datei.
- Kosten in einem abgeschlossenen Monat (Monat wiedereröffnen).

Warnungen (die Übernahme bleibt möglich): negative Kosten, mehr als zwei Nachkommastellen, doppelte
Zeile (gleicher Monat, Plattform, Konto, Kampagne und Plattform-ID).

## Zweiter Import desselben Monats

Gleicher Schlüssel (Monat, Plattform, Konto, Kampagne, Plattform-ID) wie ein bereits übernommener
Import: Die Vorschau meldet die Kollision, „ersetzen“ nimmt den alten Import zurück und übernimmt den
neuen. Dieselbe Datei zweimal wird als Dublette erkannt.
