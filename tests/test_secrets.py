from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured

from config.secrets import lese_geheimnis


def test_fehlendes_geheimnis_bricht_ab(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("T041_X", raising=False)
    monkeypatch.delenv("T041_X_FILE", raising=False)
    with pytest.raises(ImproperlyConfigured):
        lese_geheimnis("T041_X")


def test_umgebungsvariable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("T041_X", "wert")
    assert lese_geheimnis("T041_X") == "wert"


def test_datei_mit_600(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    f = tmp_path / "geheim"
    f.write_text("aus-datei\n")
    f.chmod(0o600)
    monkeypatch.setenv("T041_X_FILE", str(f))
    assert lese_geheimnis("T041_X") == "aus-datei"


def test_datei_mit_zu_weiten_rechten(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "geheim"
    f.write_text("x")
    f.chmod(0o644)
    monkeypatch.setenv("T041_X_FILE", str(f))
    with pytest.raises(ImproperlyConfigured):
        lese_geheimnis("T041_X")


def test_datei_im_repo_abgelehnt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("T041_X_FILE", str(Path(__file__)))
    with pytest.raises(ImproperlyConfigured):
        lese_geheimnis("T041_X")


def test_produktion_ohne_secret_key_bricht_ab() -> None:
    import os
    import subprocess
    import sys

    env = {k: v for k, v in os.environ.items() if not k.startswith("DJANGO_SECRET_KEY")}
    env["DJANGO_SETTINGS_MODULE"] = "config.settings_prod"
    r = subprocess.run(
        [sys.executable, "-c", "import django; django.setup()"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode != 0
    assert "DJANGO_SECRET_KEY" in r.stderr
