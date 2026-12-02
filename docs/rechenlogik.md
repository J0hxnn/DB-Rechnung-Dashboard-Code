# Rechenlogik der Excel „DB-Excel“ (T-001)

Stand: Analyse der beiden Dateien `DB-Excel` (zwei Fassungen) mit
`scripts/excel_inventar.py` und stichprobenfreien Summenprüfungen. Dieses Dokument enthält
nur Logik in Klartext, keine Beträge, keine Kunden- und keine Artikelnamen. Die Rohdaten
liegen außerhalb des Repos.

## 1. Ergebnis in Kürze

- **Ja, das ist eine DB-Rechnung**, kein reiner Retourenbericht. Je Vorgangszeile (eine
  Artikelposition eines Belegs) wird ein Deckungsbeitrag („DB €“) gerechnet. Der Dateiname
  stammt daher, dass die Retouren der Auslöser waren: Retouren mindern Erlös, Wareneinsatz und
  Gebühren und verursachen eigene Kosten.
- Die Rechnung ist **eine einzige Stufe** je Zeile (Nettoerlös nach Retoure minus
  Provision, Wareneinsatz, Hinversand, Retourenkosten). Fixkosten und mehrere DB-Stufen gibt
  es in dieser Datei nicht.
- Die Datei kennt **sieben Verkaufskanäle**, darunter den **eigenen Shop (Shopify)** mit
  keiner Provision. Shopify ist also in den Daten enthalten.
- Gerechnet wird mit **voller Gleitkommagenauigkeit**, es gibt **keinen einzigen
  Rundungsaufruf**. Gerundet wird nur durch das Anzeigeformat (2 Nachkommastellen).
- In den Spalten der Retouren- und Kostenrechnung stehen **fast nur eingefrorene Werte**,
  Formeln nur in den letzten beiden Zeilen (siehe Abschnitt 6). Die Werte sind aber
  durchgehend mit der Formellogik konsistent (Abschnitt 5).

## 2. Die beiden Dateien

| | (1) | (2) |
|---|---|---|
| Zeitraum der Vorgänge | Januar bis August 2026 | Januar bis Oktober 2026 |
| Vorgänge (Zeilen) | rund 25.800 | rund 35.900 |
| Blätter | 9 | 10 (zusätzlich ein zweites Blatt „TOP FLOP“) |
| Spalten im Blatt Vorgänge | 44 benutzt | 45 benutzt (zusätzliche Spalte „ARTKrz“ hinter den Rohdaten, alle späteren Spalten rücken um eine nach rechts) |
| Kanäle | 7 (u. a. eigener Shop, Marktplätze) | zusätzlich zwei neue Kennungen, darunter „B2B“ |
| Parameter (tbl_Kosten), Retouren, SLS-Rechnungen | Überschriften identisch | Überschriften identisch (Formeln und Parameterwerte nicht verglichen) |

(2) ist der **spätere Stand** derselben Arbeitsmappe. Januar bis Juli sind in beiden Dateien
bis auf folgende Unterschiede gleich:

- In einigen Monaten (Februar, Mai, Juni, Juli) ist „EK behalten €“ um wenige Euro anders,
  obwohl Umsatz und Retourenbetrag gleich sind. Das passt zu einem **rückwirkend geänderten
  Einkaufspreis einzelner Artikel** (vermutet, nicht belegt: der Artikelstamm wurde nicht
  verglichen). Der Einkaufspreis gilt in der Excel ohne Gültigkeitsdatum für alle Monate.
  Das spricht für „gültig ab“ in T-046.
- Im Juni hat sich zusätzlich der Retourenbetrag geändert. Vermutlich wurde die Retourenliste
  zwischen den Ständen ergänzt; dann verändern nachträgliche Retouren einen **abgeschlossenen
  Monat** (siehe Abschnitt 4, Periodenzuordnung).
- August unterscheidet sich zwischen (1) und (2) deutlich (mehr Zeilen, andere Summen,
  Retouren und Umsatz geändert). Neuere Monate sind also **nicht abgeschlossen**.
- September und Oktober kommen neu hinzu. Dort steht bei sehr vielen Zeilen das Land
  „unbekannt“ und bei einem Teil kein Marktplatz-Kürzel oder ein neues Kürzel.

