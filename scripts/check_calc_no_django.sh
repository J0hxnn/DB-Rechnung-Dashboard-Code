#!/bin/sh
# Schlaegt fehl, wenn calc/ Django importiert.
if grep -rEn "^\s*(import|from)\s+django" calc/; then echo "calc/ darf kein django importieren"; exit 1; fi
