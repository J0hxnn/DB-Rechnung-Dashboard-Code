#!/usr/bin/env bash
# T-037: Kein |safe, mark_safe, autoescape off oder innerHTML mit Nutzerdaten.
# Findet jede Verwendung; erlaubte Ausnahmen müssen mit "xss-ok:" und Begründung in derselben Zeile stehen.
set -euo pipefail
cd "$(dirname "$0")/.."
muster='\|[[:space:]]*safe([[:space:]]|\}|$)|mark_safe|autoescape[[:space:]]+off|innerHTML|outerHTML|document\.write|insertAdjacentHTML'
treffer="$(grep -rnE "$muster" apps config templates --include='*.py' --include='*.html' --include='*.js' 2>/dev/null | grep -v 'xss-ok:' || true)"
if [ -n "$treffer" ]; then
  echo "Unsichere Ausgabe gefunden (T-037):" >&2
  echo "$treffer" >&2
  exit 1
fi
echo "ok: keine unsichere Ausgabe"
