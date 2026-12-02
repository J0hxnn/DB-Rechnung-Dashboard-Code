"""Kanäle: die EINE feste Zuordnung zwischen den Kürzeln der Excel und den Kanalnamen (T-130).

Die Excel nennt die Kanäle OTT, AY, AVO, LIM, GAL, BOL und Shopify; die Datenbank und die
Importe nennen sie anders („Otto“, „About You“, „Avocado Store“ ...). Diese Datei ist die einzige
Stelle, an der beides zusammenkommt. Rein, ohne Django.

Vergleich ohne Groß-/Kleinschreibung und ohne Leerzeichen, Punkte und Bindestriche
(„About-You“, „aboutyou“ und „AY“ sind derselbe Kanal). Ist ein Name hier nicht bekannt, ist er
**kein** bekannter Kanal (None), er wird nie geraten.
"""

import re

# Kürzel der Excel -> kanonischer Kanalname (so legt ihn die Plattform an)
KANAL_NAME: dict[str, str] = {
    "OTT": "Otto",
    "AY": "About You",
    "AVO": "Avocado Store",
    "LIM": "Limango",
    "GAL": "Galeria",
    "BOL": "Bol",
    "Shopify": "Shopify",
}

# Weitere Schreibweisen je Kürzel (außer dem Kürzel und dem kanonischen Namen selbst)
_ALIASSE: dict[str, tuple[str, ...]] = {
    "OTT": ("otto.de",),
    "AY": ("aboutyou", "about you de"),
    "AVO": ("avocado", "avocadostore"),
    "LIM": (),
    "GAL": ("galeriakaufhof",),
    "BOL": ("bol.com",),
    "Shopify": ("shop",),
}


def _norm(text: str) -> str:
    return re.sub(r"[\s.\-_]+", "", text).casefold()


_NACH_KUERZEL: dict[str, str] = {}
for _kuerzel, _name in KANAL_NAME.items():
    for _schreibweise in (_kuerzel, _name, *_ALIASSE[_kuerzel]):
        _NACH_KUERZEL[_norm(_schreibweise)] = _kuerzel


def kuerzel_fuer(bezeichnung: str) -> str | None:
    """Kürzel zu Kürzel, Kanalname oder Plattformname; None, wenn nicht bekannt."""
    return _NACH_KUERZEL.get(_norm(bezeichnung or ""))


def kanalname_fuer(bezeichnung: str) -> str | None:
    """Kanonischer Kanalname zu einer beliebigen bekannten Schreibweise; None, wenn unbekannt."""
    kuerzel = kuerzel_fuer(bezeichnung)
    return KANAL_NAME[kuerzel] if kuerzel else None


def gleicher_kanal(a: str, b: str) -> bool:
    """Meinen beide Bezeichnungen denselben bekannten Kanal? Unbekanntes ist nie gleich."""
    ka, kb = kuerzel_fuer(a), kuerzel_fuer(b)
    return ka is not None and ka == kb
