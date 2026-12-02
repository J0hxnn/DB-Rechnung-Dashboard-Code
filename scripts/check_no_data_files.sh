#!/bin/sh
# Schlaegt fehl, wenn .xlsx/.csv ausserhalb von tests/fixtures/ eingecheckt sind.
bad=$(git ls-files '*.xlsx' '*.csv' | grep -v '^tests/fixtures/')
if [ -n "$bad" ]; then echo "Datendateien ausserhalb tests/fixtures/:"; echo "$bad"; exit 1; fi
