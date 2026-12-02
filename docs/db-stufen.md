# DB-Stufen: Abgrenzung von DB1 und DB2 (nach Ads) (T-108)

Leitlinie: **1:1 wie die Excel, einfach.** Quelle der Abgrenzung ist die Analyse der Excel
RETOUREN_OVERVIEW (`docs/rechenlogik.md`); DB1 ist dort der Deckungsbeitrag je Artikelposition.

## Stufen

| Stufe | Reihenfolge | Bezugsobjekt | Rechnung |
|---|---|---|---|
| **DB1** | 1 | Artikel (Position) | Netto behalten − Wareneinsatz − Provision − Hinversand − Retourenkosten |
| **DB2 (nach Ads)** | 2 | Artikel | DB1 − Ads direkt − Ads geschlüsselt |

In der Oberfläche heißt die zweite Stufe immer **„DB2 (nach Ads)“**. Die Seite
`/auswertung/stufen/` zeigt je Stufe die enthaltenen Kostenarten mit Begründung.

## Kostenarten je Stufe

| Kostenart | Stufe | Prüffrage „Fällt sie weg, wenn das Bezugsobjekt wegfällt?“ |
|---|---|---|
| Wareneinsatz | DB1 | ja: Einkaufspreis mal behaltene Menge |
| Provision | DB1 | ja: Satz des Kanals auf den Erlös nach Retoure |
| Hinversand | DB1 | ja: Versandkosten je Artikel des Belegs |
| Retoure Bearbeitung | DB1 | ja: je retourniertem Artikel |
| Retoure Versand | DB1 | ja: entsteht nur durch die Retoure, anteilig nach Retourenmenge |
| Ads direkt | DB2 (nach Ads) | ja: über die Produkt-ID dem Artikel zugeordnet |
| Ads geschlüsselt | DB2 (nach Ads) | ja: nach Verteilschlüssel auf Artikel verteilt (T-113) |

Der Erlös (Netto behalten) ist keine Kostenart. Fixkosten gibt es in der Excel nicht; sie
gehören nicht zu DB1 oder DB2, sondern in eine spätere Stufe unterhalb von DB2.

## Technik

- Die Stufen sind Konfiguration in der Datenbank (T-047). Die Standardabgrenzung steht in
  `apps/imports/stufen_standard.py`; `manage.py stufen_anlegen` legt sie idempotent an.
  Vorhandenes wird nicht überschrieben, abweichende Zuordnungen brechen mit Meldung ab.
- Nach dem ersten Start oder einer neuen Datenbank einmal `manage.py stufen_anlegen` ausführen.
- Eine Kostenart ohne Stufe blockiert die Berechnung der Periode (T-048).
