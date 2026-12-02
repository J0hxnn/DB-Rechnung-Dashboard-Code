"""Monats-Review (T-078, einfache Form mit T-077 als Management-Befehl + systemd-Timer).

Für die zuletzt abgeschlossene Periode: Kennzahlen gegen Vormonat und Vorjahr, die größten
Abweichungen (DB je Kanal/Artikel gegen den Vormonat), Einheiten mit negativem DB,
Import-Warnungen und das Ergebnis der Abstimmregeln. Gespeichert in ``Monatsreview``
(einmal je Periode). Nicht enthalten, bis die Daten da sind: Plan (T-075), Mail-Versand
(SMTP, T-104), Excel/PDF.
"""

from decimal import Decimal
from typing import Any

from apps.imports.abschluss import abgeschlossene_perioden, gespeicherter_stand
from apps.imports.models import Import, Monatsreview, Periode
from calc.abstimmung import pruefe_einstufig_mehrstufig
from calc.stufen import StufenFehler

from .auswertung import _netto, _zeilen, db_je_artikel, db_je_kanal
from .db2 import Db2Ergebnis, ads_aber_negativ, db2_je_produkt, top_und_flop

NULL = Decimal(0)
VERSION = 1
TOP = 5


def letzte_abgeschlossene() -> Periode | None:
    return abgeschlossene_perioden().order_by("-jahr", "-monat").first()


def _vor(periode: Periode, monate: int) -> Periode | None:
    index = periode.jahr * 12 + (periode.monat - 1) - monate
    jahr, monat0 = divmod(index, 12)
    return Periode.objects.filter(jahr=jahr, monat=monat0 + 1).first()


def _zahlen(zeilen: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "erloese": sum((Decimal(z["erloese"]) for z in zeilen), NULL),
        "variable_kosten": sum((Decimal(z["variable_kosten"]) for z in zeilen), NULL),
        "db": sum((Decimal(z["db"]) for z in zeilen), NULL),
    }


def _kennzahlen(periode: Periode) -> dict[str, Any] | None:
    """Gesamtzahlen und DB je Kanal/Artikel; aus dem gespeicherten Stand, sonst live."""
    stand = gespeicherter_stand(periode)
    if stand is not None and "kanaele" in stand:
        kanaele, artikel = stand["kanaele"], stand["artikel"]
    else:
        zeilen = _zeilen(periode)
        if not zeilen.exists():
            return None

        def roh(liste: Any) -> list[dict[str, str]]:
            return [
                {
                    "name": z.name,
                    "erloese": str(z.erloese),
                    "variable_kosten": str(z.variable_kosten),
                    "db": str(z.db),
                }
                for z in liste
            ]

        kanaele, artikel = roh(db_je_kanal(periode)), roh(db_je_artikel(periode))
    return {
        **_zahlen(kanaele),
        "kanaele": {z["name"]: Decimal(z["db"]) for z in kanaele},
        "artikel": {z["name"]: Decimal(z["db"]) for z in artikel},
    }


def _s(wert: Decimal | None) -> str | None:
    return None if wert is None else str(wert)


def _vergleich(aktuell: Decimal, alt: Decimal | None) -> dict[str, str | None]:
    return {
        "wert": str(aktuell),
        "vergleich": _s(alt),
        "abweichung": _s(aktuell - alt) if alt is not None else None,
    }


def _abstimmung(periode: Periode) -> dict[str, Any]:
    """Regel 3 (einstufig = mehrstufig) aus den Datenzeilen; Regeln 1 und 2 brauchen
    Fixkostenblock und Belastungen, die es noch nicht gibt (nicht geprüft, nicht „ok“)."""
    erloese = NULL
    kosten_gesamt = NULL
    je_stufe: dict[int | None, Decimal] = {}
    for z in _zeilen(periode):
        netto = _netto(z)
        if z.kostenart is None:
            erloese += netto
        else:
            kosten_gesamt += netto
            stufe = z.kostenart.stufe_id
            je_stufe[stufe] = je_stufe.get(stufe, NULL) + netto
    ergebnis = pruefe_einstufig_mehrstufig(
        erloese, kosten_gesamt, list(je_stufe.values())
    )
    nicht_geprueft = (
        "Nicht geprüft: Fixkostenblock und Belastungen liegen noch nicht vor."
    )
    return {
        "ok": ergebnis.ok,
        "pruefungen": [
            {
                "regel": "Fixkostenblock",
                "status": "nicht geprueft",
                "meldung": nicht_geprueft,
            },
            {
                "regel": "Keine Doppelbelastung",
                "status": "nicht geprueft",
                "meldung": nicht_geprueft,
            },
            {
                "regel": "Einstufig = mehrstufig",
                "status": "ok" if ergebnis.ok else "fehler",
                "meldung": ergebnis.meldung,
            },
        ],
    }


