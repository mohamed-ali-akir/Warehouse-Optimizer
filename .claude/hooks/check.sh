#!/usr/bin/env bash
# Stop hook : empêche de terminer un tour tant que `make check` échoue.
# Ne fait rien s'il n'y a aucun changement dans l'arbre de travail.
set -u
cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)" || exit 0

if [ -z "$(git status --porcelain)" ]; then
  exit 0
fi

log="$(mktemp)"
if make check >"$log" 2>&1; then
  rm -f "$log"
  exit 0
fi

{
  echo "make check échoue : corrige avant de terminer. Fin de la sortie :"
  grep -v 'UV_NATIVE_TLS' "$log" | tail -n 60
} >&2
rm -f "$log"
exit 2
