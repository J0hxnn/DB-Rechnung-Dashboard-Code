"""Standardabgrenzung der DB-Stufen (T-108).

DB1 ist der Deckungsbeitrag der Excel RETOUREN_OVERVIEW je Artikelposition (Netto behalten
abzüglich Wareneinsatz, Provision, Hinversand und Retourenkosten, siehe docs/rechenlogik.md).
DB2 ist DB1 nach Abzug der Ads und heißt in der Oberfläche „DB2 (nach Ads)“.

Die Stufen sind Konfiguration in der Datenbank (T-047); diese Datei ist nur die Vorlage, aus
der `manage.py stufen_anlegen` sie anlegt. Jede Kostenart trägt die Antwort auf die Prüffrage
„Fällt die Kostenart weg, wenn das Bezugsobjekt wegfällt?“ (calc/stufen.py, T-048).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class StandardStufe:
    name: str
    reihenfolge: int
    bezugsobjekt: str


@dataclass(frozen=True)
class StandardKostenart:
    name: str
    stufe: str
    begruendung: str


DB1 = "DB1"
DB2 = "DB2 (nach Ads)"

STANDARD_STUFEN = (
    StandardStufe(DB1, 1, "artikel"),
    StandardStufe(DB2, 2, "artikel"),
)

STANDARD_KOSTENARTEN = (
    StandardKostenart(
        "Wareneinsatz",
        DB1,
        "Fällt weg, wenn die Artikelposition wegfällt: Einkaufspreis mal behaltene Menge.",
    ),
    StandardKostenart(
        "Provision",
        DB1,
        "Fällt mit der Artikelposition weg: Satz des Kanals auf den Erlös nach Retoure.",
    ),
    StandardKostenart(
        "Hinversand",
        DB1,
        "Entsteht mit der Lieferung der Artikelposition: Versandkosten je Artikel des Belegs.",
    ),
    StandardKostenart(
        "Retoure Bearbeitung",
        DB1,
        "Fällt weg, wenn der Artikel nicht retourniert wird: fester Betrag je retourniertem Artikel.",
    ),
    StandardKostenart(
        "Retoure Versand",
        DB1,
        "Entsteht nur durch die Retoure der Artikelposition: Rückversand anteilig nach Retourenmenge.",
    ),
    StandardKostenart(
        "Ads direkt",
        DB2,
        "Fällt weg, wenn der Artikel nicht beworben wird: Ads, die über die Produkt-ID dem Artikel zugeordnet sind.",
    ),
    StandardKostenart(
        "Ads geschlüsselt",
        DB2,
        "Fällt weg, wenn die Kampagne entfällt: Ads ohne Produkt-ID, nach Verteilschlüssel auf Artikel verteilt.",
    ),
)
