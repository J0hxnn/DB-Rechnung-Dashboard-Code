#!/usr/bin/env bash
# T-040: Prüfung gegen eine laufende Datenbank (nach Deploy, nicht in der CI).
# Aufruf: DB_CONTAINER=<name> scripts/check_postgres_hardening.sh
set -euo pipefail
: "${DB_CONTAINER:?DB_CONTAINER fehlt}"
sql() { docker exec "$DB_CONTAINER" psql -U postgres -tA -c "$1"; }
fehler=0
[ "$(sql 'SHOW password_encryption')" = "scram-sha-256" ] || { echo "FEHLER: password_encryption nicht scram-sha-256"; fehler=1; }
[ "$(sql "SELECT rolsuper FROM pg_roles WHERE rolname='db_rechnung'")" = "f" ] || { echo "FEHLER: db_rechnung ist Superuser oder fehlt"; fehler=1; }
if sql "SELECT type, address, auth_method FROM pg_hba_file_rules WHERE auth_method IN ('trust','md5')" | grep -v '^local' | grep -q .; then
  echo "FEHLER: trust/md5 im Netz-Eintrag der pg_hba.conf"; fehler=1
fi
[ "$fehler" -eq 0 ] && echo "ok: scram-sha-256, kein Superuser, kein trust/md5 im Netz"
exit "$fehler"
