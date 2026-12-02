"""SLS-Rechnungen über die bestehende Import-Strecke (T-133).

Gleiche Stufen wie bei Bestellungen und Ads (apps/imports/services.py): Upload prüfen, Vorschau
mit Staging-Zeilen, Prüfung je Zeile, Protokoll, Dubletten (Datei-Hash und Belegnummer +
Paketnummer), Übernahme alles oder nichts, Rücknahme. Die Zeilen werden als SlsRechnung
gespeichert, die Importart steht in Import.zuordnung["art"] = "sls". Import.periode ist nur der
Anker (Monat der letzten Rechnungszeile); zugeordnet wird später über die Belegnummer.
"""

import calendar
import datetime as dt
from decimal import Decimal
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from apps.imports import services
from apps.imports.models import Import, Periode
from apps.imports.services import ImportFehler
from apps.imports.uploads import pruefe_upload, speichere_upload

from .models import SlsRechnung
from .pruefung import kontrollsummen_sls, pruefe_sls_tabelle
from .spalten import schlage_sls_zuordnung_vor
from .verknuepfung import auftrag_schluessel

NULL = Decimal(0)
SUMMEN = ("summe_gesamt", "summe_versandpreis", "summe_artikel")


def periode_fuer(tag: dt.date) -> Periode:
    letzter = calendar.monthrange(tag.year, tag.month)[1]
    periode, _ = Periode.objects.get_or_create(
        jahr=tag.year,
        monat=tag.month,
        defaults={
            "beginn": dt.date(tag.year, tag.month, 1),
            "ende": dt.date(tag.year, tag.month, letzter),
        },
    )
    return periode


def _gueltige_werte(erg):
    return [
        z["werte"]
        for z in erg.zeilen
        if z["status"] not in ("leer", "fehler") and "gesamt" in z["werte"]
    ]


def _tabelle_und_ergebnis(pfad, zuordnung):
    art = "xlsx" if str(pfad).endswith(".xlsx") else "csv"
    tabelle = services.lese_tabelle(pfad, art)
    kopf = [str(k).strip() for k in tabelle[0]] if tabelle else []
    felder = zuordnung or schlage_sls_zuordnung_vor(kopf)
    return tabelle, felder, pruefe_sls_tabelle(tabelle, felder)


@services._als_importfehler
@transaction.atomic
def starte_sls_import(datei, dateiname, kanal, nutzer, zuordnung=None, quelle=""):
    """Stufe 1 für SLS-Rechnungen: speichern, prüfen, Vorschau. Keine Produktivdaten."""
    geprueft = pruefe_upload(datei, dateiname)
    hash_ = services.datei_hash(datei)
    pfad = speichere_upload(datei, geprueft.art)
    try:
        tabelle, felder, erg = _tabelle_und_ergebnis(pfad, zuordnung)
        gueltig = _gueltige_werte(erg)
        anker = max((w["historydatum"] for w in gueltig), default=timezone.localdate())
        imp = Import.objects.create(
            periode=periode_fuer(anker),
            kanal=kanal,
            quelle=quelle or dateiname,
            nutzer=nutzer,
            datei_name=dateiname,
            datei_hash=hash_,
            datei_pfad=str(pfad),
            status=Import.Status.VORSCHAU,
            zuordnung={"art": "sls", "felder": felder},
        )
        services.schreibe_vorschau(imp, tabelle, erg, kontrollsummen_sls(gueltig))
    except Exception:
        Path(pfad).unlink(missing_ok=True)
        raise
    return imp


def _zeilen_werte(imp):
    return [
        (z.zeile_nr, z.rohwerte["werte"])
        for z in imp.vorschau_zeilen.all()
        if not z.rohwerte.get("leer")
    ]


def _schluessel(w):
    return (w["belegnummer"], w.get("paketnummer", ""))


def _bestehende_kollisionen(imp):
    """Vorhandene Rechnungszeilen anderer (nicht zurückgenommener) Importe mit gleichem Schlüssel."""
    neu = {_schluessel(w) for _, w in _zeilen_werte(imp)}
    if not neu:
        return []
    belege = {k[0] for k in neu}
    treffer = []
    belege_liste = sorted(belege)
    for i in range(0, len(belege_liste), 500):
        kandidaten = SlsRechnung.objects.filter(
            belegnummer__in=belege_liste[i : i + 500]
        ).exclude(import_lauf=imp)
        treffer += [s for s in kandidaten if (s.belegnummer, s.paketnummer) in neu]
    return treffer


