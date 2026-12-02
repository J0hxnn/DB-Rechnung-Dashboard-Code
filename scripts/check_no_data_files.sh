#!/bin/sh
# Schlägt fehl, wenn Datendateien (.xlsx/.xls/.xlsm/.csv) oder Input/ eingecheckt oder
# gestaged sind. Einzige Ausnahme: tests/fixtures/. `git ls-files` enthält den Index,
# also auch frisch mit `git add` vorgemerkte Dateien (lokal als pre-commit-Hook, in der CI).
bad=$(git ls-files | grep -E '(\.(xlsx|xls|xlsm|csv)$|^Input/)' | grep -v '^tests/fixtures/')
if [ -n "$bad" ]; then
  echo "Datendateien ausserhalb von tests/fixtures/ (nie einchecken):"
  echo "$bad"
  exit 1
fi
