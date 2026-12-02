"""Spaltenzuordnung für SLS-Rechnungen (T-133): Zielfelder und Synonyme (Blatt tbl_SLS Rechnungen)."""

from apps.imports.spalten import schlage_zuordnung_vor

SLS_FELDER = (
    "historydatum",
    "belegnummer",
    "auftragsnummer",
    "land",
    "versandart",
    "gewicht",
    "paketnummer",
    "anzahl_artikel",
    "pick",
    "pack",
    "pack_weitere",
    "versandpreis",
    "gesamt",
)
PFLICHTFELDER = (
    "historydatum",
    "belegnummer",
    "auftragsnummer",
    "land",
    "anzahl_artikel",
    "gesamt",
)
BETRAGSFELDER = ("pick", "pack", "pack_weitere", "versandpreis")

SLS_SYNONYME = {
    "historydatum": ("historydatum", "datum", "rechnungsdatum", "versanddatum"),
    "belegnummer": ("belegnummer", "belegnr", "beleg"),
    "auftragsnummer": ("auftragsnummer", "auftragsnr", "auftrag"),
    "land": ("laenderbezeichnung", "land", "laendername", "country"),
    "versandart": ("versandart", "versandmethode", "service"),
    "gewicht": ("gewicht", "weight", "gewichtkg"),
    "paketnummer": ("paketnummer", "paketnr", "sendungsnummer", "trackingnummer"),
    "anzahl_artikel": ("anzart", "anzahlartikel", "anzartikel", "artikelanzahl"),
    "pick": ("pick",),
    "pack": ("pack",),
    "pack_weitere": ("packweitereart", "packweitereartikel", "packweitere"),
    "versandpreis": ("versandpreis", "porto"),
    "gesamt": ("gesamt", "gesamtbetrag", "gesamtkosten", "summe"),
}


def schlage_sls_zuordnung_vor(spaltennamen):
    return schlage_zuordnung_vor(spaltennamen, SLS_FELDER, SLS_SYNONYME)