def _db2_summe(ergebnis: Db2Ergebnis) -> dict[str, str]:
    """Gesamtzahlen: Produkte plus Firmenebene; Ads getrennt nach direkt, geschlüsselt, Firmenebene."""
    summe = ergebnis.summe()
    direkt = sum((z.ads_direkt for z in ergebnis.zeilen), NULL)
    geschluesselt = sum((z.ads_geschluesselt for z in ergebnis.zeilen), NULL)
    return {
        "nettoumsatz": str(summe.nettoumsatz),
        "db1": str(summe.db1),
        "ads_direkt": str(direkt),
        "ads_geschluesselt": str(geschluesselt),
        "ads_firmenebene": str(ergebnis.firmenebene.ads),
        "db2": str(summe.db2),
    }


def _db2(periode: Periode, vormonat: Periode | None) -> dict[str, Any] | None:
    """DB2 gesamt, Top/Flop 5 und „Ads, aber negativer DB2“ aus db2_je_produkt (T-078)."""
    try:
        ergebnis = db2_je_produkt(periode)
    except StufenFehler:
        return None
    top, flop = top_und_flop(ergebnis, TOP)
    inhalt: dict[str, Any] = {
        "ads_verfuegbar": ergebnis.ads_verfuegbar,
        "gesamt": _db2_summe(ergebnis),
        "top": [{"name": z.name, "db2": str(z.db2)} for z in top],
        "flop": [{"name": z.name, "db2": str(z.db2)} for z in flop],
        "ads_negativ": [
            {"name": z.name, "ads": str(z.ads), "db2": str(z.db2)}
            for z in ads_aber_negativ(ergebnis)
        ],
        "warnungen": list(ergebnis.warnungen),
        "vormonat_db2": None,
    }
    if vormonat is not None:
        try:
            inhalt["vormonat_db2"] = str(db2_je_produkt(vormonat).summe().db2)
        except StufenFehler:
            pass
    return inhalt


def erstelle_inhalt(periode: Periode) -> dict[str, Any]:
    jetzt = _kennzahlen(periode)
    if jetzt is None:
        raise ValueError("Keine Daten in der Periode")
    vormonat_p, vorjahr_p = _vor(periode, 1), _vor(periode, 12)
    vm = _kennzahlen(vormonat_p) if vormonat_p else None
    vj = _kennzahlen(vorjahr_p) if vorjahr_p else None

    kennzahlen = {
        schluessel: {
            "vormonat": _vergleich(jetzt[schluessel], vm[schluessel] if vm else None),
            "vorjahr": _vergleich(jetzt[schluessel], vj[schluessel] if vj else None),
            "wert": str(jetzt[schluessel]),
        }
        for schluessel in ("erloese", "variable_kosten", "db")
    }

    # Größte Abweichungen: DB je Kanal/Artikel gegen den Vormonat (Betrag der Änderung)
    kandidaten = []
    for art, schluessel in (("Kanal", "kanaele"), ("Artikel", "artikel")):
        for name, wert in jetzt[schluessel].items():
            alt = vm[schluessel].get(name, NULL) if vm else None
            if alt is None:
                continue
            kandidaten.append(
                {
                    "art": art,
                    "name": name,
                    "db": wert,
                    "vormonat": alt,
                    "differenz": wert - alt,
                }
            )
    kandidaten.sort(key=lambda k: (-abs(k["differenz"]), k["art"], k["name"]))
    abweichungen = [
        {k: (str(v) if isinstance(v, Decimal) else v) for k, v in kand.items()}
        for kand in kandidaten[:TOP]
        if kand["differenz"] != 0
    ]

    negativ = [
        {"art": art, "name": name, "db": str(wert)}
        for art, schluessel in (("Kanal", "kanaele"), ("Artikel", "artikel"))
        for name, wert in sorted(jetzt[schluessel].items())
        if wert < 0
    ]
    importe = Import.objects.filter(periode=periode, status=Import.Status.UEBERNOMMEN)
    return {
        "version": VERSION,
        "periode": str(periode),
        "vormonat": str(vormonat_p) if vormonat_p and vm else None,
        "vorjahr": str(vorjahr_p) if vorjahr_p and vj else None,
        "kennzahlen": kennzahlen,
        "abweichungen": abweichungen,
        "negativ": negativ,
        "import_warnungen": {
            "importe": importe.count(),
            "warnungen": sum(importe.values_list("zeilen_warnung", flat=True)),
            "fehler": sum(importe.values_list("zeilen_fehler", flat=True)),
        },
        "abstimmung": _abstimmung(periode),
        "db2": _db2(periode, vormonat_p),
    }


def erstelle_review(periode: Periode, neu: bool = False) -> tuple[Monatsreview, bool]:
    """Legt das Review an. Gibt (Review, erstellt) zurück; ein vorhandenes bleibt unverändert
    (idempotent), außer mit ``neu=True``."""
    vorhanden = Monatsreview.objects.filter(periode=periode).first()
    if vorhanden is not None and not neu:
        return vorhanden, False
    inhalt = erstelle_inhalt(periode)
    review, _ = Monatsreview.objects.update_or_create(
        periode=periode, defaults={"inhalt": inhalt}
    )
    return review, True
