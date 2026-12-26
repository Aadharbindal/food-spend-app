#!/usr/bin/env bash
# Regenerates the app's generated types. Never edit src/types/ by hand.
#   src/types/database.ts  from the local Supabase stack's public schema (needs `npm run db:start`
#                          at the repo root, with the migrations applied)
#   src/types/api.ts       from api/openapi.json (regenerate that first after an endpoint change:
#                          `cd api && uv run fsa-api-openapi`)
# Usage: bash scripts/gen-types.sh [output-dir]   (default: src/types)
set -euo pipefail

app_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
repo_root="$(cd "$app_dir/.." && pwd)"
out_dir="${1:-$app_dir/src/types}"
mkdir -p "$out_dir"

# Runs a generator (from directory $2) whose stdout is the file $1. Output goes through shell
# redirection so no tool has to open a Git Bash path on Windows. Some generators report errors on
# stdout, so a failure prints what was written, and the file it would replace stays as it was.
generate() {
  local target="$1" dir="$2"
  shift 2
  if ! (cd "$dir" && "$@") >"$target.tmp"; then
    echo "ERROR: generating $(basename "$target") failed. Its output:" >&2
    cat "$target.tmp" >&2
    rm -f "$target.tmp"
    return 1
  fi
  mv "$target.tmp" "$target"
}

# The Supabase CLI is pinned in the repo root's package.json; --no-install never fetches another.
# The CLI gives up after a few seconds without a database connection, which a laptop with little free
# memory can need. So it gets three tries; a stack that is down still fails.
for attempt in 1 2 3; do
  if generate "$out_dir/database.ts" "$repo_root" \
    npx --no-install supabase gen types typescript --local --schema public; then
    break
  fi
  if [ "$attempt" -eq 3 ]; then exit 1; fi
  echo "Trying again ($attempt of 3 tries failed)" >&2
  sleep 3
done
generate "$out_dir/api.ts" "$app_dir" npx --no-install openapi-typescript ../api/openapi.json
