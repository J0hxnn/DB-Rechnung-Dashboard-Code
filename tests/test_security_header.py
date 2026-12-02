import json
import os
import subprocess
import sys

SKRIPT = """
import json, django
django.setup()
from django.test import Client
r = Client().get('/.env', secure=True, HTTP_HOST='example.invalid')
print(json.dumps({k.lower(): v for k, v in r.headers.items()}))
"""


def _header() -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        DJANGO_SETTINGS_MODULE="config.settings_prod",
        DJANGO_SECRET_KEY="ci-only-0123456789-abcdefghijklmnopqrstuvwxyz-ABCDEFGH",
        DJANGO_ALLOWED_HOSTS="example.invalid",
    )
    r = subprocess.run(
        [sys.executable, "-c", SKRIPT],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_hsts_mindestens_ein_jahr() -> None:
    wert = _header()["strict-transport-security"]
    assert int(wert.split("max-age=")[1].split(";")[0]) >= 31536000


def test_csp_streng() -> None:
    csp = _header()["content-security-policy"]
    for pflicht in ("object-src 'none'", "base-uri 'none'", "frame-ancestors 'none'"):
        assert pflicht in csp
    assert "unsafe-inline" not in csp
    assert "unsafe-eval" not in csp


def test_weitere_header() -> None:
    h = _header()
    assert h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "strict-origin-when-cross-origin"
    assert h["cache-control"] == "no-store"
