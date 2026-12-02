"""Pflegeseite Kostenarten."""

from apps.imports.models import Kostenart

from ..seite import Pflegeseite

SEITE = Pflegeseite(
    slug="kostenarten",
    modell=Kostenart,
    titel="Kostenarten",
    einzahl="Kostenart",
    felder=(
        "name",
        "stufe",
        "begruendung",
    ),
    spalten=(
        ("Name", "name"),
        ("Stufe", "stufe"),
        ("Begründung", "begruendung"),
    ),
    beschriftung={
        "name": "Name",
        "stufe": "DB-Stufe",
        "begruendung": "Begründung (warum gehört die Kostenart in diese Stufe?)",
    },
    hinweis="Jede Kostenart wird genau einer DB-Stufe zugeordnet. Die Begründung hält die Antwort auf die Prüffrage der Stufenzuordnung fest.",
)
