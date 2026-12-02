"""Abstimmung der Ads-Verteilung je Periode (T-115) und Haken am Monatsabschluss.

Ordnet jeden Kostensatz der Periode (nach Kostendatum, nur übernommene Importe) einer Art zu:
- direkt: Item-ID ist einem Artikel zugeordnet (T-111) oder die Kampagne gehört zu einem Produkt,
- geschluesselt: Kampagne gehört zu einem Kanal oder einer Produktgruppe (T-112); die Verteilung auf
  die Produkte rechnet calc/ads_verteilung.py centgenau (T-113, T-114),
- firma: Kampagne ist in dieser Periode bewusst auf Firmenebene gebucht (`FirmenebenenBuchung`),
- nicht_zugeordnet: nichts davon.
Die Abstimmung selbst (Summen, jeder Satz genau einmal, nichts nicht zugeordnet) steht in
calc/ads_abstimmung.py. Der Monatsabschluss meldet sich über `abschlusspruefung` an (apps.py).
"""

from decimal import Decimal

from apps.imports.models import Artikel, Import, Periode
from calc.ads_abstimmung import AdsAbstimmung, AdsBuchung, stimme_ab

from .models import AdsKostensatz, FirmenebenenBuchung, ItemZuordnung
from .zuordnung import zuordnung_fuer


def _saetze(periode: Periode):
    return AdsKostensatz.objects.filter(
        datum__gte=periode.beginn,
        datum__lte=periode.ende,
        import_lauf__status=Import.Status.UEBERNOMMEN,
    )


def buchungen_der_periode(
    periode: Periode,
) -> tuple[dict[str, Decimal], list[AdsBuchung]]:
    """Kostensätze (id -> netto) und ihre Zuordnung als Buchungen."""
    firma = {
        (f.plattform, f.konto, f.kampagne)
        for f in FirmenebenenBuchung.objects.filter(periode=periode)
    }
    items = {
        (z.plattform, z.item_id): z.artikel.artikelnummer
        for z in ItemZuordnung.objects.select_related("artikel")
    }
    saetze: dict[str, Decimal] = {}
    buchungen: list[AdsBuchung] = []
    for s in _saetze(periode):
        sid = str(s.pk)
        saetze[sid] = s.kosten_netto
        if s.item_id and (s.plattform, s.item_id) in items:
            art, ziel = "direkt", items[(s.plattform, s.item_id)]
        elif z := zuordnung_fuer(s.plattform, s.konto, s.kampagne, s.datum):
            topf = z.topf
            if isinstance(topf, Artikel):
                art, ziel = "direkt", topf.artikelnummer
            else:
                art, ziel = "geschluesselt", str(topf)
        elif (s.plattform, s.konto, s.kampagne) in firma:
            art, ziel = "firma", "Firmenebene"
        else:
            art, ziel = "nicht_zugeordnet", f"{s.plattform}/{s.kampagne}"
        buchungen.append(AdsBuchung(sid, art, ziel, s.kosten_netto))
    return saetze, buchungen


def ads_abstimmung(periode: Periode) -> AdsAbstimmung:
    saetze, buchungen = buchungen_der_periode(periode)
    return stimme_ab(saetze, buchungen)


def abschlusspruefung(periode: Periode) -> list[str]:
    """Meldungen für den Monatsabschluss: leer, wenn die Ads abgestimmt und zugeordnet sind."""
    ergebnis = ads_abstimmung(periode)
    return [] if ergebnis.abschlussfaehig else ["Ads: " + m for m in ergebnis.meldungen]
