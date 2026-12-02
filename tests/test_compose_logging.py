"""T-015: Jeder Dienst in compose.prod.yml begrenzt seine Docker-Logs (json-file, 10m, 3 Dateien)."""

from pathlib import Path

import yaml

COMPOSE = Path(__file__).resolve().parent.parent / "compose.prod.yml"
ERWARTET = {"driver": "json-file", "options": {"max-size": "10m", "max-file": "3"}}


def _dienste() -> dict[str, dict]:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]


def test_es_gibt_dienste():
    assert {"db", "web", "caddy"} <= set(_dienste())


def test_jeder_dienst_begrenzt_die_logs():
    ohne = [name for name, d in _dienste().items() if d.get("logging") != ERWARTET]
    assert ohne == [], f"Dienste ohne Log-Begrenzung (json-file, 10m, 3): {ohne}"