def kollidierende_importe(imp):
    ids = {s.import_lauf_id for s in _bestehende_kollisionen(imp)}
    return list(Import.objects.filter(pk__in=ids))


def uebernehme_sls(imp, modus=None):
    """Stufe 2: alles oder nichts (läuft in der Transaktion von services.uebernehme)."""
    kollisionen = _bestehende_kollisionen(imp)
    if kollisionen:
        if modus != services.ERSETZEN:
            beispiel = kollisionen[0]
            raise ImportFehler(
                f"{len(kollisionen)} Rechnungszeilen gibt es schon (gleiche Belegnummer und "
                f"Paketnummer, z. B. {beispiel.belegnummer}); bitte „ersetzen“ wählen."
            )
        for alt in kollidierende_importe(imp):
            services._entferne_import(alt)
    neu = [
        SlsRechnung(
            import_lauf=imp,
            zeile_nr=nr,
            historydatum=dt.date.fromisoformat(w["historydatum"]),
            belegnummer=w["belegnummer"],
            auftragsnummer=w["auftragsnummer"],
            auftrag_schluessel=auftrag_schluessel(w["auftragsnummer"]),
            land=w["land"],
            versandart=w.get("versandart", ""),
            gewicht=Decimal(w["gewicht"]) if w.get("gewicht") else None,
            paketnummer=w.get("paketnummer", ""),
            anzahl_artikel=int(w["anzahl_artikel"]),
            pick=Decimal(w["pick"]),
            pack=Decimal(w["pack"]),
            pack_weitere=Decimal(w["pack_weitere"]),
            versandpreis=Decimal(w["versandpreis"]),
            gesamt=Decimal(w["gesamt"]),
        )
        for nr, w in _zeilen_werte(imp)
    ]
    SlsRechnung.objects.bulk_create(neu)
    imp.status = Import.Status.UEBERNOMMEN
    imp.uebernommen_am = timezone.now()
    imp.save(update_fields=["status", "uebernommen_am"])
    return len(neu)


def stimme_ab_sls(imp):
    """Kontrollsummen abstimmen: gespeichert, neu aus der Quelldatei, aus den Rechnungszeilen."""
    _, _, erg = _tabelle_und_ergebnis(
        imp.datei_pfad, (imp.zuordnung or {}).get("felder")
    )
    aus_datei = kontrollsummen_sls(_gueltige_werte(erg))
    abweichungen = []
    for name in SUMMEN:
        gespeichert = Decimal(str(imp.kontrollsummen.get(name, "0")))
        if gespeichert != Decimal(str(aus_datei[name])):
            abweichungen.append(
                f"{name}: gespeichert {gespeichert}, Quelldatei {aus_datei[name]}"
            )
    if imp.status == Import.Status.UEBERNOMMEN:
        zeilen = list(imp.sls_rechnungen.all())
        aus_db = {
            "summe_gesamt": sum((z.gesamt for z in zeilen), NULL),
            "summe_versandpreis": sum((z.versandpreis for z in zeilen), NULL),
            "summe_artikel": sum(z.anzahl_artikel for z in zeilen),
        }
        for name, wert in aus_db.items():
            if Decimal(str(imp.kontrollsummen.get(name, "0"))) != Decimal(wert):
                abweichungen.append(
                    f"{name}: Kontrollsumme {imp.kontrollsummen.get(name)}, übernommene Daten {wert}"
                )
    return abweichungen


@services._als_importfehler
@transaction.atomic
def neu_pruefen_sls(imp):
    if imp.status != Import.Status.VORSCHAU:
        raise ImportFehler("Nur eine Vorschau kann neu geprüft werden.")
    tabelle, _, erg = _tabelle_und_ergebnis(
        imp.datei_pfad, (imp.zuordnung or {}).get("felder")
    )
    services.schreibe_vorschau(
        imp, tabelle, erg, kontrollsummen_sls(_gueltige_werte(erg))
    )
    return erg
