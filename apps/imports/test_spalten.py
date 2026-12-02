from django.test import SimpleTestCase

from .spalten import (
    Vorlage,
    erkenne_vorlage,
    normalisiere,
    schlage_zuordnung_vor,
    signatur,
    uebertrage_zuordnung,
    unzugeordnete_spalten,
)

AVOCADO = [
    "Bestellnummer",
    "Bestelldatum",
    "Artikelnummer",
    "Nettoumsatz",
    "MwSt-Satz",
    "Anzahl",
    "Bemerkung",
]


class Vorschlag(SimpleTestCase):
    def test_normalisierung(self):
        self.assertEqual(normalisiere(" Größe (cm) "), "groessecm")
        self.assertEqual(normalisiere("MwSt-Satz"), "mwstsatz")

    def test_vorschlag_anhand_der_spaltennamen(self):
        z = schlage_zuordnung_vor(AVOCADO)
        self.assertEqual(
            z,
            {
                "bestellnummer": "Bestellnummer",
                "belegzeit": "Bestelldatum",
                "artikel": "Artikelnummer",
                "betrag": "Nettoumsatz",
                "steuersatz": "MwSt-Satz",
                "menge": "Anzahl",
            },
        )
        self.assertEqual(unzugeordnete_spalten(AVOCADO, z), ["Bemerkung"])

    def test_schreibweise_egal(self):
        z = schlage_zuordnung_vor(["BESTELLNUMMER", "datum", "SKU", "Umsatz"])
        self.assertEqual(z["bestellnummer"], "BESTELLNUMMER")
        self.assertEqual(z["artikel"], "SKU")

    def test_spalte_wird_nur_einmal_vergeben(self):
        z = schlage_zuordnung_vor(["Datum", "Betrag"])
        self.assertEqual(len(set(z.values())), len(z))

    def test_zuordnung_ist_aenderbar(self):
        z = schlage_zuordnung_vor(AVOCADO)
        z["betrag"] = "Anzahl"  # Nutzer korrigiert
        self.assertEqual(z["betrag"], "Anzahl")

    def test_unbekannte_spalten_bleiben_unzugeordnet(self):
        self.assertEqual(schlage_zuordnung_vor(["Foo", "Bar"]), {})


class Vorlagen(SimpleTestCase):
    def test_zweiter_upload_wird_ohne_neue_zuordnung_erkannt(self):
        z = schlage_zuordnung_vor(AVOCADO)
        vorlage = Vorlage.erstelle("Avocado Store", AVOCADO, z)
        zweiter_upload = [
            "anzahl",
            "Bemerkung",
            "Nettoumsatz",
            "Artikelnummer",
            "Bestelldatum",
            "Bestellnummer",
            "MwSt-Satz",
        ]
        gefunden = erkenne_vorlage(zweiter_upload, [vorlage])
        self.assertEqual(gefunden, vorlage)
        self.assertEqual(
            uebertrage_zuordnung(gefunden, zweiter_upload)["menge"], "anzahl"
        )

    def test_andere_struktur_wird_nicht_erkannt(self):
        z = schlage_zuordnung_vor(AVOCADO)
        vorlage = Vorlage.erstelle("Avocado Store", AVOCADO, z)
        self.assertIsNone(erkenne_vorlage(AVOCADO + ["Neu"], [vorlage]))
        self.assertIsNone(erkenne_vorlage(AVOCADO[:-1], [vorlage]))

    def test_quelle_schraenkt_ein(self):
        z = schlage_zuordnung_vor(AVOCADO)
        vorlage = Vorlage.erstelle("Avocado Store", AVOCADO, z)
        self.assertIsNone(erkenne_vorlage(AVOCADO, [vorlage], quelle="TB.One"))
        self.assertEqual(
            erkenne_vorlage(AVOCADO, [vorlage], quelle="Avocado Store"), vorlage
        )

    def test_signatur_ignoriert_reihenfolge(self):
        self.assertEqual(signatur(["B", "a"]), signatur(["A", "b"]))
