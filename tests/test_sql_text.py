import subprocess
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import connection

WURZEL = Path(__file__).resolve().parent.parent


def test_sql_in_nutzereingabe_landet_als_text(db: None) -> None:
    boese = "x'; DROP TABLE auth_user;--"
    user = get_user_model().objects.create_user(
        username=boese, password="pw-Test-12345"
    )
    assert get_user_model().objects.get(username=boese).pk == user.pk
    assert get_user_model().objects.filter(username=boese).exists()
    assert get_user_model()._meta.db_table in connection.introspection.table_names()


def test_kein_roh_sql_ohne_freigabe() -> None:
    r = subprocess.run(
        [str(WURZEL / "scripts" / "check_sql.sh")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 0, r.stderr
