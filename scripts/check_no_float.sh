#!/usr/bin/env bash
# T-024: Geld nur als Decimal, nie float (harte Regel aus AGENTS.md).
# Gesucht wird in calc/ und apps/ (ohne Tests und Migrationen). Ausnahme nur mit "float-ok:" und Begründung.
set -euo pipefail
cd "$(dirname "$0")/.."
treffer="$(grep -rnE '\bfloat\(|:[[:space:]]*float\b|->[[:space:]]*float\b|\bFloatField\(|\b[0-9]+\.[0-9]+[eE]' calc apps --include='*.py' 2>/dev/null \
  | grep -v '/migrations/' | grep -v '/tests' | grep -v 'test_' | grep -v 'float-ok:' || true)"
if [ -n "$treffer" ]; then
  echo "float gefunden (Geld nur als Decimal, T-024):" >&2
  echo "$treffer" >&2
  exit 1
fi
echo "ok: kein float in calc/ und apps/"
