"""Gemeinsame Nutzlasten für XSS-Tests (T-037). Neue Anzeigeseiten für Importdaten
(Artikel-, Kundennamen) rendern diese Werte und rufen ``pruefe_escaped`` auf."""

NUTZLASTEN = (
    "<script>alert(1)</script>",
    '"><img src=x onerror=alert(1)>',
)


def pruefe_escaped(html: str) -> None:
    assert "<script>alert(1)</script>" not in html
    assert "<img src=x onerror=alert(1)>" not in html
    assert '"><img' not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html or "&lt;" in html