Folgerung: Als Referenzmonate eignen sich nur Monate, die in (1) und (2) **ohne
Datenänderung** vorliegen (Abschnitt 8).

## 3. Blätter und Rolle

| Blatt | Rolle | Formeln? |
|---|---|---|
| Vorgänge | Hauptblatt, eine Zeile je Artikelposition eines Belegs. Excel-Tabelle (`Tabelle1`) mit berechneten Spalten | ja, rund 207.000 |
| Retouren | Liste der retournierten Positionen (Beleg, Artikel, Menge, Datum) | nein (Schlüsselspalten als Werte) |
| tbl_SLS Rechnungen | Abrechnung des Versanddienstleisters je Paket (Beleg, Land, Anzahl Artikel, Versandpreis, Gesamt) | ja, 2 Hilfsspalten |
| tbl_Artikeldaten | Artikelstamm mit Einkaufspreis | nein |
| hilfs_tbl | Zuordnungstabelle Vorgangsart zu Kanal und Warengruppen (Stammdaten-Mapping) | nein |
| tbl_Kosten | **Parameter** (Kostensätze) und Prüfwerte | wenige (Prüfsummen) |
| Überblick | Auswertung Kanal mal Land: DB, Belege, DB je Beleg, DB je Artikelzeile | ja, rund 760 |
| TOP FLOP | Auswertung durchschnittlicher DB je Artikel und je Style, aufgeteilt nach Kanal | ja, rund 27.000 |
| PIVOT (ausgeblendet) | Ergebnis einer Pivot-Tabelle, nur Werte | nein |

## 4. Datenfluss und Perioden

1. Die Rohdaten des Hauptblatts (Beleg-, Auftrags-, Artikelnummer, Mengen, Einzelpreis,
   Lieferdatum, Kanal-Kennung, Umsatzsumme je Zeile, Artikelmerkmale) sind **keine Formeln**,
   sie werden von außen eingespielt (vermutlich Export der Warenwirtschaft; die Herkunft ist
   in der Datei nicht vermerkt, in T-002 zu bestätigen).
   Teile davon (Menge, Liefermenge, Einzelpreis) liegen in vielen Zeilen als **Text** statt
   als Zahl vor. Die Rechnung nutzt sie nicht direkt, sondern die Spalten „MENGE_Liefer“ und
   „SUMME“, die durchgehend Zahlen sind.
2. Die Retouren stammen aus einer zweiten Liste (Blatt Retouren). Eine Retoure wird über
   den Schlüssel *Auftragsnummer plus Artikelnummer* der **Ursprungszeile** zugeordnet.
   Das **Retourendatum wird in keiner Formel verwendet**. Eine Retoure mindert daher immer
   den **Monat der Ursprungslieferung**, nicht den Monat der Retoure.
   (Entscheidung zu T-055: Excel verwendet den **Ursprungsmonat**.)
3. Die Versandkosten kommen aus der Abrechnung des Dienstleisters („SLS“), zugeordnet über
   die Belegnummer.
4. Der Einkaufspreis kommt aus dem Artikelstamm, zugeordnet über die ersten 11 Zeichen der
   Artikelnummer (das Merkmal Farbe/Größe wird abgeschnitten).
5. Die Periode einer Zeile ist der Monat der Lieferung. Spalten Monat, Kalenderwoche und Jahr
   sind in den älteren Zeilen **fest eingetragene Zahlen**, in den neuen Zeilen (Datei 2, ab
   Zeile 25830) Formeln aus dem Lieferdatum.
6. **Alte Zeilen eingefroren, neue Zeilen lebendig:** In Datei (2) tragen alle Zeilen ab Zeile
   25830 durchgehend Formeln in allen abgeleiteten Spalten (Kanal und Warengruppen aus der
   Zuordnungstabelle, Umsatz als Einzelpreis mal Liefermenge, Einkaufspreis, Versandkosten,
   Retouren und die ganze Kostenkette). Die Zeilen davor sind Werte. Die Formeln der neuen
   Zeilen kennen **keine Kanalausnahme** beim Rückversand (Abschnitt 9, Punkt 10).

## 5. Rechenkette je Vorgangszeile

Alle Beträge in der Datei werden als **netto** geführt. Die Umsatzsumme je Zeile („SUMME“)
ist ein **Bruttobetrag** und wird mit einem einzigen Umsatzsteuersatz auf netto gerechnet.

