"""Import-Vorlage Artikelstamm mit EK (T-132), Format wie das Excel-Blatt tbl_Artikeldaten.

Spalten: Nummer, Artikelnummer, Artikelnummer o Größe, ProdID, StyleID, MotivID, RW, FarbNr, Farbe,
Stylebezeichnung, Motivbezeichnung, Geschlecht, B2B, B2C, Saisonjahr, Saisonart, Type und der EK. In der
Excel hat die EK-Spalte keine Überschrift (letzte Spalte hinter „Type“); steht dort „EK“, „EK €“,
„Einstandspreis“ oder „Einkaufspreis“, gilt diese Spalte.

Regeln wie in der Excel: Der EK gilt je **Stil-Nummer** (die ersten 11 Zeichen der Artikelnummer, Spalte
„Nummer“), nicht je Größe und Farbe; hat eine Nummer mehrere Zeilen, gilt die erste (XLOOKUP). Abweichende
EK späterer Zeilen werden als Warnung gemeldet.

Übernahme: Artikel anlegen bzw. Bezeichnung und Gruppe (Type) aktualisieren; je Nummer ein
`StilEinstandspreis` mit „gültig ab“ = erster Tag des Monats des Imports. Ändert sich der EK nicht, entsteht
nichts Neues; ändert er sich, kommt ein neuer Eintrag (der alte bleibt für frühere Monate), Änderungen stehen im
Änderungsprotokoll (T-107). Die Rücknahme entfernt genau, was dieser Import angelegt hat, und stellt Geändertes
wieder her.
"""

from decimal import Decimal

from django.db import transaction
from django.db.models import ProtectedError
from django.utils import timezone

from . import services
from .formate import FormatFehler, parse_betrag
from .models import (
    Artikel,
    Artikelgruppe,
    Datenzeile,
    Import,
    StilEinstandspreis,
)
from .pruefung import FEHLER, WARNUNG, Meldung, Pruefergebnis
from .spalten import normalisiere
from .stammdaten import STIL_NUMMER_LAENGE

ART = "artikelstamm"
NULL = Decimal(0)
_PFLICHT = {"artikelnummer", "stylebezeichnung", "motivbezeichnung"}
_EK_NAMEN = ("ek", "einstandspreis", "einkaufspreis", "ekpreis")


def erkenne_artikelstamm(kopf) -> bool:
    namen = {normalisiere(k) for k in kopf if _text(k)}
    return _PFLICHT <= namen and "artikelnummerogroesse" in namen


def _text(wert) -> str:
    if wert is None:
        return ""
    if isinstance(wert, float) and wert.is_integer():
        return str(int(wert))
    return str(wert).strip()


def _ek(wert):
    """Decimal oder None (leer); wirft FormatFehler bei Unlesbarem."""
    if wert is None or (isinstance(wert, str) and not wert.strip()):
        return None
    if isinstance(wert, float):
        return Decimal(repr(wert))
    return parse_betrag(wert).wert


def _index(kopf):
    ix = {}
    for i, k in enumerate(kopf):
        if _text(k):
            ix.setdefault(normalisiere(k), i)
    ek = next((ix[n] for n in _EK_NAMEN if n in ix), None)
    if ek is None:  # Excel: Spalte ohne Überschrift hinter der letzten benannten
        ek = max(ix.values()) + 1
    return ix, ek


