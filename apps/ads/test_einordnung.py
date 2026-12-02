"""Eine Einordnung für Ads-Kosten (T-115, T-117): Abstimmung und Rechenkern nutzen dieselbe Regel."""

from datetime import date
from decimal import Decimal

from django.test import TestCase

from apps.ads.abstimmung import buchungen_der_periode
from apps.ads.models import (
    AdsKostensatz,
    FirmenebenenBuchung,
    ItemZuordnung,
    Kampagnenzuordnung,
)
from apps.ads.rechnung import ausgaben_der_periode, einordne_saetze
from apps.imports.models import Artikel, Artikelgruppe, Import, Kanal, Periode
from calc.ads_verteilung import Topf

D = Decimal
P, K = "Google", "k-1"


class EinordnungTest(TestCase):
    def setUp(self) -> None:
        self.periode = Periode.objects.create(
            jahr=2026, monat=3, beginn=date(2026, 3, 1), ende=date(2026, 3, 31)
        )
        self.kanal = Kanal.objects.create(name="Shop A")
        self.gruppe = Artikelgruppe.objects.create(name="Pflege")
        self.a1 = Artikel.objects.create(artikelnummer="A-1", bezeichnung="Seife")
        self.a2 = Artikel.objects.create(artikelnummer="A-2", bezeichnung="Kerze")
        self.lauf = Import.objects.create(
            periode=self.periode,
            kanal=self.kanal,
            quelle="ads",
            status=Import.Status.UEBERNOMMEN,
        )
        self.nr = 0

    def satz(
        self,
        kosten="10.00",
        *,
        kampagne="c",
        item_id="",
        datum=date(2026, 3, 10),
        lauf=None,
    ):
        self.nr += 1
        return AdsKostensatz.objects.create(
            datum=datum,
            plattform=P,
            konto=K,
            kampagne=kampagne,
            item_id=item_id,
            klicks=5,
            impressionen=50,
            kosten_netto=D(kosten),
            import_lauf=lauf or self.lauf,
            zeile_nr=self.nr,
        )

    def zuordnung(self, kampagne="c", gueltig_ab=date(2026, 1, 1), **topf):
        return Kampagnenzuordnung.objects.create(
            plattform=P, konto=K, kampagne=kampagne, gueltig_ab=gueltig_ab, **topf
        )

    def art_ziel(self):
        return [(e.art, e.ziel) for e in einordne_saetze(self.periode)]

    def test_item_id_ist_direkt_mit_artikelnummer_als_ziel(self):
        ItemZuordnung.objects.create(plattform=P, item_id="X1", artikel=self.a1)
        self.satz(item_id="X1")
        (e,) = einordne_saetze(self.periode)
        self.assertEqual(
            (e.art, e.ziel, e.artikel_id, e.topf), ("direkt", "A-1", self.a1.pk, None)
        )

    def test_item_id_hat_vorrang_vor_der_kampagne(self):
        ItemZuordnung.objects.create(plattform=P, item_id="X1", artikel=self.a1)
        self.zuordnung(kanal=self.kanal)
        self.satz(item_id="X1")
        self.assertEqual(self.art_ziel(), [("direkt", "A-1")])

    def test_unbekannte_item_id_faellt_auf_die_kampagne_zurueck(self):
        self.zuordnung(kanal=self.kanal)
        self.satz(item_id="unbekannt")
        self.assertEqual(self.art_ziel(), [("geschluesselt", "Shop A")])

    def test_kampagne_auf_produkt_ist_direkt(self):
        self.zuordnung(artikel=self.a2)
        self.satz()
        (e,) = einordne_saetze(self.periode)
        self.assertEqual((e.art, e.ziel, e.artikel_id), ("direkt", "A-2", self.a2.pk))

    def test_kampagne_auf_kanal_und_gruppe_ist_geschluesselt(self):
        self.zuordnung(kampagne="kanal", kanal=self.kanal)
        self.zuordnung(kampagne="gruppe", artikelgruppe=self.gruppe)
        self.satz(kampagne="kanal")
        self.satz(kampagne="gruppe")
        e = einordne_saetze(self.periode)
        self.assertEqual(
            [(x.art, x.ziel) for x in e],
            [("geschluesselt", "Shop A"), ("geschluesselt", "Pflege")],
        )
        self.assertEqual(
            [x.topf for x in e], [Topf("kanal", "Shop A"), Topf("gruppe", "Pflege")]
        )

    def test_zuordnung_gilt_ab_datum(self):
        self.zuordnung(artikel=self.a1)
        self.zuordnung(gueltig_ab=date(2026, 3, 15), artikel=self.a2)
        self.satz(datum=date(2026, 3, 10))
        self.satz(datum=date(2026, 3, 20))
        self.assertEqual(self.art_ziel(), [("direkt", "A-1"), ("direkt", "A-2")])

    def test_firmenebenenbuchung_ist_firma_sonst_nicht_zugeordnet(self):
        self.satz(kampagne="bewusst")
        self.satz(kampagne="offen")
        FirmenebenenBuchung.objects.create(
            periode=self.periode,
            plattform=P,
            konto=K,
            kampagne="bewusst",
            begruendung="Marke",
        )
        self.assertEqual(
            self.art_ziel(),
            [("firma", "Firmenebene"), ("nicht_zugeordnet", "Google/offen")],
        )

    def test_firmenebenenbuchung_gilt_nur_fuer_ihre_periode(self):
        andere = Periode.objects.create(
            jahr=2026, monat=4, beginn=date(2026, 4, 1), ende=date(2026, 4, 30)
        )
        FirmenebenenBuchung.objects.create(
            periode=andere, plattform=P, konto=K, kampagne="c", begruendung="x"
        )
        self.satz()
        self.assertEqual(self.art_ziel(), [("nicht_zugeordnet", "Google/c")])

    def test_zuordnung_vor_firmenebene(self):
        self.zuordnung(kanal=self.kanal)
        FirmenebenenBuchung.objects.create(
            periode=self.periode, plattform=P, konto=K, kampagne="c", begruendung="x"
        )
        self.satz()
        self.assertEqual(self.art_ziel(), [("geschluesselt", "Shop A")])

    def test_nur_periode_und_uebernommene_importe(self):
        self.satz(datum=date(2026, 4, 1))
        self.satz(datum=date(2026, 2, 28))
        alt = Import.objects.create(
            periode=self.periode,
            kanal=self.kanal,
            quelle="alt",
            status=Import.Status.ZURUECKGENOMMEN,
        )
        self.satz(lauf=alt)
        self.satz()
        self.assertEqual(len(einordne_saetze(self.periode)), 1)

    def test_abstimmung_und_rechenkern_sehen_dieselbe_einordnung(self):
        ItemZuordnung.objects.create(plattform=P, item_id="X1", artikel=self.a1)
        self.zuordnung(kampagne="topf", kanal=self.kanal)
        FirmenebenenBuchung.objects.create(
            periode=self.periode,
            plattform=P,
            konto=K,
            kampagne="firma",
            begruendung="x",
        )
        self.satz("1.00", item_id="X1")
        self.satz("2.00", kampagne="topf")
        self.satz("3.00", kampagne="firma")
        self.satz("4.00", kampagne="offen")
        _, buchungen = buchungen_der_periode(self.periode)
        self.assertEqual(
            sorted((b.art, b.ziel) for b in buchungen),
            [
                ("direkt", "A-1"),
                ("firma", "Firmenebene"),
                ("geschluesselt", "Shop A"),
                ("nicht_zugeordnet", "Google/offen"),
            ],
        )
        ads = ausgaben_der_periode(self.periode)
        self.assertEqual(
            [(a.artikel, a.topf, a.betrag) for a in ads.ausgaben],
            [
                (str(self.a1.pk), None, D("1.00")),
                (None, Topf("kanal", "Shop A"), D("2.00")),
                (None, None, D("3.00")),  # bewusst Firmenebene
                (None, None, D("4.00")),  # nicht zugeordnet: bleibt in DB2 sichtbar
            ],
        )
        self.assertEqual(
            sum(b.betrag for b in buchungen), sum(a.betrag for a in ads.ausgaben)
        )
