#!/usr/bin/env bash
# T-040: Kein SQL per String-Verkettung. Roh-SQL nur mit Parametern (%s) und ausdrücklicher Freigabe "sql-ok:".
set -euo pipefail
cd "$(dirname "$0")/.."
treffer="$(grep -rnE '\.(raw|extra)\(|RawSQL\(|cursor\.execute(many)?\(|connection\.execute\(' apps config calc --include='*.py' 2>/dev/null | grep -v 'sql-ok:' | grep -v '/migrations/' || true)"
if [ -n "$treffer" ]; then
  echo "Roh-SQL gefunden; parametrisieren und mit '# sql-ok: Begründung' freigeben (T-040):" >&2
  echo "$treffer" >&2
  exit 1
fi
echo "ok: kein Roh-SQL ohne Freigabe"
