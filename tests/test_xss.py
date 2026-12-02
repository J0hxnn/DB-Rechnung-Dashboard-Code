import subprocess
from pathlib import Path

import pytest
from django.template import engines

from tests.xss_nutzlasten import NUTZLASTEN, pruefe_escaped

WURZEL = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("wert", NUTZLASTEN)
def test_autoescape_ist_aktiv(wert: str) -> None:
    vorlage = engines["django"].from_string(
        '<td>{{ name }}</td><a title="{{ name }}">x</a>'
    )
    pruefe_escaped(vorlage.render({"name": wert}))


def test_keine_unsichere_ausgabe_im_code() -> None:
    r = subprocess.run(
        [str(WURZEL / "scripts" / "check_no_unsafe_output.sh")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 0, r.stderr


def test_grep_prueft_wirklich(tmp_path: Path) -> None:
    # Die Prüfung muss anschlagen: eine Vorlage mit |safe wird gefunden.
    ordner = WURZEL / "templates"
    probe = ordner / "_probe_xss.html"
    probe.write_text("{{ name|safe }}")
    try:
        r = subprocess.run(
            [str(WURZEL / "scripts" / "check_no_unsafe_output.sh")],
            capture_output=True,
            text=True,
            check=False,
        )
        assert r.returncode == 1
    finally:
        probe.unlink()
