"""Zweistufiger Import (T-061): erst Vorschau, dann Übernahme.

Stufe 1 (`starte_import`) schreibt nur Import (Status „vorschau“) und
Importzeile (Staging). Datenzeile, also Produktivdaten, bleibt unberührt.
Stufe 2 (`uebernehme`) schreibt in einer Transaktion; bei jedem Fehler wird
nichts übernommen. Beträge laufen nur als Decimal; in JSON stehen sie als Strings.
"""

import datetime as dt
import hashlib
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from calc.zeit import lokalisiere

from .formate import lese_csv_text
from .kodierung import dekodiere
from .lesen import lese_xlsx
from .models import Artikel, Datenzeile, Import, Importzeile, Kanal, Kostenart
from .pruefung import FEHLER, WARNUNG, Meldung, Pruefergebnis, pruefe_tabelle
from .spalten import erkenne_vorlage, schlage_zuordnung_vor, uebertrage_zuordnung
from .uploads import pruefe_upload, speichere_upload


class ImportFehler(Exception):
    """Fachlicher Fehler beim Import (Meldung auf Deutsch)."""


def _als_text(wert):
    if wert is None:
        return ""
    if isinstance(wert, Decimal | int | dt.date | dt.datetime):
        return str(wert if not isinstance(wert, dt.datetime) else wert.isoformat())
    if isinstance(wert, float):
        return str(Decimal(str(wert)))
    return str(wert)


def datei_hash(datei):
    h = hashlib.sha256()
    datei.seek(0)
    while block := datei.read(1024 * 1024):
        h.update(block)
    datei.seek(0)
    return h.hexdigest()


def lese_tabelle(pfad, art):
    """Datei -> Tabelle (Liste von Zeilen, erste Zeile = Spaltenköpfe)."""
    if art == "xlsx":
        return [list(z) for z in lese_xlsx(pfad)]
    with open(pfad, "rb") as f:
        text, _ = dekodiere(f.read())
    return lese_csv_text(text)


def stammdatenbestand():
    return {
        "artikel": set(Artikel.objects.values_list("artikelnummer", flat=True)),
        "kanal": set(Kanal.objects.values_list("name", flat=True)),
        "kostenart": set(Kostenart.objects.values_list("name", flat=True)),
    }


def _ermittle_zuordnung(kopf, zuordnung, vorlagen):
    """Liefert (Zuordnung, Vorlagenname, Basis der Vorlage)."""
    if zuordnung is not None:
        return zuordnung, "", ""
    vorlage = erkenne_vorlage(kopf, vorlagen)
    if vorlage is not None:
        return uebertrage_zuordnung(vorlage, kopf), vorlage.quelle, vorlage.basis
    return schlage_zuordnung_vor(kopf), "", ""


def _meldung_dict(m):
    return {
        "zeile": m.zeile,
        "spalte": m.spalte,
        "wert": m.wert,
        "ursache": m.ursache,
        "schwere": m.schwere,
        "kategorie": m.kategorie,
        "text": m.text,
    }


