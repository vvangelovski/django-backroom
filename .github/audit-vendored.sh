#!/bin/sh
# Look for known holes in the scripts in src/backroom/static/backroom/vendor. No tool sees
# them there, so this asks npm about the names and versions in the README beside them.
set -eu
readme="$(dirname "$0")/../src/backroom/static/backroom/vendor/README.md"
found=$(
  grep -oE '(`[@a-z/-]+`|DOMPurify) [0-9]+\.[0-9]+\.[0-9]+' "$readme" |
    tr -d '`' | tr '[:upper:] ' '[:lower:]@' | sort -u
)
for name in trix leaflet dompurify @hotwired/turbo @hotwired/stimulus; do
  case "$found" in
    *"$name@"*) ;;
    *) echo "No version of $name in $readme" >&2; exit 1 ;;
  esac
done
echo "$found"
folder=$(mktemp -d)
trap 'rm -r "$folder"' EXIT
cd "$folder"
echo '{"private": true}' > package.json
# shellcheck disable=SC2086
npm install --package-lock-only --ignore-scripts --no-audit --silent $found
npm audit
