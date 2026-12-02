import json
import os
import subprocess
import sys

SKRIPT = """
import json, django
django.setup()
from django.conf import settings as s
print(json.dumps({k: getattr(s, k) for k in ('CSRF_COOKIE_NAME','CSRF_COOKIE_SECURE','CSRF_COOKIE_SAMESITE','CSRF_TRUSTED_ORIGINS')}))
"""


def test_csrf_einstellungen_in_produktion() -> None:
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
    c = json.loads(r.stdout.strip().splitlines()[-1])
    assert c["CSRF_COOKIE_NAME"].startswith("__Host-")
    assert c["CSRF_COOKIE_SECURE"] is True
    assert c["CSRF_COOKIE_SAMESITE"] == "Lax"
    assert c["CSRF_TRUSTED_ORIGINS"] == ["https://example.invalid"]
