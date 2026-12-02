"""Spaltenzuordnung für Ads-Berichte (T-110): Zielfelder und Synonyme."""

from apps.imports.spalten import schlage_zuordnung_vor

ADS_FELDER = (
    "datum",
    "plattform",
    "konto",
    "kampagne",
    "item_id",
    "sku",
    "sku_liste",
    "klicks",
    "impressionen",
    "conversion_wert",
    "plattform_umsatz",
    "plattform_roas",
    "kosten",
)
PFLICHTFELDER = ("datum", "plattform", "kampagne", "kosten")

ADS_SYNONYME = {
    "datum": (
        "datum",
        "tag",
        "day",
        "date",
        "berichtsdatum",
        "kostendatum",
        "reportdate",
        "monat",
        "month",
    ),
    "plattform": (
        "plattform",
        "platform",
        "werbenetzwerk",
        "netzwerk",
        "quelle",
        "source",
    ),
    "konto": (
        "konto",
        "kontoname",
        "kontonummer",
        "account",
        "accountname",
        "accountid",
        "kundennummer",
    ),
    "kampagne": ("kampagne", "kampagnenname", "campaign", "campaignname"),
    "item_id": (
        "itemid",
        "item",
        "produktid",
        "productid",
        "artikelid",
        "offerid",
        "angebotsid",
        "asin",
        "plattformid",
    ),
    "sku": ("sku", "artikelnummer", "artikelnr", "artikelnummersku"),
    "sku_liste": ("skus", "skuliste", "skuslist", "artikelskus"),
    "klicks": ("klicks", "clicks"),
    "impressionen": ("impressionen", "impressions", "impr", "einblendungen"),
    "conversion_wert": (
        "conversionwert",
        "conversionswert",
        "conversionvalue",
        "convvalue",
        "conversionsvalue",
        "umsatzausconversions",
    ),
    "plattform_umsatz": ("plattformumsatz", "umsatzlautplattform", "adgmv"),
    "plattform_roas": ("plattformroas", "roaslautplattform"),
    "kosten": (
        "kosten",
        "cost",
        "costs",
        "spend",
        "ausgaben",
        "werbekosten",
        "amountspent",
        "kostennetto",
        "nettokosten",
    ),
}


def schlage_ads_zuordnung_vor(spaltennamen):
    return schlage_zuordnung_vor(spaltennamen, ADS_FELDER, ADS_SYNONYME)
