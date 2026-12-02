# T-040 Datenbankzugriff absichern

| Kriterium | Umsetzung | Nachweis |
|---|---|---|
| Kein SQL per Stringverkettung | ORM; `scripts/check_sql.sh` (CI) schlägt bei `.raw()`, `.extra()`, `cursor.execute` ohne Freigabe `# sql-ok: Grund` an | CI-Schritt, `tests/test_sql_text.py` |
| Eingabe `'; DROP TABLE x;--` landet als Text | Test legt Nutzer mit diesem Namen an und liest ihn zurück, Tabelle bleibt | `tests/test_sql_text.py` |
| App-Nutzer ohne Superuser | `deploy/postgres/init-roles.sql`: `db_rechnung` NOSUPERUSER; Docker-Superuser nur für die Einrichtung | `scripts/check_postgres_hardening.sh` nach Deploy |
| scram-sha-256, kein trust/md5 im Netz | `deploy/postgres/postgres-hardening.yml` (`password_encryption`, `--auth-host`), kein Host-Port | `scripts/check_postgres_hardening.sh` nach Deploy |

Migrationen laufen mit demselben Nutzer `db_rechnung` (Eigentümer der Datenbank, aber kein Superuser). Ein eigener Migrationsnutzer ist „Kann“ und entfällt.

OFFEN (nach Deploy): `check_postgres_hardening.sh` gegen die echte DB laufen lassen, Ergebnis mit Datum eintragen: ________