def pruefe_artikelstamm(tabelle) -> Pruefergebnis:
    """Prüft den Artikelstamm; werte je Zeile: artikel, nummer, bezeichnung, gruppe, ek (Text)."""
    erg = Pruefergebnis()
    kopf = list(tabelle[0])
    ix, ek_i = _index(kopf)
    ek_name = (
        str(kopf[ek_i]).strip()
        if ek_i < len(kopf) and str(kopf[ek_i]).strip()
        else "EK"
    )
    erste: dict[str, tuple[int, Decimal | None]] = {}
    gesehen: dict[str, int] = {}
    for nr, roh in enumerate(tabelle[1:], start=2):
        z = list(roh) + [None] * (max(ek_i + 1, len(kopf)) - len(roh))
        if all(_text(c) == "" for c in z):
            erg.zeilen.append(
                {"zeile": nr, "status": "leer", "werte": {}, "meldungen": []}
            )
            continue

        def hole(name, z=z):
            i = ix.get(name)
            return _text(z[i]) if i is not None and i < len(z) else ""

        meld: list[Meldung] = []
        artikel = hole("artikelnummer")
        if not artikel:
            meld.append(
                Meldung(
                    nr,
                    "Artikelnummer",
                    "",
                    "Pflichtfeld ist leer.",
                    FEHLER,
                    "pflichtfeld",
                )
            )
        nummer = hole("nummer") or artikel[:STIL_NUMMER_LAENGE]
        ek = None
        try:
            ek = _ek(z[ek_i])
        except FormatFehler as exc:
            meld.append(
                Meldung(
                    nr,
                    ek_name,
                    _text(z[ek_i]),
                    f"Erwartet wird eine Zahl: {exc}",
                    FEHLER,
                    "typ",
                )
            )
        if ek is not None and ek < 0:
            meld.append(
                Meldung(
                    nr,
                    ek_name,
                    str(ek),
                    "Der EK darf nicht negativ sein.",
                    FEHLER,
                    "typ",
                )
            )
        if ek is None and not any(m.schwere == FEHLER for m in meld):
            meld.append(
                Meldung(
                    nr,
                    ek_name,
                    "",
                    "EK fehlt; für diese Zeile entsteht kein Preis.",
                    WARNUNG,
                    "typ",
                )
            )
        if artikel:
            if artikel in gesehen:
                meld.append(
                    Meldung(
                        nr,
                        "Artikelnummer",
                        artikel,
                        f"Doppelt: gleiche Artikelnummer wie in Zeile {gesehen[artikel]}.",
                        WARNUNG,
                        "dublette",
                    )
                )
            else:
                gesehen[artikel] = nr
        if nummer and ek is not None and not any(m.schwere == FEHLER for m in meld):
            if nummer not in erste:
                erste[nummer] = (nr, ek)
            elif erste[nummer][1] != ek:
                meld.append(
                    Meldung(
                        nr, ek_name, str(ek),
                        f"Weicht vom EK der ersten Zeile dieser Nummer ab (Zeile {erste[nummer][0]}); es gilt die erste Zeile wie in der Excel.",
                        WARNUNG, "dublette",
                    )
                )  # fmt: skip
        bezeichnung = (
            " ".join(
                t
                for t in (
                    hole("stylebezeichnung"),
                    hole("motivbezeichnung"),
                    hole("farbe"),
                )
                if t
            )
            or artikel
        )
        werte = {
            "artikel": artikel,
            "nummer": nummer,
            "bezeichnung": bezeichnung[:255],
            "gruppe": hole("type"),
            "ek": "" if ek is None else format(ek, "f"),
        }
        status = (
            FEHLER
            if any(m.schwere == FEHLER for m in meld)
            else ("warnung" if meld else "ok")
        )
        erg.meldungen.extend(meld)
        erg.zeilen.append(
            {"zeile": nr, "status": status, "werte": werte, "meldungen": meld}
        )
    return erg


def kontrollsummen(erg: Pruefergebnis) -> dict:
    """Zeilenzahl, Summe der EK (alle gültigen Zeilen, wie in der Datei) und Zahl der Stil-Nummern."""
    gueltig = [
        z["werte"]
        for z in erg.zeilen
        if z["status"] not in ("leer", "fehler") and z["werte"]
    ]
    mit_ek = [w for w in gueltig if w["ek"] != ""]
    return {
        "zeilen_gueltig": len(gueltig),
        "summe_ek": str(sum((Decimal(w["ek"]) for w in mit_ek), NULL)),
        "zeilen_mit_ek": len(mit_ek),
        "nummern": len({w["nummer"] for w in gueltig}),
    }


def starte(pfad, tabelle, hash_, dateiname, periode, kanal, nutzer, quelle=""):
    """Stufe 1: Vorschau für den Artikelstamm (aus services.starte_import)."""
    imp = Import.objects.create(
        periode=periode,
        kanal=kanal,
        quelle=quelle or dateiname,
        nutzer=nutzer,
        datei_name=dateiname,
        datei_hash=hash_,
        datei_pfad=str(pfad),
        status=Import.Status.VORSCHAU,
        vorlage="Artikelstamm (EK)",
        zuordnung={"art": ART, "gueltig_ab": periode.beginn.isoformat()},
    )
    erg = pruefe_artikelstamm(tabelle)
    services.schreibe_vorschau(imp, tabelle, erg, kontrollsummen(erg))
    return imp


def neu_pruefen_artikelstamm(imp):
    art = "xlsx" if imp.datei_pfad.endswith(".xlsx") else "csv"
    tabelle = services.lese_tabelle(imp.datei_pfad, art)
    erg = pruefe_artikelstamm(tabelle)
    services.schreibe_vorschau(imp, tabelle, erg, kontrollsummen(erg))
    return erg


def _gueltig_ab(imp):
    import datetime as dt

    return dt.date.fromisoformat(imp.zuordnung["gueltig_ab"])


