import json
import os
import subprocess
import sys

SKRIPT = """
import json, django
django.setup()
from django.conf import settings as s
print(json.dumps({k: getattr(s, k) for k in (
 'SESSION_COOKIE_NAME','SESSION_COOKIE_SECURE','SESSION_COOKIE_HTTPONLY',
 'SESSION_COOKIE_SAMESITE','SESSION_COOKIE_PATH','SESSION_COOKIE_DOMAIN')}))
"""


def _prod() -> dict[str, object]:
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


def test_session_cookie_attribute_in_produktion() -> None:
    c = _prod()
    assert str(c["SESSION_COOKIE_NAME"]).startswith("__Host-")
    assert c["SESSION_COOKIE_SECURE"] is True
    assert c["SESSION_COOKIE_HTTPONLY"] is True
    assert c["SESSION_COOKIE_SAMESITE"] in ("Lax", "Strict")
    assert c["SESSION_COOKIE_PATH"] == "/"
    assert c["SESSION_COOKIE_DOMAIN"] is None
