#!/usr/bin/env bash
# Fails when src/types/ differs from what scripts/gen-types.sh generates now: a migration or an
# endpoint changed without `bash scripts/gen-types.sh` being re-run. Needs the local stack.
set -euo pipefail

app_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fresh="$(mktemp -d)"
trap 'rm -rf "$fresh"' EXIT

bash "$app_dir/scripts/gen-types.sh" "$fresh"

stale=0
for file in database.ts api.ts; do
  # --strip-trailing-cr: a Windows checkout may hold CRLF copies of the committed LF files.
  if ! diff -u --strip-trailing-cr "$app_dir/src/types/$file" "$fresh/$file"; then
    echo "ERROR: app/src/types/$file is stale. Run: cd app && bash scripts/gen-types.sh" >&2
    stale=1
  fi
done
[ "$stale" -eq 0 ] && echo "generated types: current"
exit "$stale"
