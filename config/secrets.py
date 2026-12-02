"""Geheimnisse lesen (T-041).

Reihenfolge: ``NAME_FILE`` (Pfad zu einer Datei außerhalb des Repos, Rechte 600),
dann die Umgebungsvariable ``NAME``. Fehlt ein Pflicht-Geheimnis, bricht der Start ab.
"""

import os
import stat
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def lese_geheimnis(name: str, default: str | None = None) -> str:
    datei = os.environ.get(f"{name}_FILE")
    if datei:
        pfad = Path(datei).resolve()
        if BASE_DIR in pfad.parents:
            raise ImproperlyConfigured(
                f"{name}_FILE liegt im Repo; Geheimnisse gehören außerhalb."
            )
        modus = stat.S_IMODE(pfad.stat().st_mode)
        if modus & 0o077:
            raise ImproperlyConfigured(
                f"{pfad} hat Rechte {modus:o}; erwartet 600 (nur Besitzer)."
            )
        wert = pfad.read_text(encoding="utf-8").strip()
    else:
        wert = os.environ.get(name, "")
    if wert:
        return wert
    if default is not None:
        return default
    raise ImproperlyConfigured(
        f"Geheimnis {name} fehlt (Umgebungsvariable oder {name}_FILE)."
    )
