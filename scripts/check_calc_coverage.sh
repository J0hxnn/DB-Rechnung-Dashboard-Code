#!/bin/sh
# T-049: Verzweigungsabdeckung von calc/ mindestens 95 %, calc-Tests unter 5 Sekunden.
# Nutzung im Repo-Root: scripts/check_calc_coverage.sh
set -e
MIN=95
MAX_SEKUNDEN=5
TESTS="tests.test_rundung tests.test_netto tests.test_formeln tests.test_calc_rein tests.test_zeit tests.test_stufen tests.test_abstimmung tests.test_gueltigkeit tests.test_stufen_konfig tests.test_rundungsregeln tests.test_bestellung tests.test_periodenzuordnung tests.test_golden tests.test_fixkosten tests.test_produktkennzahlen tests.test_vorgang tests.test_golden_vorgaenge tests.test_ads_verteilung tests.test_verteilung tests.test_ads_abstimmung tests.test_varianten tests.test_provision_parser tests.test_provision_abgleich_calc"
COV="uv run --with coverage==7.14.0 coverage"

$COV run --branch --source=calc manage.py test $TESTS
$COV report -m --fail-under="$MIN"

# Messung der reinen Testlaufzeit ohne Coverage-Overhead
t0=$(date +%s)
uv run python manage.py test $TESTS >/dev/null 2>&1
t1=$(date +%s)
dauer=$((t1 - t0))
echo "calc-Tests: ${dauer}s (Grenze ${MAX_SEKUNDEN}s)"
if [ "$dauer" -ge "$MAX_SEKUNDEN" ]; then
  echo "calc-Tests zu langsam"
  exit 1
fi