| Schritt | Spalte | Logik |
|---|---|---|
| 1 | Menge_Retouren | Retournierte Menge der Position aus der Retourenliste über den Schlüssel, **höchstens die gelieferte Menge** |
| 2 | SUMME RET | Anteil des Zeilenumsatzes, der retourniert wurde: Zeilenumsatz geteilt durch gelieferte Menge mal retournierte Menge |
| 3 | Netto behalten € | (SUMME − SUMME RET) geteilt durch (1 + Umsatzsteuersatz). **Ein Satz für alle Länder und Kanäle** |
| 4 | Provision % | Pauschaler Satz je Kanal aus der Parametertabelle; der eigene Shop hat keine Provision |
| 5 | Provision € | Netto behalten × Provision %. Die Provision wird also vom Erlös **nach** Retoure bemessen, bei einer Retoure entfällt sie anteilig |
| 6 | EK € | Einkaufspreis je Stück aus dem Artikelstamm |
| 7 | EK behalten € | EK € × (gelieferte Menge − retournierte Menge). **Die retournierte Ware wird komplett in den Wareneinsatz zurückgebucht** |
| 8 | Gesamt SLS | Versandkosten je Artikel des Belegs: Gesamtkosten des Pakets geteilt durch die Anzahl Artikel im Paket |
| 9 | SLS Hinversand € | Gesamt SLS × gelieferte Menge. **Nicht** um Retouren gemindert, der Hinversand bleibt. Für die Sonderposition mit der Artikelnummer 1000 ist er 0 |
| 10 | Retoure Bearbeitung € | retournierte Menge × fester Betrag je retourniertem Artikel (Parameter) |
| 11 | Retoure Versand € | Rückversandkosten je Paket nach Land (Parameter) × Anteil der retournierten Menge der Zeile an der retournierten Menge des Belegs. Unbekannte Länder zählen wie das Standardland. **Bis einschließlich April kennt die Excel für Shopify und Avocado Store keinen Rückversand** (Abschnitt 9, Punkt 10) |
| 12 | Retourenkosten € | Bearbeitung + Versand |
| 13 | **DB €** | **Netto behalten − Provision − EK behalten − SLS Hinversand − Retourenkosten** |

**Prüfumfang.** An **allen Zeilen von Datei (1)** wurde gegen die gespeicherten Werte
gerechnet (Differenz höchstens 0,005 €): Schritt 5 (Provision), 7 (Wareneinsatz), 12
(Retourenkosten) und 13 (DB) stimmen in jeder Zeile; Schritt 9 (Hinversand) und Schritt 2
(Retourenanteil) stimmen in jeder Zeile, in der die Eingangswerte als Zahl vorliegen; bei
Schritt 3 ist das Verhältnis aus Bruttoumsatz nach Retoure zu Netto überall dasselbe (ein
einziger Satz); bei Schritt 10 ist der Betrag je retourniertem Artikel in jeder Zeile
derselbe. **Nicht nachgerechnet** sind die Schritte, die an anderen Blättern hängen: 1
(Retourenliste), 6 (Artikelstamm), 8 (SLS-Abrechnung) und 11 (Länderliste). Das ist Teil
des Abgleichs in T-058. Datei (2) wurde auf Monatssummen verglichen, nicht zeilenweise.

**Artikelnummer 1000:** Je Beleg gibt es genau eine solche Zeile. Sie hat Einkaufspreis 0
und keine Hinversandkosten. *Annahme (zu bestätigen in T-002):* Es ist die vom Kunden
bezahlte Versandposition. Sie steht im Erlös und ist damit genau das „Versand im Erlös“ aus
T-054; die tatsächlichen Versandkosten stehen in den Artikelzeilen des Belegs.

*Eigenheit der Excel:* Die Nummer 1000 liegt in den Daten teils als **Text**, teils als **Zahl**
vor. Die Formeln prüfen auf die Zahl 1000 und setzen dann Umsatz und Menge auf 0; bei der
Textform greift die Prüfung nicht, dort steht der Betrag im Erlös und die Liefermenge zählt.
Das hängt vom Einspielen der Daten ab: In Januar und Februar 2026 liegt die Nummer als Zahl vor
(Umsatz 0, Menge 0, auch wenn die WaWi einen Preis führt, z. B. 4,90 bei Shopify), ab März als
Text (Umsatz = Preis × Liefermenge); der Januar/Februar-Fall ist der Fehler.