def _fuelle_vorschau(imp, tabelle, zuordnung, standard_basis=None):
    """Prüft die Tabelle und ersetzt die Staging-Zeilen dieses Imports."""
    erg = pruefe_tabelle(
        tabelle, zuordnung, stammdatenbestand(), standard_basis=standard_basis
    )
    imp.vorschau_zeilen.all().delete()
    kopf = [str(k).strip() for k in tabelle[0]] if tabelle else []
    zeilen, summe = [], Decimal(0)
    if erg.zeilen:
        for z in erg.zeilen:
            leer = z["status"] == "leer"
            status = {"leer": WARNUNG}.get(z["status"], z["status"])
            roh = tabelle[z["zeile"] - 1]
            zellen = {k: _als_text(v) for k, v in zip(kopf, roh, strict=False)}
            werte = {k: _als_text(v) for k, v in z["werte"].items()}
            if not leer and z["status"] != FEHLER and "betrag" in z["werte"]:
                summe += z["werte"]["betrag"]
            meld = (
                [
                    {
                        "text": "Leerzeile übersprungen.",
                        "schwere": WARNUNG,
                        "kategorie": "leerzeile",
                        "zeile": z["zeile"],
                        "spalte": "",
                        "wert": "",
                        "ursache": "Leerzeile übersprungen.",
                    }
                ]
                if leer
                else [_meldung_dict(m) for m in z["meldungen"]]
            )
            zeilen.append(
                Importzeile(
                    import_lauf=imp,
                    zeile_nr=z["zeile"],
                    rohwerte={"zellen": zellen, "werte": werte, "leer": leer},
                    status=status,
                    meldungen=meld,
                )
            )
    else:
        # Strukturfehler (z. B. fehlende Pflichtspalte): eine Zeile pro Meldung
        for i, m in enumerate(erg.meldungen, start=1):
            zeilen.append(
                Importzeile(
                    import_lauf=imp,
                    zeile_nr=i,
                    rohwerte={
                        "zellen": {},
                        "werte": {},
                        "leer": False,
                        "struktur": True,
                    },
                    status=Importzeile.Status.FEHLER,
                    meldungen=[_meldung_dict(m)],
                )
            )
    Importzeile.objects.bulk_create(zeilen)
    imp.zeilen_ok = sum(1 for z in zeilen if z.status == "ok")
    imp.zeilen_warnung = sum(1 for z in zeilen if z.status == "warnung")
    imp.zeilen_fehler = sum(1 for z in zeilen if z.status == "fehler")
    imp.kontrollsummen = {
        "summe_betrag": str(summe),
        "zeilen_gesamt": len(zeilen),
    }
    imp.save(
        update_fields=["zeilen_ok", "zeilen_warnung", "zeilen_fehler", "kontrollsummen"]
    )
    return erg


@transaction.atomic
def starte_import(
    datei,
    dateiname,
    periode,
    kanal,
    nutzer,
    quelle="",
    zuordnung=None,
    vorlagen=(),
    standard_basis=None,
):
    """Stufe 1: Datei prüfen, speichern, Vorschau erzeugen. Keine Produktivdaten.

    Die Basis (netto/brutto) kommt aus der Spalte, aus der Vorlage der Quelle oder
    aus `standard_basis`; fehlt sie überall, blockiert ein Fehler die Übernahme.
    """
    geprueft = pruefe_upload(datei, dateiname)
    hash_ = datei_hash(datei)
    pfad = speichere_upload(datei, geprueft.art)
    tabelle = lese_tabelle(pfad, geprueft.art)
    kopf = [str(k).strip() for k in tabelle[0]] if tabelle else []
    zuordnung, vorlage, vorlagen_basis = _ermittle_zuordnung(kopf, zuordnung, vorlagen)
    imp = Import.objects.create(
        periode=periode,
        kanal=kanal,
        quelle=quelle or dateiname,
        nutzer=nutzer,
        datei_name=dateiname,
        datei_hash=hash_,
        datei_pfad=str(pfad),
        status=Import.Status.VORSCHAU,
        vorlage=vorlage,
    )
    basis = vorlagen_basis or standard_basis or ""
    imp.zuordnung = {"felder": zuordnung, "basis": basis}
    imp.save(update_fields=["zuordnung"])
    _fuelle_vorschau(imp, tabelle, zuordnung, basis or None)
    return imp


@transaction.atomic
def neu_pruefen(imp, zuordnung=None, standard_basis=None):
    """Vorschau aus der gespeicherten Datei neu aufbauen (z. B. nach „jetzt anlegen“).

    Ohne Angabe gelten die gespeicherte Zuordnung und Basis des Imports
    (`Import.zuordnung`); eine übergebene Zuordnung ersetzt sie und wird gespeichert.
    """
    if imp.status != Import.Status.VORSCHAU:
        raise ImportFehler("Nur eine Vorschau kann neu geprüft werden.")
    art = "xlsx" if imp.datei_pfad.endswith(".xlsx") else "csv"
    tabelle = lese_tabelle(imp.datei_pfad, art)
    kopf = [str(k).strip() for k in tabelle[0]] if tabelle else []
    gespeichert = imp.zuordnung or {}
    if zuordnung is None and gespeichert.get("felder"):
        zuordnung = gespeichert["felder"]
    if standard_basis is None:
        standard_basis = gespeichert.get("basis") or None
    zuordnung, _, _ = _ermittle_zuordnung(kopf, zuordnung, ())
    imp.zuordnung = {"felder": zuordnung, "basis": standard_basis or ""}
    imp.save(update_fields=["zuordnung"])
    return _fuelle_vorschau(imp, tabelle, zuordnung, standard_basis)


