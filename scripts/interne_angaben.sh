#!/bin/sh
# T-136: keine internen Angaben im öffentlichen Repo.
#   scripts/interne_angaben.sh            lokal (pre-commit): gestagte Dateien gegen die lokale Sperrliste
#                                          (SPERRLISTE, Standard ~/DB-Rechnung-Daten/sperrliste.txt, nie im Repo)
#                                          plus die generischen Muster
#   scripts/interne_angaben.sh --ci       generisch, ohne Secret: alle versionierten Dateien
#   scripts/interne_angaben.sh --alle     wie lokal, aber alle versionierten Dateien
# Generische Muster: IPv4-Adressen (außer 127.x, 0.0.0.0, Docker-Testnetze 10.254.x und 172.16-31.x,
# Dokumentationsnetze), /home/<name>/ (außer /home/app), E-Mail-Adressen (außer example.* und noreply).
# Treffer = Exit 1. Ausgegeben werden Datei und Zeilennummer, nicht der Treffer selbst.
set -u
cd "$(git rev-parse --show-toplevel)"
modus="${1:-gestagt}"
SPERRLISTE="${SPERRLISTE:-$HOME/DB-Rechnung-Daten/sperrliste.txt}"

case "$modus" in
  --ci | --alle) dateien=$(git ls-files) ;;
  *) dateien=$(git diff --cached --name-only --diff-filter=ACMR) ;;
esac
# Dieses Skript, die Lockdatei und Binärdateien nicht prüfen.
dateien=$(printf '%s\n' "$dateien" | grep -v -e '^$' -e '^scripts/interne_angaben\.sh$' -e '^uv\.lock$' -e '^static/vendor/' || true)
[ -n "$dateien" ] || exit 0

fehler=0
melde() { # <Art> <Datei> <Zeilen>
  echo "Interne Angabe ($1): $2, Zeile $3" >&2
  fehler=1
}

# gestagter Stand der Datei (lokal) bzw. Arbeitsstand (CI)
inhalt() {
  if [ "$modus" = "--ci" ] || [ "$modus" = "--alle" ]; then cat -- "$1"; else git show ":$1"; fi
}

# 1. Lokale Sperrliste (eine Zeichenfolge je Zeile, # = Kommentar, Groß-/Kleinschreibung egal)
if [ "$modus" != "--ci" ]; then
  if [ -r "$SPERRLISTE" ]; then
    muster=$(mktemp)
    grep -v -e '^[[:space:]]*#' -e '^[[:space:]]*$' "$SPERRLISTE" > "$muster" || true
    if [ -s "$muster" ]; then
      printf '%s\n' "$dateien" | while IFS= read -r d; do
        z=$(inhalt "$d" 2>/dev/null | grep -n -a -i -F -f "$muster" | cut -d: -f1 | tr '\n' ' ')
        [ -n "$z" ] && echo "Sperrliste: $d, Zeile $z" >&2
      done > "$muster.treffer"
      if [ -s "$muster.treffer" ]; then cat "$muster.treffer" >&2; fehler=1; fi
      rm -f "$muster.treffer"
    fi
    rm -f "$muster"
  else
    echo "Hinweis: Sperrliste $SPERRLISTE nicht lesbar, nur die generischen Muster laufen." >&2
  fi
fi

# 2. Generische Muster
ipv4='(^|[^0-9.])([0-9]{1,3}\.){3}[0-9]{1,3}([^0-9.]|$)'
ip_ok='(^|[^0-9.])(127\.[0-9.]+|0\.0\.0\.0|10\.254\.[0-9.]+|172\.(1[6-9]|2[0-9]|3[01])\.[0-9.]+|192\.0\.2\.[0-9]+|198\.51\.100\.[0-9]+|203\.0\.113\.[0-9]+|255\.[0-9.]+)([^0-9.]|$)'
heim='/home/[A-Za-z0-9._-]+/'
mail='[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'

for d in $(printf '%s\n' "$dateien"); do
  [ -f "$d" ] || continue
  grep -Iq . "$d" 2>/dev/null || continue # Binärdatei
  z=$(inhalt "$d" 2>/dev/null | grep -n -a -E "$ipv4" | grep -v -E "$ip_ok" | grep -v -E 'version|==|>=|<=|~=|^[0-9]+:[[:space:]]*#.*\bv?[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$' | cut -d: -f1 | tr '\n' ' ')
  [ -n "$z" ] && melde "IPv4-Adresse" "$d" "$z"
  z=$(inhalt "$d" 2>/dev/null | grep -n -a -E "$heim" | grep -v -E '/home/(app|<[a-z]+>|name|user|benutzer)/' | cut -d: -f1 | tr '\n' ' ')
  [ -n "$z" ] && melde "Heimverzeichnis" "$d" "$z"
  z=$(inhalt "$d" 2>/dev/null | grep -n -a -E -i "$mail" | grep -v -i -E '@(example\.[a-z]+|[a-z0-9.-]*\.example\.[a-z]+|users\.noreply\.github\.com)|^[0-9]+:.*git@github\.com:|noreply@|no-reply@' | cut -d: -f1 | tr '\n' ' ')
  [ -n "$z" ] && melde "E-Mail-Adresse" "$d" "$z"
done

if [ "$fehler" -ne 0 ]; then
  echo "Interne Angaben gefunden. Platzhalter nehmen (<domain>, <projektordner>, <firma>, {\$DOMAIN}); echte Werte nur in .env auf dem Server." >&2
  exit 1
fi