**Entscheidung (T-134, Johann):** Der Versanderlös (Artikel 1000) zählt **immer** im Umsatz mit, in
jedem Monat, ohne Stichtag. Die WaWi-Vorlage übernimmt Betrag (Einzelpreis × Liefermenge, brutto)
jeder 1000-Zeile; ist der Preis leer, ist der Betrag 0. Die **Menge** der 1000-Zeile ist immer 0: Der
Versand zählt im Umsatz, nicht in der Menge (die Summe der Excel-Spalte MENGE_Liefer führt ihn nicht mit).
Die Zeilenrechnung der Excel nutzt für 1000 weiter die Liefermenge 1 als Teiler; das ändert kein Ergebnis,
solange es keine Retoure auf Artikel 1000 gibt (Abgleich März/April: 0 Abweichungen).
Einkaufspreis und Hinversand (SLS) sind für 1000 immer 0, das Land bleibt leer. Die Plattform bildet
den Zahl-/Text-Unterschied nicht nach.

**Bekannter Excel-Fehler (Januar und Februar 2026):** Dort liegt Artikel 1000 in der Excel als Zahl
statt als Text vor, die Excel setzt Umsatz und Menge der 1000-Zeilen deshalb fälschlich auf 0.
Das ist ein Fehler der Excel, kein Rechenfehler der Plattform. Im Abgleich aus Rohdaten werden diese
Monate mit `versand_als_zahl=True` geführt (Umsatz und Menge der 1000-Zeilen 0, wie die Excel); alle
anderen Zellen werden unverändert auf 0 Abweichungen geprüft. März und April 2026 stimmen aus den
Rohdaten ohne Sonderbehandlung mit 0 Abweichungen.

## 6. Parameter (Blatt tbl_Kosten)

- Fester Betrag je retourniertem Artikel für die Bearbeitung.
- Rückversandkosten je Paket **nach Land** (eine Zeile je Land plus eine Auffangzeile für
  alle anderen Länder, die Excel vermerkt „Annahme: wie Deutschland, bitte prüfen“).
- Provisionssatz **je Kanal**. Die Excel vermerkt selbst, dass die Sätze „vorerst pauschal“
  sind und dass beim Avocado Store der reale Satz abweicht und bei einer Retoure erstattet
  wird. Die Werte sind also **Annahmen**, keine Abrechnungswerte (vgl. Ist-Wert vor Regel in
  T-054).
- Ein **einziger Umsatzsteuersatz** „vorerst überall“, ausdrücklich auch für Österreich,
  Niederlande und Schweiz.
- Prüfwerte (Summen und Zähler), „dürfen weg“.

Die Spaltenüberschrift der Kostensätze sagt, die Spalten in Vorgänge rechneten bei
Änderung automatisch nach. Das stimmt **nur für die letzten beiden Zeilen**, siehe nächster
Abschnitt.

## 7. Auswertungen

- **Überblick:** Kanal (Zeilen) mal Land (Spalten). Je Kombination: Summe DB, Anzahl
  verschiedener Belege, DB je Beleg, Anzahl Artikelzeilen (ohne Artikelnummer 1000) und DB je
  Artikelzeile. Summen- und Quotenzeilen. Nutzt moderne Matrixfunktionen (Eindeutigkeit,
  Filter), also Excel 365.
- **TOP FLOP:** Durchschnittlicher DB je Zeile, je Artikel und je Style, gesamt und je Kanal.
  Es ist ein **Durchschnitt über Zeilen**, nicht über Stückzahlen.
- **tbl_Kosten, Prüfwerte:** Summen der wichtigsten Spalten (Umsatz, Retoure, Provision,
  Netto, Wareneinsatz, Hinversand, Retourenkosten, DB) als Kontrolle.

## 8. Rundung und Genauigkeit (T-051)

- Die Einstellung „Genauigkeit wie angezeigt“ ist **aus**. Es wird mit voller
  Genauigkeit gerechnet.
- Es gibt **keinen Aufruf** von Rundungsfunktionen. Zwischenwerte (z. B. Netto durch (1 + Steuersatz),
  Provision, Anteile des Rückversands) sind **ungerundete Gleitkommazahlen**. Summen haben
  die typischen Gleitkommaspuren (Nachkommastellen weit hinter dem Cent).