def lege_stammdaten_an(imp, standard_basis=None):
    """„Jetzt anlegen“: unbekannte Artikel/Kanäle/Kostenarten der Vorschau anlegen, dann neu prüfen."""
    with transaction.atomic():
        for z in imp.vorschau_zeilen.filter(status=Importzeile.Status.FEHLER):
            werte = z.rohwerte.get("werte", {})
            if (
                werte.get("artikel")
                and not Artikel.objects.filter(artikelnummer=werte["artikel"]).exists()
            ):
                Artikel.objects.create(
                    artikelnummer=werte["artikel"], bezeichnung=werte["artikel"]
                )
            if werte.get("kanal"):
                Kanal.objects.get_or_create(name=werte["kanal"])
            if werte.get("kostenart"):
                Kostenart.objects.get_or_create(name=werte["kostenart"])
        return neu_pruefen(imp, standard_basis=standard_basis)


@transaction.atomic
def uebernehme(imp):
    """Stufe 2: Vorschau übernehmen. Alles oder nichts, in einer Transaktion."""
    imp = Import.objects.select_for_update().get(pk=imp.pk)
    if imp.status != Import.Status.VORSCHAU:
        raise ImportFehler(
            "Dieser Import wurde bereits übernommen oder zurückgenommen."
        )
    if imp.zeilen_fehler:
        raise ImportFehler(
            f"Die Übernahme ist gesperrt: {imp.zeilen_fehler} Zeile(n) mit Fehlern."
        )
    artikel = {a.artikelnummer: a for a in Artikel.objects.all()}
    kanaele = {k.name: k for k in Kanal.objects.all()}
    kostenarten = {k.name: k for k in Kostenart.objects.all()}
    neu = []
    for z in imp.vorschau_zeilen.all():
        if z.rohwerte.get("leer"):
            continue
        w = z.rohwerte["werte"]
        tag = dt.date.fromisoformat(w["belegzeit"])
        if w.get("basis") not in ("netto", "brutto"):
            raise ImportFehler(f"Zeile {z.zeile_nr}: Die Basis (netto/brutto) fehlt.")
        neu.append(
            Datenzeile(
                import_lauf=imp,
                zeile_nr=z.zeile_nr,
                bestellnummer=w.get("bestellnummer", ""),
                belegzeit=lokalisiere(
                    dt.datetime.combine(tag, dt.time.min)
                ),  # 00:00 Berlin
                kanal=kanaele[w["kanal"]] if w.get("kanal") else imp.kanal,
                artikel=artikel[w["artikel"]] if w.get("artikel") else None,
                kostenart=kostenarten[w["kostenart"]] if w.get("kostenart") else None,
                betrag=Decimal(w["betrag"]),
                basis=w["basis"],
                steuersatz=Decimal(w["steuersatz"]) if w.get("steuersatz") else None,
                menge=Decimal(w["menge"]) if w.get("menge") else None,
            )
        )
    Datenzeile.objects.bulk_create(neu)
    imp.status = Import.Status.UEBERNOMMEN
    imp.uebernommen_am = timezone.now()
    imp.save(update_fields=["status", "uebernommen_am"])
    return len(neu)


def ergebnis_aus_import(imp):
    """Gespeicherte Vorschau als Pruefergebnis (für die Excel-Fehlerliste)."""
    erg = Pruefergebnis()
    for z in imp.vorschau_zeilen.exclude(status=Importzeile.Status.OK):
        for m in z.meldungen:
            erg.meldungen.append(
                Meldung(
                    m["zeile"],
                    m["spalte"],
                    m["wert"],
                    m["ursache"],
                    m["schwere"],
                    m["kategorie"],
                )
            )
    return erg