@transaction.atomic
def uebernehme_artikelstamm(imp, modus=None):
    """Artikel und Stil-Einstandspreise anlegen bzw. ändern; merkt sich alles für die Rücknahme."""
    from .abschluss import PeriodeAbgeschlossen

    gueltig_ab = _gueltig_ab(imp)
    angelegt = {"artikel": [], "preise": [], "artikel_alt": {}, "preise_alt": {}}
    vorhandene = {a.artikelnummer: a for a in Artikel.objects.all()}
    gruppen = {g.name: g for g in Artikelgruppe.objects.all()}
    erste: dict[str, Decimal] = {}
    anzahl_artikel = 0
    try:
        for z in imp.vorschau_zeilen.order_by("zeile_nr"):
            if z.rohwerte.get("leer"):
                continue
            w = z.rohwerte["werte"]
            gruppe = None
            if w.get("gruppe"):
                gruppe = gruppen.get(w["gruppe"]) or Artikelgruppe.objects.create(
                    name=w["gruppe"]
                )
                gruppen[w["gruppe"]] = gruppe
            artikel = vorhandene.get(w["artikel"])
            if artikel is None:
                artikel = Artikel.objects.create(
                    artikelnummer=w["artikel"],
                    bezeichnung=w["bezeichnung"],
                    gruppe=gruppe,
                )
                vorhandene[w["artikel"]] = artikel
                angelegt["artikel"].append(artikel.pk)
            elif (artikel.bezeichnung, artikel.gruppe_id) != (
                w["bezeichnung"],
                gruppe.pk if gruppe else None,
            ):
                angelegt["artikel_alt"][str(artikel.pk)] = [
                    artikel.bezeichnung,
                    artikel.gruppe_id,
                ]
                artikel.bezeichnung = w["bezeichnung"]
                artikel.gruppe = gruppe
                artikel.save()
            anzahl_artikel += 1
            if w.get("ek") and w["nummer"] not in erste:
                erste[w["nummer"]] = Decimal(w["ek"])
        neu = geaendert = unveraendert = 0
        for nummer, preis in erste.items():
            aktuell = (
                StilEinstandspreis.objects.filter(
                    nummer=nummer, gueltig_ab__lte=gueltig_ab
                )
                .order_by("-gueltig_ab")
                .first()
            )
            if aktuell is not None and aktuell.preis == preis:
                unveraendert += 1
                continue
            if aktuell is not None and aktuell.gueltig_ab == gueltig_ab:
                angelegt["preise_alt"][str(aktuell.pk)] = str(aktuell.preis)
                aktuell.preis = preis
                aktuell.save()
                geaendert += 1
            else:
                eintrag = StilEinstandspreis.objects.create(
                    nummer=nummer, gueltig_ab=gueltig_ab, preis=preis
                )
                angelegt["preise"].append(eintrag.pk)
                neu += 1
    except PeriodeAbgeschlossen as fehler:
        raise services.ImportFehler(
            f"Der EK würde eine abgeschlossene Periode ändern ({fehler}); gültig ab muss nach dem letzten abgeschlossenen Monat liegen."
        ) from fehler
    imp.zuordnung = {**imp.zuordnung, "angelegt": angelegt}
    imp.kontrollsummen = {
        **imp.kontrollsummen,
        "preise_neu": neu,
        "preise_geaendert": geaendert,
        "preise_unveraendert": unveraendert,
        "artikel_neu": len(angelegt["artikel"]),
    }
    imp.status = Import.Status.UEBERNOMMEN
    imp.uebernommen_am = timezone.now()
    imp.save(update_fields=["zuordnung", "kontrollsummen", "status", "uebernommen_am"])
    return anzahl_artikel


def entferne_artikelstamm(imp) -> int:
    """Rücknahme: entfernt, was dieser Import angelegt hat, und stellt Geändertes wieder her."""
    a = (imp.zuordnung or {}).get("angelegt", {})
    anzahl = 0
    for pk, alt in a.get("preise_alt", {}).items():
        StilEinstandspreis.objects.filter(pk=pk).update(preis=Decimal(alt))
        anzahl += 1
    anzahl += StilEinstandspreis.objects.filter(pk__in=a.get("preise", [])).count()
    StilEinstandspreis.objects.filter(pk__in=a.get("preise", [])).delete()
    for pk, (bezeichnung, gruppe_id) in a.get("artikel_alt", {}).items():
        Artikel.objects.filter(pk=pk).update(
            bezeichnung=bezeichnung, gruppe_id=gruppe_id
        )
    for artikel in Artikel.objects.filter(pk__in=a.get("artikel", [])):
        try:  # nur löschen, was sonst nirgends gebraucht wird (Datenzeilen, Zuordnungen schützen)
            if not Datenzeile.objects.filter(artikel=artikel).exists():
                artikel.delete()
                anzahl += 1
        except ProtectedError:
            pass
    imp.status = Import.Status.ZURUECKGENOMMEN
    imp.zurueckgenommen_am = timezone.now()
    imp.save(update_fields=["status", "zurueckgenommen_am"])
    return anzahl


def stimme_ab_artikelstamm(imp) -> list[str]:
    """Kontrollsummen gegen eine Neulesung der Datei; leer = alles stimmt."""
    art = "xlsx" if imp.datei_pfad.endswith(".xlsx") else "csv"
    erg = pruefe_artikelstamm(services.lese_tabelle(imp.datei_pfad, art))
    neu = kontrollsummen(erg)
    return [
        f"{k}: gespeichert {imp.kontrollsummen.get(k)}, Datei {neu[k]}"
        for k in ("zeilen_gueltig", "summe_ek", "zeilen_mit_ek", "nummern")
        if str(imp.kontrollsummen.get(k)) != str(neu[k])
    ]