- Gerundet wird nur im Anzeigeformat auf 2 Stellen. Der Rundungszeitpunkt ist damit:
  **nie je Zeile, nur beim Ausweis auf die Summe**. Das entspricht der Regel „ungerundet
  rechnen, nur beim Ausweis runden“.
- Folge für die Abnahme (T-058): Die Plattform muss **ungerundet in Decimal** rechnen und
  **erst die ausgewiesene Summe** auf den Cent runden. Die Excel-Summen sind dagegen
  Gleitkommawerte. Abweichungen von einem Cent sind möglich und im Abgleich einzeln zu
  klären. Der Test sollte die Excel-Summe auf 2 Stellen runden und mit der Plattform
  vergleichen.

## 9. Auffälligkeiten und Risiken

1. **Eingefrorene Werte statt Formeln.** In den Spalten Retoure Bearbeitung, Retoure
   Versand, Provision %, Provision €, Netto behalten, SLS Hinversand und Retourenkosten
   stehen nur in den **letzten beiden Zeilen** Formeln, in allen anderen Zeilen Werte. Auch
   die Schlüsselspalten der Retourenliste sind Werte. Wer die Kostensätze ändert, ändert
   also **nicht** die vergangenen Zeilen, trotz gegenteiliger Spaltenüberschrift. Die
   Plattform muss die Formeln aus den letzten Zeilen als Soll nehmen. Dass die Werte genau
   so entstanden sind, bestätigen die Konsistenzprüfungen aus Abschnitt 5.
2. **Kein Gültigkeitsdatum** für Einkaufspreis, Kostensätze und Provisionssätze (siehe
   Abschnitt 2, rückwirkende EK-Änderung).
3. **Ein Umsatzsteuersatz** für alle Länder, bewusst vereinfacht.
4. **Land „unbekannt“**: Es wird wie das Standardland behandelt, bei sehr vielen Zeilen in
   den neueren Monaten.
5. **Fehlerzellen:** eine Zelle mit `#WERT!` in den SLS-Rechnungen; im Blatt TOP FLOP
   enthalten rund 2.500 Zellen eine **kaputte Formel** (Spalte „Spalte3“, sie zählt nichts
   und liefert nur Fehler).
6. **Kopierfehler in der Auswertung:** Im Blatt TOP FLOP trägt die letzte Spalte der
   Style-Tabelle die Überschrift BOL, rechnet aber mit dem Kanal GAL (gleiche Formel wie die
   Spalte davor).
7. **Kleine Formelabweichung:** In der Spalte Land haben 22 Zeilen am Anfang eine leicht
   andere Formel (mit Fehlerabfang) als der Rest.
8. **Text statt Zahl** in den Rohspalten Menge, Liefermenge, Einzelpreis (siehe Abschnitt 4).
9. **Retouren nach dem Monatsende** verändern abgeschlossene Monate (Ursprungsmonat-Regel).
10. **Regeländerung im Mai:** Für Shopify und Avocado Store enthalten die gespeicherten
    Werte bis einschließlich April **keinen Rückversand**, ab Mai (bei Shopify Mitte Mai)
    für alle Retourenzeilen. Die Marktplätze mit Rückversand haben ihn durchgehend. Die
    eingefrorenen Werte der früheren Monate stammen also aus einer älteren Logik als die
    Formel der letzten Zeilen. Das passt zu „gültig ab“: Der Rückversand je Kanal ist ein
    Parameter mit Gültigkeitsdatum. Die Plattform bildet das als Parameter „Kanäle ohne
    Rückversand“ ab (`Parameter.ohne_rueckversand`).
11. **Veraltete Zeilen:** Je Monat gibt es vereinzelt Zeilen, in denen die Retourenmenge
    aktualisiert wurde, die eingefrorenen Kostenspalten aber nicht neu gerechnet wurden. Die
    Excel ist dort in sich widersprüchlich (Retoure vorhanden, aber Netto oder Retourenkosten
    wie ohne Retoure). Gefunden in Juni und Juli (je eine Zeile), nicht in Januar, März und
    April.
