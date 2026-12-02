#!/usr/bin/env bash
# PostToolUse (Edit|Write) : formate le fichier modifié.
set -u
file="$(jq -r '.tool_input.file_path // empty')"
[ -z "$file" ] || [ ! -f "$file" ] && exit 0
root="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"

case "$file" in
  *.py)
    (cd "$root" && uv run ruff format --quiet "$file" && uv run ruff check --fix --quiet "$file") >/dev/null 2>&1 || true
    ;;
  */frontend/*.ts|*/frontend/*.vue|*/frontend/*.css|*/frontend/*.json)
    if [ -x "$root/frontend/node_modules/.bin/prettier" ]; then
      (cd "$root/frontend" && ./node_modules/.bin/prettier --write --log-level silent "$file") >/dev/null 2>&1 || true
    fi
    ;;
  *.tf)
    command -v terraform >/dev/null 2>&1 && terraform fmt "$file" >/dev/null 2>&1 || true
    ;;
esac
exit 0
