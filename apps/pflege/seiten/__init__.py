"""Pflegeseiten (Liste, Neu, Ändern).

Eine neue Seite ist eine neue Datei in diesem Paket mit einer Variablen `SEITE`
(siehe kampagnen.py); sie wird automatisch gefunden. So ändern parallele PRs nie
dieselbe Datei.
"""

import importlib
import pkgutil

from ..seite import Pflegeseite


def _lade() -> dict[str, Pflegeseite]:
    seiten = []
    for modul in pkgutil.iter_modules(__path__):
        seite = getattr(
            importlib.import_module(f"{__name__}.{modul.name}"), "SEITE", None
        )
        if isinstance(seite, Pflegeseite):
            seiten.append(seite)
    return {s.slug: s for s in sorted(seiten, key=lambda s: s.titel)}


SEITEN: dict[str, Pflegeseite] = _lade()