12. **Rundungsgrenzfälle:** Auf Artikelebene liegt die Summe einzelner Artikel genau auf einem
    halben Cent. Die Excel rechnet mit Gleitkomma und liegt knapp darunter, die Plattform mit
    Decimal exakt darauf und rundet weg von der Null. Folge: ein Cent Unterschied bei einzelnen
    Artikeln, **nie** in den Summen je Gesamt, Kanal und Land (Abschnitt 12).

## 10. Folgen für die Aufgaben

| Aufgabe | Folge |
|---|---|
| T-002 | Fachliche Regeln aus Abschnitt 4 und 5, Entscheidungen und offene Fragen siehe unten |
| T-051 | Rundungszeitpunkt: ungerundet rechnen, nur die ausgewiesene Summe runden |
| T-053 | Bruttoumsatz wird mit einem einzigen Satz auf netto gerechnet |
| T-054 | Retoure mindert Erlös, Provision entfällt anteilig, Hinversand bleibt, Ware geht in den Wareneinsatz zurück, Retourenkosten kommen dazu (alles aus der Excel bestätigt) |
| T-055 | Retoure zählt im **Ursprungsmonat** (`Regel.URSPRUNGSMONAT` in `calc/periodenzuordnung.py`), nicht im Buchungsmonat |
| T-046 | Einkaufspreis, Kostensätze und Provisionssätze brauchen „gültig ab“ |
| T-047/T-048 | In dieser Datei gibt es nur eine DB-Stufe. Mehrere Stufen und Fixkosten sind neu |
| T-058 | Referenzmonate siehe unten, Vergleich auf zwei Stellen gerundete Summen |

### Entscheidungen zu T-002 (Leitlinie: „1:1 wie die Excel, einfach“)

Quelle: `docs/entscheidungen.md` im Aufgaben-Repo, Stand der Rückmeldung des Task Managers.

| Frage | Entscheidung |
|---|---|
| Provision | pauschal je Kanal wie in der Excel; Ist-Werte aus der Abrechnung sind kein Teil des ersten Stands |
| Umsatzsteuer | ein Satz für alle Länder |
| Unbekanntes Land | wie Deutschland |
| Gültigkeit von Kostensätzen und Einkaufspreisen | ab jetzt mit „gültig ab“, alte Monate bleiben unverändert (anders als die Excel, die rückwirkend neu rechnet) |
| Spätere Retoure | zählt im Ursprungsmonat bis zum Abschluss des Monats, danach nur über „Wiederöffnen“ |
| Rundung | ungerundet rechnen, erst die ausgewiesene Summe auf den Cent |
| Shopify | bleibt als Kanal in den Daten, ohne Schnittstelle |
| Referenzmonate | Januar, März, April 2026 |

### Entscheidungen zu T-054 (Retouren, Rabatte, Versand, Provisionen)

| Punkt | Entscheidung und Ort |
|---|---|
| Vollretoure | Erlös 0 €, Gebühren und Versand der Ursprungsbestellung bleiben, DB der Bestellstufe negativ (`calc/bestellung.py`, `test_vollstaendig_erstattete_bestellung_hat_null_erloes_und_negativen_db`) |
| Rabatt | Erlösminderung vor DB I, getrennt sichtbar (`Ergebnis`, `test_rabatt_mindert_den_erloes_vor_db_und_bleibt_sichtbar`). Die Excel-Daten haben keinen Rabattposten; die Excel-Kette in `calc/vorgang.py` kennt ihn nicht |
| Versand | Vom Kunden gezahlter Versand steht im Erlös, tatsächliche Versandkosten als Kosten, getrennt über `versand_saldo` (Annahme zur Artikelnummer 1000 siehe oben) |
| Bemessung der Provision | Wie die Excel: vom Erlös **nach** Retoure, die Provision entfällt anteilig (`calc/vorgang.py`). Das allgemeine Bestellmodell `calc/bestellung.py` bemisst vor der Retoure; es wird für die Auswertung nicht verwendet, die Excel-Kette gilt |
| Rückbuchung der Ware | Zurückgesandte Ware geht komplett in den Wareneinsatz zurück (wie die Excel) |
| Ist oder Regel | Die Fähigkeit „Ist-Wert vor Regel“ gibt es (`calc/bestellung.py`). Beschluss T-099: Die Provisionsabrechnung wird importiert und je Monat und Bestellung gegen die Pauschale gehalten (`/provision/abgleich/`); **DB I rechnet weiter mit der Pauschale**, es gibt keine automatische Umstellung. Ein Monat ohne Abrechnung ist als „geschätzt“ markiert |
| Abweichung zur Excel | Gültigkeit von Sätzen und Preisen („gültig ab“) statt rückwirkend neu rechnen; Rückversand je Kanal als Parameter mit Gültigkeit (Abschnitt 9, Punkt 10); Rundung nach Abschnitt 12 |

