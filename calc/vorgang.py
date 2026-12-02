"""Excel-Kette je Vorgangszeile (T-054, T-055, T-051), 1:1 wie die Excel RETOUREN_OVERVIEW.

Eine Vorgangszeile ist eine Artikelposition eines Belegs. Die Kette (docs/rechenlogik.md,
Abschnitt 5), alles netto, ungerundet, nur Decimal:

 1. Menge_Retouren = min(retournierte Menge laut Retourenliste, gelieferte Menge)
 2. SUMME RET      = SUMME / Liefermenge * Menge_Retouren   (0 bei Liefermenge 0)
 3. Netto behalten = (SUMME - SUMME RET) / (1 + USt-Satz)   (SUMME ist brutto, ein Satz)
 4. Provision      = Netto behalten * Satz je Kanal         (Provision wird mit der Retoure kleiner)
 5. EK behalten    = EK je Stück * (Liefermenge - Menge_Retouren)  (Ware geht komplett zurück)
 6. SLS Hinversand = Versandkosten je Artikel * Liefermenge (0 bei Artikelnummer 1000; wird
                     von Retouren nicht gemindert)
 7. Retoure Bearbeitung = Menge_Retouren * Betrag je retourniertem Artikel
 8. Retoure Versand = Rückversand je Paket nach Land * Menge_Retouren / Summe Menge_Retouren des
                      Belegs (unbekanntes Land wie das Standardland; 0 für Kanäle in
                      Parameter.ohne_rueckversand)
 9. Retourenkosten = Bearbeitung + Versand
10. DB = Netto behalten - Provision - EK behalten - SLS Hinversand - Retourenkosten

Es wird nirgends gerundet. Erst die ausgewiesene Summe wird auf den Cent gerundet
(calc.rundung.runde, Rundungsregeln T-051). Die Kette steht im Aufgaben-Repo als Entscheidung:
„1:1 wie die Excel, einfach“.

Abweichung zur Excel: Ein Kanal ohne Provisionssatz liefert in der Excel stillschweigend 0;
hier wird er mit klarer Meldung abgelehnt (ValueError).
"""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

ARTIKEL_VERSAND = "1000"
NULL = Decimal(0)


def _dec(wert: object, name: str) -> Decimal:
    if isinstance(wert, bool) or not isinstance(wert, Decimal):
        raise TypeError(f"{name}: Decimal erwartet, nicht {type(wert).__name__}")
    return wert


@dataclass(frozen=True)
class Parameter:
    """Kostensätze (Blatt tbl_Kosten der Excel)."""

    ust_satz: Decimal
    provision: Mapping[str, Decimal]  # Satz als Anteil je Kanal
    bearbeitung_je_stueck: Decimal
    rueckversand: Mapping[str, Decimal]  # je Paket nach Land
    standardland: str
    # Kanäle ohne Rückversand: Die Excel rechnet bis April 2026 für Shopify und Avocado Store
    # keinen Rückversand, ab Mai für alle Kanäle (Regeländerung, später als „gültig ab“ führen).
    ohne_rueckversand: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Vorgang:
    beleg: str
    kanal: str
    artikelnummer: str
    summe_brutto: Decimal
    menge_liefer: Decimal
    retoure_roh: Decimal  # retournierte Menge laut Retourenliste (vor der Begrenzung)
    ek_stueck: Decimal
    sls_je_artikel: Decimal | None  # fehlender Wert zählt 0
    land: str


@dataclass(frozen=True)
class VorgangsErgebnis:
    menge_retouren: Decimal
    summe_ret: Decimal
    netto_behalten: Decimal
    provision: Decimal
    ek_behalten: Decimal
    sls_hinversand: Decimal
    retoure_bearbeitung: Decimal
    retoure_versand: Decimal
    retourenkosten: Decimal
    db: Decimal


def _menge_retouren(v: Vorgang) -> Decimal:
    return min(v.retoure_roh, v.menge_liefer)


def rechne_vorgaenge(
    vorgaenge: Sequence[Vorgang], parameter: Parameter
) -> list[VorgangsErgebnis]:
    """Rechnet alle Zeilen; die Reihenfolge des Ergebnisses entspricht der Eingabe."""
    for v in vorgaenge:
        for name in ("summe_brutto", "menge_liefer", "retoure_roh", "ek_stueck"):
            _dec(getattr(v, name), name)
        if v.sls_je_artikel is not None:
            _dec(v.sls_je_artikel, "sls_je_artikel")
    menge_je_beleg: dict[str, Decimal] = defaultdict(lambda: NULL)
    for v in vorgaenge:
        menge_je_beleg[v.beleg] += _menge_retouren(v)

    ergebnis = []
    for v in vorgaenge:
        if v.kanal not in parameter.provision:
            raise ValueError(f"Kein Provisionssatz für Kanal {v.kanal!r}")
        m_ret = _menge_retouren(v)
        summe_ret = (
            NULL if v.menge_liefer == 0 else v.summe_brutto / v.menge_liefer * m_ret
        )
        netto = (v.summe_brutto - summe_ret) / (1 + parameter.ust_satz)
        provision = netto * parameter.provision[v.kanal]
        ek_behalten = v.ek_stueck * (v.menge_liefer - m_ret)
        hinversand = (
            NULL
            if v.artikelnummer == ARTIKEL_VERSAND
            else (v.sls_je_artikel or NULL) * v.menge_liefer
        )
        bearbeitung = m_ret * parameter.bearbeitung_je_stueck
        if m_ret == 0 or v.kanal in parameter.ohne_rueckversand:
            versand = NULL
        else:
            je_paket = parameter.rueckversand.get(
                v.land, parameter.rueckversand[parameter.standardland]
            )
            versand = je_paket * m_ret / menge_je_beleg[v.beleg]
        kosten = bearbeitung + versand
        ergebnis.append(
            VorgangsErgebnis(
                menge_retouren=m_ret,
                summe_ret=summe_ret,
                netto_behalten=netto,
                provision=provision,
                ek_behalten=ek_behalten,
                sls_hinversand=hinversand,
                retoure_bearbeitung=bearbeitung,
                retoure_versand=versand,
                retourenkosten=kosten,
                db=netto - provision - ek_behalten - hinversand - kosten,
            )
        )
    return ergebnis