### Noch offen (gehen an Johann)

1. Ist die Artikelnummer 1000 die vom Kunden bezahlte Versandposition? **Bis zur Antwort
   gilt dies als Annahme** (Abschnitt 5).
2. Fehlen Kosten, die in der Excel nicht vorkommen (Werbung, Fixkosten, Verpackung,
   Zahlungsgebühren des eigenen Shops)? Sie gibt es in der Datei nicht.

## 11. Referenzmonate (für T-003/T-058)

Entschieden sind **Januar, März und April 2026**.

Kriterien: Der Monat ist in beiden Dateien **unverändert**, enthält mehrere Kanäle und
bei Bedarf eine Teilretoure sowie Zeilen mit unbekanntem Land, und er ist groß genug für eine
aussagekräftige Auswertung.

- **Januar:** kleinster Monat, mit der Hand prüfbar, eine Teilretoure.
- **März:** größter Monat, alle sechs Hauptkanäle, eine Teilretoure, die meisten Zeilen mit
  unbekanntem Land unter den unveränderten Monaten.
- **April:** in beiden Dateien identisch, keine Besonderheit, der „Normalfall“.

Juni und Juli sind als Referenz **bewusst weggelassen** (Entscheidung): Sie enthalten je eine
in sich widersprüchliche Excel-Zeile (Abschnitt 9, Punkt 11), also **Fehler der Excel**, nicht
der Plattform. Das ist eine Information an Johann; die Zeilen sind im Abgleichsbericht mit
Excel-Zeile und Differenz genannt.

Nicht geeignet: **Februar, Mai, Juni, Juli** (Wareneinsatz zwischen den Ständen geändert, im
Juni zusätzlich die Retouren), **August** (in beiden Dateien unterschiedlich) und
**September/Oktober** (nicht abgeschlossen, sehr viele unbekannte Länder).

## 12. Ergebnis des Abgleichs (Stand der Plattform-Kette)

Der Abgleich (`calc/abgleich_vorgaenge.py`, Referenzmonate lokal unter `data/referenz/` über
`REFERENZ_DIR`) rechnet jede Vorgangszeile mit `calc/vorgang.py` nach und vergleicht Zeilen
(Toleranz nur für Gleitkommaspuren) und Summen (centgenau) mit den gespeicherten Excel-Werten.
Die Referenzdaten erzeugt `scripts/referenz_extrahieren.py`; Belegnummern werden gehasht,
Kunden- und Auftragsnummern nicht übernommen.

| Monat | Zeilenwerte | Summen | Grenzfälle |
|---|---|---|---|
| Januar, März, April 2026 (Datei 1) | alle gleich | alle gleich (Gesamt, Kanal, Land, Artikel) | 1, 13 und 7 Artikel mit einem Cent (Rundungsgrenzfall) |
| Juni, Juli 2026 (Datei 2), nicht als Referenz | je 1 veraltete Excel-Zeile (Excel-Fehler) | dadurch Differenz in Gesamt, Kanal, Land und einem Artikel | 12 und 4 Artikel mit einem Cent |
| Mai 2026 | Regelwechsel mitten im Monat | nicht als Referenz geeignet | |

Für Januar, März und April sind die Kanäle Shopify und Avocado Store als „ohne Rückversand“
hinterlegt (Beobachtung aus der Excel, von Johann zu bestätigen). Ohne diesen Parameter
weichen je Monat einige hundert Zeilen ab, jeweils nur bei den Retourenkosten.

Nicht nachgerechnet bleiben die Schritte, die an anderen Blättern hängen (Retourenliste,
Artikelstamm, SLS-Abrechnung, Länderliste): Der Abgleich verwendet dafür die gespeicherten
Zwischenwerte der Excel (Menge_Retouren, EK, Versandkosten je Artikel, Land) als Eingabe.
